"""Enemy tags in areas.ori: the parser, the lints, the roll's repair, and the logic following the roll."""
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from unittest import mock

from enums import Variation, presets
from seedbuilder import enemyopts, enemyroll, enemytags
from seedbuilder.entrances import door_key
from seedbuilder.generator import FINALE_LOC
from seedbuilder.oriparse import get_areas, ori_load, ori_load_file
from test import tracker_inventory_test

ROOT = os.path.join(os.path.dirname(__file__), "..")
AREAS = os.path.join(ROOT, "seedbuilder", "areas.ori")
SORROW_FROG = "231932468 1174285858 -1762338914 546944876"      # fastSpitterEnemy under the Sorrow map altar
SORROW_BIRD = "-2027281667 1291259843 -346251342 -1538442279"   # the bird to its right
SORROW_HOMING_BIRD = "-133138088 1168312645 -987127617 1304125751"  # one near it that chases less far
WILHELM_BIRD = "-79448037 1259450303 297822857 1738763531"     # the bird nearest Wilhelm's ledge, which chases past the minimum
VALLEY_FRONKEY = "-1646319111 1117944670 -1885352537 39044319"  # Valley entry; a drop slime there hangs
MISTY_BANELING = "583530277 1083958707 714203556 -873835830"    # Misty ceiling climb; a drop slime there hangs
GROTTO_SPITTER_A = "-914231685 1160164053 22556349 1732849398"  # the Grotto double jump room's two
GROTTO_SPITTER_B = "-579696523 1080955187 -560491375 1864960629"
SORROW_FRONKEY = "-1066136272 1254715520 1582999968 1163788634"  # the Left Sorrow ice puzzle's, 40 hp
BLACKROOT_ARENA_BIRD = "-286380195 1331973895 -1965207132 394059935"  # a grenade escalation room's, 28 hp
SWAMP_MORTAR_WORM = "179076552 1311765353 1965435571 -714190241"  # the mortar puzzle's first, by the Grotto drain exp
PRESETS = ("Casual", "Standard", "Expert", "Master")


def parse(text):
    """(meta, [ERROR] lines) for areas.ori text."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        meta = ori_load(text.splitlines(True), True)
    return meta, [l for l in out.getvalue().splitlines() if l.startswith("[ERROR]") or l.startswith("[FATAL]")]


def slot(guid):
    return enemytags.slot_of(guid)


def variant(prefab):
    return next(i for i, v in enumerate(enemyroll.table()["variants"]) if v["prefab"] == prefab)


def bash_at(guid):
    """`bash` at this slot: no drop slime that would hang there."""
    return enemytags.expand(("bash",), slot(guid))


def at(guid, *words):
    """The rolls these words admit at this slot."""
    return enemytags.expand(words, slot(guid))


def vanilla_rolls():
    return [None] * len(enemyroll.table()["placements"])


def untagged_text():
    """The real areas.ori with its enemy tags taken out."""
    with open(AREAS, encoding="utf-8") as f:
        lines = f.read().split("\n")
    return "\n".join(l.split(" --@")[0] for l in lines if not l.startswith(("--@name", "--@cond")))


def only_tagged(meta):
    """A copy of a parsed file whose tagged edges keep only their tagged paths, so every tag there can cut."""
    meta = copy.deepcopy(meta)
    for info in meta["homes"].values():
        for conn in info["conns"].values():
            if conn.get("enemy"):
                kept = [(path, tag) for path, tag in zip(conn["paths"], conn["enemy"]) if tag is not None]
                conn["paths"], conn["enemy"] = [p for p, _ in kept], [t for _, t in kept]
    return meta


def reach(meta, tags, rolls=None, off=()):
    """What a player holding everything reaches from the Glades at these path tags: with every tag met, or under a roll."""
    usable = enemytags._usable(tags, off)
    logic = rolls is not None and enemytags.EnemyLogic(rolls, meta)
    seen, todo = {enemytags.START}, [enemytags.START]
    while todo:
        home = todo.pop()
        for target, conn in meta["homes"].get(home, {"conns": {}})["conns"].items():
            paths = logic.paths(home, target, conn, kills=False) if logic else conn["paths"]
            if target not in seen and paths is not None and (not paths or any(usable(p) for p in paths)):
                seen.add(target)
                todo.append(target)
    return seen


def kind(rolls, guid):
    r = rolls[slot(guid)]
    return enemyroll.table()["placements"][slot(guid)]["kind"] if r is None else enemyroll.table()["variants"][r]["kind"]


def roll_at(rolls, guid):
    """A slot's roll as a tag's set holds it."""
    return enemytags.rolled(rolls)[slot(guid)]


def repair_digest():
    """A hash of repaired rolls over a few seeds and presets on a file where every tag can cut."""
    meta = only_tagged(get_areas())
    h = hashlib.sha256()
    for preset in PRESETS:
        tags = enemytags.path_tags(lp.value for lp in presets[preset])
        for s in range(3):
            h.update(repr(enemytags.roll_world(str(s), 1, None, tags, meta=meta)).encode())
    return h.hexdigest()


TINY = """loc: Cell 0 0 EC1 1 Glades
--@name Fronkey %s
--@name Frog %s
--@name Bird %s
--@cond Wall = Frog:vanilla | Bird:bash
home: SunkenGladesRunaway
	pickup: Cell --@ Fronkey:Fronkeys
	conn: Ledge
		casual Bash --@ Fronkey:bash
		casual Stomp
	conn: Shelf --@ Wall
		casual Climb
		expert Glide --@ Frog:Frogs
home: Ledge
home: Shelf
""" % (VALLEY_FRONKEY, SORROW_FROG, SORROW_BIRD)

# pathless pickups at the start: each is cut off whenever the roll leaves its tag unmet
LONE = """loc: Cell 0 0 EC1 1 Glades
loc: Orb 0 4 EX1 1 Glades
--@name Baneling %s
--@name SpitterA %s
--@name SpitterB %s
--@cond Pair = SpitterA:Frogs SpitterB:Frogs
home: SunkenGladesRunaway
	pickup: Cell --@ %%s
	pickup: Orb --@ %%s
""" % (MISTY_BANELING, GROTTO_SPITTER_A, GROTTO_SPITTER_B)

# P2 leads on to P1, so the spitter alone reopens both
TO_P1 = "\tconn: P1\n\t\tcasual Bash --@ Baneling:bash\n"
TO_P2 = "\tconn: P2\n\t\tcasual Bash --@ SpitterA:Frogs\n"
CHAIN = """loc: Cell 0 0 EC1 1 Glades
loc: Orb 0 4 EX1 1 Glades
--@name Baneling %s
--@name SpitterA %s
home: SunkenGladesRunaway
%%s%%shome: P1
	pickup: Cell
home: P2
	conn: P1
		casual Bash
	pickup: Orb
""" % (MISTY_BANELING, GROTTO_SPITTER_A)
OFF = enemytags.off_tokens(())
CLOSED = enemytags.off_tokens(["ClosedDungeons"])


class Parser(unittest.TestCase):
    def test_names_conds_and_tags(self):
        meta, errors = parse(TINY)
        self.assertEqual(errors, [])
        enemy = meta["enemy"]
        self.assertEqual(enemy["names"]["Frog"], SORROW_FROG)
        self.assertEqual(enemy["conds"]["Wall"], ((("Frog", ("vanilla",)),), (("Bird", ("bash",)),)))
        conns = meta["homes"]["SunkenGladesRunaway"]["conns"]
        # a pathless pickup keeps no paths; its tag rides beside them
        self.assertEqual(conns["Cell"]["paths"], [])
        self.assertEqual(conns["Cell"]["enemy_free"], ((("Fronkey", ("Fronkeys",)),),))
        self.assertEqual(conns["Ledge"]["enemy"], [((("Fronkey", ("bash",)),),), None])
        # the conn line's tag holds on every path, and a cond stands in for its branches
        self.assertEqual(conns["Shelf"]["enemy"], [
            ((("Frog", ("vanilla",)),), (("Bird", ("bash",)),)),
            ((("Frog", ("vanilla",)), ("Frog", ("Frogs",))), (("Bird", ("bash",)), ("Frog", ("Frogs",)))),
        ])

    def test_old_readers_see_todays_file(self):
        tagged, _ = parse(TINY)
        plain, _ = parse("\n".join(re.sub(r"\s--.*$", "", l) for l in TINY.splitlines() if not l.startswith("--")))
        for home, info in plain["homes"].items():
            for target, conn in info["conns"].items():
                self.assertEqual(tagged["homes"][home]["conns"][target]["paths"], conn["paths"], (home, target))
        self.assertFalse(any("enemy" in c or "enemy_free" in c for h in plain["homes"].values() for c in h["conns"].values()))

    def test_drafts_are_listed(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@? Fronkey:bash"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["enemy"]["drafts"], [(9, "SunkenGladesRunaway", "Ledge")])

    def test_a_note_after_the_tag_stays_a_comment(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:bash -- thrown at the floor"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0], ((("Fronkey", ("bash",)),),))

    def test_mistakes_are_errors_and_leave_the_path_untagged(self):
        for bad, why in (("--@Fronkey:bash", "a tag is --@ then a space"),
                         ("--@ Fronkey:bash|Frog:vanilla", "spaces around |"),
                         ("--@ Nobody:bash", "has no --@name"),
                         ("--@ Fronkey", "needs a set"),
                         ("--@ Wall:vanilla", "takes no set"),
                         ("--@ Fronkey:bash |", "empty"),
                         ("--@ Fronkey:ba-sh", "words joined with +"),
                         ("--@", "empty tag")):
            meta, errors = parse(TINY.replace("--@ Fronkey:bash", bad))
            self.assertEqual(len(errors), 1, (bad, errors))
            self.assertIn(why, errors[0], bad)
            ledge = meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]
            self.assertEqual(len(ledge["paths"]), 2, bad)
            self.assertNotIn("enemy", ledge, bad)

    def test_a_word_may_end_in_a_double_bash_count(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys(3dbash)+Rhinos"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0],
                         ((("Fronkey", ("Fronkeys(3dbash)", "Rhinos")),),))
        for bad in ("Fronkeys(0dbash)", "Fronkeys(dbash)", "Fronkeys(3hp)", "Fronkeys(3dbash)(2dbash)", "(3dbash)",
                    "Fronkeys/db3", "Fronkeys(3dbash", "Fronkeys(3 dbash)"):
            _, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:" + bad))
            self.assertEqual(len(errors), 1, bad)
            self.assertIn("a filter like (3dbash), (45chase), (25sight) or (40range)", errors[0], bad)

    def test_a_word_may_end_in_a_chase_a_sight_a_shooting_range_or_a_hop(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys(10hop)+Birds(45chase)+Frogs(25sight)+Worms(40range)"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0],
                         ((("Fronkey", ("Fronkeys(10hop)", "Birds(45chase)", "Frogs(25sight)", "Worms(40range)")),),))
        for bad in ("Birds(0chase)", "Birds(chase)", "Birds(45chase)(2dbash)", "Birds(2dbash)(45chase)", "Birds(45reach)",
                    "Birds/chase45", "Frogs(25Sight)", "Worms(40range)(25sight)"):
            _, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:" + bad))
            self.assertEqual(len(errors), 1, bad)
            self.assertIn("a filter like (3dbash), (45chase), (25sight) or (40range)", errors[0], bad)

    def test_a_named_set_stands_for_its_words(self):
        sets = "--@set Shooters = Spiders+floatTurretEnemyFire\n--@set Fliers = Birds+Shooters+Fish(3dbash)\n"
        meta, errors = parse(sets + TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys+Fliers").replace("Bird:bash", "Bird:Shooters+Birds"))
        self.assertEqual(errors, [])
        fliers = ("Birds", "Spiders", "floatTurretEnemyFire", "Fish(3dbash)")
        self.assertEqual(meta["enemy"]["sets"], {"Shooters": fliers[1:3], "Fliers": fliers})
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0], ((("Fronkey", ("Fronkeys",) + fliers),),))
        self.assertEqual(meta["enemy"]["conds"]["Wall"][1], (("Bird", fliers[1:3] + ("Birds",)),))
        for bad, why in (("--@set Shooters = Spiders\n--@set Shooters = Birds", "second declaration"),
                         ("--@set Shooters", "words joined with +"), ("--@set Shooters = Spiders Birds", "words joined with +"),
                         ("--@set Shooters = Spi-ders", "words joined with +"), ("--@set Far_shooters = Spiders", "words joined with +"),
                         ("--@set Shooters = Spiders\n--@set Far = Shooters(40range)", "takes no filter")):
            _, errors = parse(bad + "\n" + TINY)
            self.assertEqual(len(errors), 1, (bad, errors))
            self.assertIn(why, errors[0], bad)
        _, errors = parse("--@set Shooters = Spiders\n" + TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Shooters(3dbash)"))
        self.assertIn("takes no filter", errors[0])

    def test_a_second_tag_or_one_after_a_note_is_an_error(self):
        for line, kept in (("--@ Fronkey:bash --@ Frog:vanilla", ((("Fronkey", ("bash",)),),)),
                           ("-- thrown at the floor --@ Frog:vanilla", None)):
            meta, errors = parse(TINY.replace("--@ Fronkey:bash", line))
            self.assertEqual(len(errors), 1, (line, errors))
            self.assertIn("a line takes one tag", errors[0])
            self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"].get("enemy", [None])[0], kept, line)

    def test_declarations_are_checked(self):
        for line, why in (("--@cond Late = Frog:vanilla --@ Bird:bash", "a line takes one tag"),
                          ("--@name Toad 1 2 3", "four numbers"),
                          ("--@name Toad 1 2 3 x", "four numbers"),
                          ("--@name Wall 1 2 3 4", "second declaration"),
                          ("--@cond Loop = Loop", "refers to itself"),
                          ("--@cond Bare Frog:vanilla", "--@cond Bare = <tag>"),
                          ("--@ Frog:vanilla", "no path, conn or pickup")):
            _, errors = parse(TINY.replace("home: Ledge\n", line + "\nhome: Ledge\n"))
            self.assertTrue(any(why in e for e in errors), (line, errors))

    def test_a_tag_on_a_home_line_is_refused(self):
        _, errors = parse(TINY.replace("home: Ledge", "home: Ledge --@ Frog:vanilla"))
        self.assertIn("on a home: line", errors[0])

    def test_the_real_file_parses_without_errors(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ori_load_file(AREAS, True)
        errors = [l for l in out.getvalue().splitlines() if l.startswith("[ERROR]") or l.startswith("[FATAL]")]
        self.assertEqual(errors, [])


class Lints(unittest.TestCase):
    def test_the_real_file_is_clean(self):
        self.assertEqual(enemytags.lint(get_areas()), [])

    def test_the_fixture_is_clean(self):
        self.assertEqual(enemytags.lint(parse(TINY)[0]), [])

    def test_each_lint_bites(self):
        cases = (
            (TINY.replace(SORROW_BIRD, "1 2 3 4"), "guid 1 2 3 4 is not in enemies.json"),
            (TINY.replace("--@name Bird %s" % SORROW_BIRD, "--@name Bird %s" % SORROW_FROG), "already names"),
            (TINY.replace("Fronkey:bash", "Fronkey:Dragons"), "Dragons is not a kind, prefab or capability"),
            (TINY.replace("Fronkey:bash", "Fronkey:Frogs"), "no branch is met by the vanilla enemies"),
            (TINY.replace("Frog:vanilla | Bird:bash", "Frog:Worms | Bird:Fish"), "--@cond Wall: no branch"),
            (TINY.replace(SORROW_FROG, enemyroll.WILHELM).replace("Frog:vanilla | Bird:bash", "Frog:bash | Bird:bash"),
             "--@cond Wall: every roll meets Frog, so the other branches never bind"),
        )
        for text, why in cases:
            meta, errors = parse(text)
            self.assertEqual(errors, [])
            problems = enemytags.lint(meta)
            self.assertTrue(any(why in p for p in problems), (why, problems))

    def test_a_set_named_like_a_kind_or_holding_a_word_nobody_knows_is_a_lint(self):
        for line, why in (("--@set Birds = Spiders", "already means something"), ("--@set Odd = Dragons", "Dragons is not a kind, prefab or capability")):
            meta, errors = parse(line + "\n" + TINY)
            self.assertEqual(errors, [])
            self.assertTrue(any(why in p for p in enemytags.lint(meta)), (line, enemytags.lint(meta)))

    def test_a_table_missing_health_is_an_error_not_an_unknown_word(self):
        meta = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys(9dbash)"))[0]
        with mock.patch.dict(enemytags._expanded, clear=True), \
                mock.patch.object(enemytags, "health", side_effect=KeyError("zones")):
            self.assertRaises(KeyError, enemytags.compiled, meta)

    def test_a_held_slot_rolls_only_inside_its_bound(self):
        t = enemyroll.table()
        held = [i for i in range(len(t["placements"])) if enemytags.bound(i) is not None]
        self.assertIn(slot(enemyroll.WILHELM), held)
        for opts in (None, enemyopts.PRESETS["Chaos"], {"wilhelm": "on"}):
            for seed in range(20):
                rolls = enemytags.rolled(enemyroll.roll(str(seed), 1, opts))
                for i in held:
                    self.assertIn(rolls[i], enemytags.bound(i), (opts, seed, i))

    def test_capabilities_resolve_from_the_table(self):
        vocab = enemytags.vocabulary()
        t = enemyroll.table()
        self.assertEqual({k["name"] for k in t["kinds"] if set(k["prefabs"]) <= vocab["bash"]},
                         {k["name"] for k in t["kinds"] if "bash" in k["flags"]})
        self.assertIn("fastSpitterEnemy", vocab["shot"])
        self.assertNotIn(enemyroll.LASER, vocab["shot"])
        self.assertEqual(vocab["blast"], {"kamikazeSootEnemy", "dropSlugEnemy", "dropSlugFireEnemy"})
        self.assertEqual(vocab["land"], {"jumperEnemy"})
        frog = slot(SORROW_FROG)
        prefabs = lambda *words: {enemytags.prefab_of(r, frog) for r in enemytags.expand(words, frog)}
        self.assertEqual(prefabs("vanilla"), {"fastSpitterEnemy"})
        self.assertEqual(prefabs("Frogs", "Birds"), {"spitterEnemy", "fastSpitterEnemy", "dashOwlEnemy"})
        # a set holds every variant of the prefabs it names, and the slot's own enemy where it is one of them
        fast = {i for i, v in enumerate(t["variants"]) if v["prefab"] == "fastSpitterEnemy"}
        self.assertEqual(enemytags.expand(("vanilla",), frog), {None} | fast)
        self.assertNotIn(None, enemytags.expand(("Birds",), frog))


CASUAL = enemytags.path_tags(["casual-core"])
EXPERT = enemytags.path_tags(["casual-core", "standard-core", "expert-core"])


class Filters(unittest.TestCase):
    """(Ndbash) keeps the enemies whose body takes N double bashes at the slot, with Standard options' health on Normal."""

    def test_a_rolled_enemy_has_the_health_its_zone_gives_it(self):
        weak = next(i for i, v in enumerate(enemyroll.table()["variants"])
                    if v["prefab"] == "jumperEnemy" and v["health"] == 20 and v["home"] == 0.875)
        self.assertEqual((enemytags.health(slot(SORROW_FRONKEY), weak), enemytags.health(slot(VALLEY_FRONKEY), weak)), (28, 21))
        self.assertIn(weak, at(SORROW_FRONKEY, "Fronkeys(6dbash)"))
        self.assertNotIn(weak, at(SORROW_FRONKEY, "Fronkeys(7dbash)"))
        self.assertNotIn(weak, at(VALLEY_FRONKEY, "Fronkeys(6dbash)"))

    def test_the_slots_own_enemy_keeps_its_own_health(self):
        own = enemyroll.table()["placements"][slot(VALLEY_FRONKEY)]["variant"]
        self.assertEqual((enemytags.health(slot(VALLEY_FRONKEY), None), enemytags.health(slot(VALLEY_FRONKEY), own)), (20, 31))
        self.assertIn(None, at(VALLEY_FRONKEY, "Fronkeys(4dbash)"))
        self.assertNotIn(None, at(VALLEY_FRONKEY, "Fronkeys(5dbash)"))
        self.assertIn(own, at(VALLEY_FRONKEY, "Fronkeys(5dbash)"))

    def test_a_double_bash_is_one_hit_and_two_off_a_body_ori_flies_through(self):
        t, at_slot = enemyroll.table(), slot(VALLEY_FRONKEY)
        for i, v in enumerate(t["variants"]):
            health, count = enemytags.health(at_slot, i), enemytags.double_bashes(at_slot, i)
            if v["kind"] in ("Fronkeys", "Frogs"):
                self.assertTrue(5 * (count - 1) < health <= 5 * count, i)
            elif v["kind"] in ("Birds", "Fish", "DropSlugs"):
                self.assertTrue(10 * (count - 1) < health <= 10 * count, i)

    def test_a_purple_door_room_gives_whatever_rolls_there_its_own_enemys_health(self):
        bird = slot(BLACKROOT_ARENA_BIRD)
        self.assertEqual({enemytags.health(bird, r) for r in at(BLACKROOT_ARENA_BIRD, "Birds", "Fronkeys")}, {28})
        self.assertEqual(at(BLACKROOT_ARENA_BIRD, "Birds(3dbash)"), at(BLACKROOT_ARENA_BIRD, "Birds"))
        self.assertEqual(at(BLACKROOT_ARENA_BIRD, "Birds(4dbash)"), frozenset())

    def test_bash_never_kills_a_rhino_or_a_baneling_and_finds_no_body_on_the_rest(self):
        t = enemyroll.table()
        kinds = lambda *names: {i for i, v in enumerate(t["variants"]) if v["kind"] in names}
        self.assertEqual(at(VALLEY_FRONKEY, "bash(40dbash)"), kinds("Rhinos", "Banelings"))
        for word in ("Worms(1dbash)", "Elementals(1dbash)", "Sharks(1dbash)"):
            self.assertEqual(at(VALLEY_FRONKEY, word), frozenset(), word)
        self.assertEqual(at(VALLEY_FRONKEY, "Fronkeys(1dbash)"), kinds("Fronkeys") | {None})

    def test_a_filter_no_enemy_meets_is_a_lint(self):
        for word in ("Worms(1dbash)", "Frogs(1chase)"):
            meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:bash | Frog:" + word))
            self.assertEqual(errors, [])
            self.assertIn("Frog:%s: no enemy there meets it" % word, enemytags.lint(meta))

    def test_a_repair_keeps_to_the_variants_a_filter_admits(self):
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Fronkey %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Fronkey:Fronkeys(8dbash)\n" % SORROW_FRONKEY)[0]
        sturdy, fronkeys = at(SORROW_FRONKEY, "Fronkeys(8dbash)"), at(SORROW_FRONKEY, "Fronkeys")
        self.assertTrue(fronkeys - sturdy - {None})
        repaired = set()
        for s in range(60):
            plain = enemyroll.roll(str(s), 1, None)[slot(SORROW_FRONKEY)]
            rolled = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)[slot(SORROW_FRONKEY)]
            self.assertIn(rolled, sturdy, s)
            if plain not in sturdy:
                repaired.add(rolled)
        self.assertGreater(len(repaired - {None}), 1, repaired)

    def test_a_chase_range_keeps_the_birds_that_follow_that_far(self):
        t = enemyroll.table()
        self.assertTrue(all((v["chase"] is not None) == (v["kind"] == "Birds") for v in t["variants"]))
        ranges = {i: v["chase"] for i, v in enumerate(t["variants"]) if v["kind"] == "Birds"}
        floor = t["floors"]["dashOwlEnemy"]["MaxDistanceFromStartPosition"]
        for least in (floor, 60, 150):
            for floors in (False, True):
                self.assertEqual(enemytags.expand(("Birds(%dchase)" % least,), slot(SORROW_HOMING_BIRD), floors),
                                 {i for i, r in ranges.items() if (max(r, floor) if floors else r) >= least}, (least, floors))
        # the slot's own bird by its own range, which no floor raises
        own = t["placements"][slot(SORROW_BIRD)]["variant"]
        self.assertIn(None, at(SORROW_BIRD, "Birds(%dchase)" % ranges[own]))
        self.assertNotIn(None, at(SORROW_BIRD, "Birds(%dchase)" % (ranges[own] + 1)))
        self.assertEqual(at(BLACKROOT_ARENA_BIRD, "Birds(45chase)") - {None}, at(SORROW_BIRD, "Birds(45chase)") - {None})
        # only birds have a range
        self.assertEqual(at(VALLEY_FRONKEY, "bash(1chase)"), set(ranges))
        for word in ("Fronkeys(1chase)", "Swarms(1chase)", "Elementals(1chase)"):
            self.assertEqual(at(SORROW_BIRD, word), frozenset(), word)

    def test_a_sight_a_shooting_range_or_a_hop_keeps_what_reaches_that_far(self):
        t, at = enemyroll.table(), slot(SWAMP_MORTAR_WORM)
        for word, column, field in (("fastSpitterEnemy(24sight)", "sight", "SeePlayerDistance"),
                                    ("mortarWormFireEnemy(30range)", "range", "Range"),
                                    ("floatTurretEnemyFire(23range)", "range", "TriggerDistance"),
                                    ("jumperEnemy(10hop)", "hop", "JumpDistance")):
            prefab, least = word.split("(")[0], int(re.match(r"\w+\((\d+)", word).group(1))
            mine = {i: v[column] for i, v in enumerate(t["variants"]) if v["prefab"] == prefab}
            floor = t["floors"][prefab][field]
            self.assertEqual(enemytags.expand((word,), at), {i for i, r in mine.items() if r >= least}, word)
            self.assertEqual(enemytags.expand((word,), at, True), {i for i, r in mine.items() if max(r, floor) >= least}, word)
            self.assertLess(enemytags.expand((word,), at), enemytags.expand((word,), at, True), word)
        # the slot's own worm by its own range, which no minimum raises
        own = t["variants"][t["placements"][at]["variant"]]["range"]
        for floors in (False, True):
            self.assertIn(None, enemytags.expand(("mortarWormEnemy(%drange)" % own,), at, floors))
            self.assertNotIn(None, enemytags.expand(("mortarWormEnemy(%drange)" % (own + 1),), at, floors))
        # a frog sees no farther than its trigger holds; a rolled one's trigger reaches its minimum where they play
        fast = {i for i, v in enumerate(t["variants"]) if v["prefab"] == "fastSpitterEnemy"}
        self.assertTrue(any(t["variants"][i]["sight"] >= 25 for i in fast))
        self.assertEqual(enemytags.expand(("fastSpitterEnemy(25sight)",), at), set())
        self.assertEqual(enemytags.expand(("fastSpitterEnemy(25sight)",), at, True), fast)
        self.assertEqual(enemytags.expand(("fastSpitterEnemy(26sight)",), at, True), set())
        far = [i for i, v in enumerate(t["variants"]) if v["prefab"] == "spitterEnemy" and v["sight"] > 24]
        self.assertTrue(far)
        for floors in (False, True):
            self.assertEqual(enemytags.expand(("spitterEnemy(25sight)",), at, floors), set(), floors)
        # only frogs see, only fronkeys hop, and only worms and elementals shoot from a range
        kinds = lambda *names: {i for i, v in enumerate(t["variants"]) if v["kind"] in names}
        self.assertEqual(enemytags.expand(("bash(1sight)",), at), kinds("Frogs"))
        self.assertEqual(enemytags.expand(("bash(1hop)",), at), kinds("Fronkeys"))
        self.assertEqual(enemytags.expand(("Worms(1range)", "Elementals(1range)", "bash(1range)"), at),
                         kinds("Worms", "Elementals") | {None})

    def test_a_table_missing_chase_is_an_error_not_an_unknown_word(self):
        meta = parse(TINY.replace("--@ Fronkey:bash", "--@ Bird:Birds(45chase)"))[0]
        variants = [{k: v for k, v in row.items() if k != "chase"} for row in enemyroll.table()["variants"]]
        with mock.patch.dict(enemytags._expanded, clear=True), mock.patch.dict(enemyroll.table(), {"variants": variants}):
            self.assertRaises(KeyError, enemytags.compiled, meta)

    def test_a_rolled_bird_chases_at_least_the_minimum_where_its_world_plays_them_and_a_placed_one_its_own_range(self):
        t, at = enemyroll.table(), slot(SORROW_HOMING_BIRD)
        floor = t["floors"]["dashOwlEnemy"]["MaxDistanceFromStartPosition"]
        own = t["placements"][at]["variant"]
        self.assertLess(t["variants"][own]["chase"], floor)
        for floors in (False, True):
            self.assertEqual(enemytags.chase(at, None, floors), t["variants"][own]["chase"])
        # the slot's own variant, rolled there, is a roll
        self.assertEqual(enemytags.chase(at, own, True), floor)
        for i, v in enumerate(t["variants"]):
            self.assertEqual(enemytags.chase(at, i, True), max(v["chase"], floor) if v["kind"] == "Birds" else 0, i)
            self.assertEqual(enemytags.chase(at, i), v["chase"] or 0, i)

    def test_a_world_without_the_minimums_repairs_to_birds_that_chase_far_enough_themselves(self):
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Bird %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Bird:Birds(45chase)\n" % SORROW_BIRD)[0]
        at = slot(SORROW_BIRD)
        short = {i for i, v in enumerate(enemyroll.table()["variants"]) if v["kind"] == "Birds" and v["chase"] < 45}
        kept = set()
        for s in range(60):
            self.assertNotIn(enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)[at], short, s)
            kept.add(enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta, floors=True)[at])
        self.assertTrue(kept & short)
        rolls = vanilla_rolls()
        rolls[at] = min(short)
        conn = meta["homes"]["SunkenGladesRunaway"]["conns"]["Cell"]
        self.assertEqual(enemytags.EnemyLogic(rolls, meta, floors=True).paths("SunkenGladesRunaway", "Cell", conn), [])
        self.assertIsNone(enemytags.EnemyLogic(rolls, meta).paths("SunkenGladesRunaway", "Cell", conn))

    def test_a_repair_keeps_to_the_birds_a_chase_range_admits(self):
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Bird %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Bird:Birds(60chase)\n" % WILHELM_BIRD)[0]
        far, birds = at(WILHELM_BIRD, "Birds(60chase)"), at(WILHELM_BIRD, "Birds")
        self.assertTrue(birds - far)
        repaired = set()
        for s in range(60):
            plain = enemyroll.roll(str(s), 1, None)[slot(WILHELM_BIRD)]
            rolled = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)[slot(WILHELM_BIRD)]
            self.assertIn(rolled, far, s)
            if plain not in far:
                repaired.add(rolled)
        self.assertGreater(len(repaired - {None}), 1, repaired)


class Repair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = get_areas()

    def test_a_slot_may_narrow_only_where_its_tag_gates_an_edge(self):
        meta = parse(TINY)[0]
        casual, expert = enemytags.uses(meta, CASUAL), enemytags.uses(meta, EXPERT)
        frog, fronkey = slot(SORROW_FROG), slot(VALLEY_FRONKEY)
        self.assertEqual(casual[frog], [at(SORROW_FROG, "fastSpitterEnemy")])
        self.assertEqual(expert[frog], [at(SORROW_FROG, "fastSpitterEnemy"), at(SORROW_FROG, "Frogs")])
        self.assertEqual(casual[slot(SORROW_BIRD)], [bash_at(SORROW_BIRD)])
        # the Stomp path opens the Ledge whatever the fronkey rolls, unless the variations turn it off
        self.assertEqual(casual[fronkey], [at(VALLEY_FRONKEY, "Fronkeys")])
        meta = parse(TINY.replace("casual Stomp", "casual Stomp OpenWorld"))[0]
        self.assertEqual(enemytags.uses(meta, CASUAL)[fronkey], [at(VALLEY_FRONKEY, "Fronkeys")])
        self.assertEqual(enemytags.uses(meta, CASUAL, OFF)[fronkey],
                         [at(VALLEY_FRONKEY, "Fronkeys"), bash_at(VALLEY_FRONKEY)])

    def test_a_roll_that_cuts_nothing_is_the_free_roll(self):
        meta = parse(LONE % ("Baneling:bash", "Baneling:bash | SpitterA:Frogs"))[0]
        for tags in (CASUAL, EXPERT):
            whole, free = reach(meta, tags, off=OFF), 0
            for opts in (None, enemyopts.PRESETS["Chaos"]):
                for s in range(6):
                    plain = enemyroll.roll(str(s), 1, opts)
                    if reach(meta, tags, plain, OFF) == whole:
                        free += 1
                        self.assertEqual(enemytags.roll_world(str(s), 1, opts, tags, OFF, meta), plain, s)
            self.assertGreater(free, 0)

    def test_no_tags_no_change(self):
        meta = parse(untagged_text())[0]
        for seed in ("a", "b"):
            self.assertEqual(enemytags.roll_world(seed, 1, None, EXPERT, meta=meta), enemyroll.roll(seed, 1, None))

    def test_an_untagged_scene_rolls_as_it_did(self):
        meta = parse(TINY)[0]
        t = enemyroll.table()
        # the shooter cap ties a scene's rolls together, so only other scenes are untouched
        scenes = {t["placements"][s]["scene"] for s in enemytags.uses(meta, EXPERT)}
        for seed in ("a", "b", "c"):
            plain = enemyroll.roll(seed, 1, None)
            tagged = enemytags.roll_world(seed, 1, None, EXPERT, meta=meta)
            for i, p in enumerate(t["placements"]):
                if p["scene"] not in scenes:
                    self.assertEqual(tagged[i], plain[i], (seed, i))

    def test_a_cut_is_repaired_with_kinds_that_meet_the_tag(self):
        meta = parse(LONE % ("Baneling:bash", "Baneling:bash"))[0]
        repaired = set()
        for s in range(60):
            plain = enemyroll.roll(str(s), 1, None)
            rolls = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)
            self.assertIn(roll_at(rolls, MISTY_BANELING), bash_at(MISTY_BANELING), s)
            if roll_at(plain, MISTY_BANELING) not in bash_at(MISTY_BANELING):
                repaired.add(kind(rolls, MISTY_BANELING))
            else:
                self.assertEqual(rolls, plain, s)
        # not straight to vanilla: the repair rolls among every kind that meets it
        self.assertGreater(len(repaired - {"Banelings"}), 1, repaired)

    def test_a_roll_that_cuts_a_place_off_is_repaired(self):
        meta = parse(TINY)[0]
        frogs = 0
        for s in range(40):
            # a frog can't open the cell
            frogs += kind(enemyroll.roll(str(s), 1, None), VALLEY_FRONKEY) == "Frogs"
            self.assertEqual(kind(enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta), VALLEY_FRONKEY), "Fronkeys", s)
        self.assertGreater(frogs, 0)

    def test_the_repair_walks_from_the_worlds_own_start(self):
        # the Glades has a way to the Cell that this start is shut out of
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Baneling %s\nhome: SunkenGladesRunaway\n\tpickup: Cell\n"
                     "home: P1\n\tpickup: Cell --@ Baneling:bash\n" % MISTY_BANELING)[0]
        bash, cut = bash_at(MISTY_BANELING), 0
        for s in range(20):
            plain = enemyroll.roll(str(s), 1, None)
            cut += roll_at(plain, MISTY_BANELING) not in bash
            self.assertEqual(enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta), plain, s)
            self.assertIn(roll_at(enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta, start="P1"), MISTY_BANELING), bash, s)
        self.assertGreater(cut, 0)

    def test_a_place_an_earlier_hand_reaches_only_by_a_tagged_enemy_keeps_the_enemy(self):
        # Stomp leads to the Orb, and Stomp or the baneling to the Cell
        meta = parse("loc: Cell 0 0 EC1 1 Glades\nloc: Orb 0 4 EX1 1 Glades\n--@name Baneling %s\n--@name SpitterA %s\n"
                     "home: SunkenGladesRunaway\n\tpickup: Cell\n\t\tcasual Stomp\n\t\tcasual Bash --@ Baneling:bash\n"
                     "\tconn: P1\n\t\tcasual Stomp\nhome: P1\n\tpickup: Orb --@ SpitterA:Frogs\n" % (MISTY_BANELING, GROTTO_SPITTER_A))[0]
        bash, cut = bash_at(MISTY_BANELING), 0
        for s in range(15):
            plain = enemyroll.roll(str(s), 1, None)
            cut += roll_at(plain, MISTY_BANELING) not in bash
            roll = lambda **kw: enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta, **kw)
            self.assertEqual(roll_at(roll(), MISTY_BANELING), roll_at(plain, MISTY_BANELING), s)
            for without in ({"off": {"Stomp"}}, {"earlier": [frozenset({"Stomp"})]}):
                self.assertIn(roll_at(roll(**without), MISTY_BANELING), bash, (s, without))
            # what only the full hand reaches is kept as well
            self.assertEqual(kind(roll(earlier=[frozenset({"Stomp"})]), GROTTO_SPITTER_A), "Frogs", s)
        self.assertGreater(cut, 0)

    def test_a_cond_on_several_slots_is_repaired_as_a_group(self):
        meta = parse(LONE % ("Pair", "Pair"))[0]
        half = 0
        for s in range(60):
            plain = enemyroll.roll(str(s), 1, None)
            half += (kind(plain, GROTTO_SPITTER_A) == "Frogs") != (kind(plain, GROTTO_SPITTER_B) == "Frogs")
            rolls = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)
            self.assertEqual((kind(rolls, GROTTO_SPITTER_A), kind(rolls, GROTTO_SPITTER_B)), ("Frogs", "Frogs"), s)
        self.assertGreater(half, 0)

    def test_a_repair_moves_the_fewest_slots(self):
        meta = parse(LONE % ("Baneling:bash | Pair", "Baneling:bash | Pair"))[0]
        bash, seen = bash_at(MISTY_BANELING), 0
        for s in range(60):
            plain = enemyroll.roll(str(s), 1, None)
            spitters = (kind(plain, GROTTO_SPITTER_A), kind(plain, GROTTO_SPITTER_B))
            if roll_at(plain, MISTY_BANELING) in bash or "Frogs" in spitters:
                continue
            seen += 1
            rolls = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)
            self.assertIn(roll_at(rolls, MISTY_BANELING), bash, s)
            self.assertEqual([rolls[slot(g)] for g in (GROTTO_SPITTER_A, GROTTO_SPITTER_B)],
                             [plain[slot(g)] for g in (GROTTO_SPITTER_A, GROTTO_SPITTER_B)], s)
        self.assertGreater(seen, 0)

    def test_a_pick_a_later_one_makes_needless_is_dropped(self):
        bash = bash_at(MISTY_BANELING)
        for order in ((TO_P1, TO_P2), (TO_P2, TO_P1)):
            meta, both = parse(CHAIN % order)[0], 0
            for s in range(60):
                plain = enemyroll.roll(str(s), 1, None)
                if roll_at(plain, MISTY_BANELING) in bash or kind(plain, GROTTO_SPITTER_A) == "Frogs":
                    continue
                both += 1
                rolls = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)
                self.assertEqual(rolls[slot(MISTY_BANELING)], plain[slot(MISTY_BANELING)], (order, s))
                self.assertEqual(kind(rolls, GROTTO_SPITTER_A), "Frogs", (order, s))
            self.assertGreater(both, 0)

    def test_a_tag_no_vanilla_roll_meets_is_left_alone(self):
        meta = parse(LONE % ("Baneling:Sharks", "Pair"))[0]
        self.assertTrue(enemytags.lint(meta))
        for s in range(20):
            plain = enemyroll.roll(str(s), 1, None)
            with mock.patch.object(enemyroll, "roll", wraps=enemyroll.roll) as spy:
                rolls = enemytags.roll_world(str(s), 1, None, CASUAL, meta=meta)
            self.assertLessEqual(spy.call_count, 2, s)
            self.assertEqual(rolls[slot(MISTY_BANELING)], plain[slot(MISTY_BANELING)], s)
            self.assertEqual((kind(rolls, GROTTO_SPITTER_A), kind(rolls, GROTTO_SPITTER_B)), ("Frogs", "Frogs"), s)

    def stub(self, rolled):
        """A roll() whose placements are vanilla but the Misty baneling and the Grotto spitter, as rolled(allowed) says."""
        def roll(seed, world, opts, allowed=None, redo=None):
            rolls = vanilla_rolls()
            for guid, prefab in rolled(allowed or {}).items():
                rolls[slot(guid)] = variant(prefab)
            return rolls
        return roll

    def test_a_tag_the_reroll_unmeets_is_repaired_next_pass(self):
        meta = parse(LONE % ("Baneling:bash", "SpitterA:Frogs"))[0]
        baneling, spitter = slot(MISTY_BANELING), slot(GROTTO_SPITTER_A)

        def rolled(allowed):
            # narrowing the baneling alone takes the spitter's frog, as the shooter cap can
            if baneling not in allowed:
                return {MISTY_BANELING: "mortarWormEnemy"}
            return {} if spitter in allowed else {GROTTO_SPITTER_A: "acidSlugEnemy"}
        with mock.patch.object(enemyroll, "roll", side_effect=self.stub(rolled)) as spy:
            rolls = enemytags.roll_world("s", 1, None, CASUAL, meta=meta)
        self.assertEqual(spy.call_count, 3)
        self.assertEqual(set(spy.call_args[0][3]), {baneling, spitter})
        self.assertEqual(reach(meta, CASUAL, rolls), reach(meta, CASUAL))

    def test_the_vanilla_pin_catches_a_roll_that_strays_from_its_sets(self):
        meta = parse(LONE % ("Baneling:bash", "SpitterA:Frogs"))[0]
        baneling = slot(MISTY_BANELING)
        pinned = frozenset([None])
        stray = self.stub(lambda allowed: {} if allowed.get(baneling) == pinned else {MISTY_BANELING: "mortarWormEnemy"})
        with mock.patch.object(enemyroll, "roll", side_effect=stray) as spy:
            rolls = enemytags.roll_world("s", 1, None, CASUAL, meta=meta)
        self.assertEqual(spy.call_args[0][3][baneling], pinned)
        self.assertIsNone(rolls[baneling])

    def test_the_vanilla_pin_meets_a_filtered_tag(self):
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Fronkey %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Fronkey:Fronkeys(4dbash)\n" % SORROW_FRONKEY)[0]
        fronkey = slot(SORROW_FRONKEY)
        narrowed = at(SORROW_FRONKEY, "Fronkeys(4dbash)")

        def roll(seed, world, opts, allowed=None, redo=None):
            # strays while unpinned, then takes the weakest roll its pin allows
            rolls, held = vanilla_rolls(), (allowed or {}).get(fronkey)
            rolls[fronkey] = (variant("mortarWormEnemy") if held in (None, narrowed)
                              else min(held, key=lambda r: enemytags.health(fronkey, r)))
            return rolls
        with mock.patch.object(enemyroll, "roll", side_effect=roll):
            rolls = enemytags.roll_world("s", 1, None, CASUAL, meta=meta)
        self.assertIn(rolls[fronkey], narrowed)

    def test_the_repair_leaves_nothing_cut(self):
        chaos = enemyopts.PRESETS["Chaos"]
        for meta, seeds in ((self.real, 4), (only_tagged(self.real), 8)):
            for preset in PRESETS:
                tags = enemytags.path_tags(lp.value for lp in presets[preset])
                for off in (OFF, CLOSED):
                    whole = reach(meta, tags, off=off)
                    for opts in (None, chaos):
                        for s in range(seeds):
                            rolls = enemytags.roll_world(str(s), 1, opts, tags, off, meta)
                            self.assertEqual(reach(meta, tags, rolls, off), whole, (preset, off, opts, s))

    def test_the_same_inputs_give_the_same_roll(self):
        meta = only_tagged(self.real)
        tags = enemytags.path_tags(lp.value for lp in presets["Expert"])
        first = [enemytags.roll_world(str(s), 1, None, tags, meta=meta) for s in range(4)]
        enemytags.roll_world("other", 2, None, CASUAL, meta=parse(TINY)[0])
        self.assertEqual([enemytags.roll_world(str(s), 1, None, tags, meta=meta) for s in range(4)], first)

    def test_the_hash_seed_changes_nothing(self):
        code = "from test.enemy_tags_test import repair_digest; print(repair_digest())"
        outs = {subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=dict(os.environ, PYTHONHASHSEED=h),
                               capture_output=True, text=True, check=True).stdout for h in ("1", "2")}
        self.assertEqual(len(outs), 1, outs)


class Resolution(unittest.TestCase):
    def setUp(self):
        self.meta = parse(TINY)[0]
        self.conns = self.meta["homes"]["SunkenGladesRunaway"]["conns"]

    def logic(self, **prefabs):
        rolls = vanilla_rolls()
        for guid, prefab in prefabs.items():
            rolls[slot({"frog": SORROW_FROG, "bird": SORROW_BIRD, "fronkey": VALLEY_FRONKEY}[guid])] = variant(prefab)
        return enemytags.EnemyLogic(rolls, self.meta)

    def paths(self, logic, target):
        return logic.paths("SunkenGladesRunaway", target, self.conns[target])

    def test_vanilla_meets_everything(self):
        logic = self.logic()
        for target, conn in self.conns.items():
            self.assertEqual(self.paths(logic, target), conn["paths"], target)

    def test_an_unmet_tag_drops_its_path_and_a_pathless_conn_closes(self):
        logic = self.logic(fronkey="spitterEnemy")
        self.assertEqual(self.paths(logic, "Ledge"), self.conns["Ledge"]["paths"])
        self.assertIsNone(self.paths(logic, "Cell"))
        logic = self.logic(fronkey="mortarWormEnemy")
        self.assertEqual(self.paths(logic, "Ledge"), [(["casualCore"], "Stomp")])

    def test_a_drop_slime_hanging_over_its_slot_meets_no_tag(self):
        drops = frozenset(next(k for k in enemyroll.table()["kinds"] if k["name"] == "DropSlugs")["variants"])
        bash = enemytags.rolls_of(enemytags.vocabulary()["bash"], slot(VALLEY_FRONKEY))
        self.assertEqual(at(VALLEY_FRONKEY, "bash", "DropSlugs"), bash - drops)
        self.assertLessEqual(drops, bash_at(SORROW_BIRD))
        self.assertEqual(self.paths(self.logic(fronkey="dropSlugEnemy"), "Ledge"), [(["casualCore"], "Stomp")])

    def test_either_branch_will_do(self):
        self.assertEqual(len(self.paths(self.logic(frog="mortarWormEnemy"), "Shelf")), 1)
        self.assertIsNone(self.paths(self.logic(frog="mortarWormEnemy", bird="mortarWormEnemy"), "Shelf"))
        # the Glide path wants a frog there too
        self.assertEqual(self.paths(self.logic(frog="spitterEnemy"), "Shelf"), self.conns["Shelf"]["paths"])

    def test_a_bonus_read_entry_counts_as_vanilla(self):
        rolls = vanilla_rolls()
        rolls[slot(VALLEY_FRONKEY)] = "b40"
        self.assertEqual(enemytags.EnemyLogic(rolls, self.meta).paths("SunkenGladesRunaway", "Cell", self.conns["Cell"]), [])

    def test_arena_kills_ride_the_same_rule(self):
        meta = get_areas()
        t = enemyroll.table()
        rolls = vanilla_rolls()
        spot = next(i for i, p in enumerate(t["placements"]) if p["arena"] and p["scene"] == "ginsoTreePuzzles")
        rolls[spot] = variant("floatTurretEnemyFire")
        logic = enemytags.EnemyLogic(rolls, meta)
        conn = meta["homes"]["LowerGinsoTree"]["conns"]["GinsoMiniBossDoor"]
        grown = [p for path in conn["paths"] for p in enemyroll.kill_paths(path, ["Elementals"])]
        self.assertEqual(logic.paths("LowerGinsoTree", "GinsoMiniBossDoor", conn), grown)
        self.assertEqual(logic.paths("LowerGinsoTree", "GinsoMiniBossDoor", conn, kills=False), conn["paths"])


class Generator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.untagged = os.path.join(tempfile.mkdtemp(prefix="areas_"), "areas.ori")
        with open(cls.untagged, "w", encoding="utf-8", newline="\n") as f:
            f.write(untagged_text())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(os.path.dirname(cls.untagged), ignore_errors=True)

    def test_without_enemy_rando_the_tags_change_nothing(self):
        from test.cli_helpers import cli_params
        from test.enemy_rando_test import areas_after_form
        tagged = areas_after_form(cli_params([]))
        plain = areas_after_form(cli_params(["--areas-ori-path", self.untagged]))
        self.assertEqual(sorted(tagged), sorted(plain))
        for name in tagged:
            self.assertEqual([(c.target, c.get_requirements()) for c in tagged[name].connections],
                             [(c.target, c.get_requirements()) for c in plain[name].connections], name)

    def test_a_world_rolls_once_however_many_attempts_its_seed_takes(self):
        from seedbuilder.generator import SeedGenerator
        from test.cli_helpers import cli_lines
        real, attempts = SeedGenerator.placeItems, []

        def counting(gen, *a, **k):
            attempts.append(1)
            return real(gen, *a, **k)
        for seed in map(str, range(12)):
            attempts.clear()
            with mock.patch.object(SeedGenerator, "placeItems", counting), \
                    mock.patch.object(enemytags, "roll_world", wraps=enemytags.roll_world) as spy:
                cli_lines(["--enemy-rando"], seed=seed)
            if len(attempts) > 1:
                self.assertEqual(spy.call_count, 1, seed)
                return
        self.fail("no seed took a second attempt")

    def test_a_seed_parses_areas_once_and_changes_nothing_in_the_parse(self):
        from seedbuilder import generator
        from test.cli_helpers import cli_lines
        flags = ["--players", "2", "--share-mode", "multiworld", "--tracking", "--enemy-rando", "--entrance", "--world-tour", "4", "--open-world"]
        place, parse, attempts, parses = generator.SeedGenerator.placeItems, generator.get_areas, [], []
        with mock.patch.object(generator.SeedGenerator, "placeItems", lambda sg, *a, **k: attempts.append(1) or place(sg, *a, **k)), \
                mock.patch.object(generator, "get_areas", lambda *a: parses.append(parse(*a)) or parses[-1]):
            for seed in ("0", "1", "2"):
                cli_lines(flags, seed=seed)
        self.assertGreater(len(attempts), 3)
        self.assertEqual(len(parses), 3)
        for meta in parses:
            self.assertEqual(meta, parse())

    def test_a_whole_seed_stores_the_repaired_roll(self):
        from test.cli_helpers import cli_lines, cli_params
        for seed in ("one", "two", "three"):
            files = cli_lines(["--enemy-rando"], seed=seed)
            line = next(l for l in files["randomizer0.bfr"] if l.startswith(enemyroll.META_PREFIX))
            tags = enemytags.path_tags(lp.value for lp in cli_params(["--enemy-rando"], seed=seed).logic_paths)
            off = self.offs(["--enemy-rando"])[1][-1]
            self.assertEqual(enemyroll.rolls_of(line), enemytags.roll_world(seed, 1, None, tags, off, floors=True))

    def offs(self, extra, attempt=1):
        """The generator's enemy_offs for these flags past the start's own kit, as that attempt finds them."""
        from seedbuilder.generator import SeedGenerator
        from test.cli_helpers import cli_lines
        real, seen = SeedGenerator.enemy_offs, []

        def spy(gen):
            seen.append(real(gen))
            if len(seen) == attempt:
                raise KeyboardInterrupt()
            return seen[-1]
        stuck = mock.patch.object(SeedGenerator, "open_free_connections", side_effect=lambda: (False, Counter(), Counter()))
        with mock.patch.object(SeedGenerator, "enemy_offs", spy), stuck, self.assertRaises(KeyboardInterrupt):
            cli_lines(["--enemy-rando"] + extra)
        return {p: steps[1:] for p, steps in seen[-1].items()}

    def test_the_repair_counts_only_what_a_worlds_pool_and_start_give(self):
        never = {"OpenWorld", "Keysanity", "TPGlades", "TPBlackroot"}
        dungeons = {"TPGinso", "TPHoru"}
        cells = {"Ability=3", "Ability=6", "Ability=12", "Energy=6", "Energy=7"} | {"Health=%d" % n for n in range(4, 16)}
        every = {"TP" + zone for zone in ("Glades", "Grove", "Swamp", "Grotto", "Ginso", "Valley", "Forlorn", "Sorrow", "Horu", "Blackroot")}
        for flags, off in (([], never), (["--competitive"], never | dungeons), (["--hard"], never | dungeons | cells | {"TPForlorn"}),
                           (["--bonus-lite"], never - {"TPBlackroot"}), (["--bonus-pickups"], never - {"TPBlackroot"}),
                           (["--closed-dungeons"], never | dungeons | {"Open"}), (["--open-world"], never - {"OpenWorld"}),
                           (["--keysanity"], never - {"Keysanity"} | {"Keystone=2", "Keystone=4"}),
                           (["--no-tps"], never | every), (["--no-tps", "--start", "Grove"], (never | every) - {"TPGrove"}),
                           (["--start", "Sorrow", "--hard", "--starting-health", "5"],
                            (never | dungeons | cells | {"TPForlorn"}) - {"TPGlades", "Health=4", "Health=5"}),
                           (["--keymode", "Shards"], never), (["--keymode", "Free"], never), (["--keymode", "Clues"], never)):
            self.assertEqual(self.offs(flags)[1], [off], flags)

    def test_a_row_dropped_from_an_overfull_pool_is_not_counted_the_next_time(self):
        world = json.dumps([{"itemPool": {"HC|1": [190], "AC|1": [33], "EC|1": [15]}}])
        cells = {"Ability=3", "Ability=6", "Ability=12", "Energy=6", "Energy=7"}
        first, second = (self.offs(["--world-settings", world], n)[1][-1] for n in (1, 2))
        self.assertEqual((first & cells, second & cells), (frozenset(), cells))

    def test_a_forced_item_counts_from_the_step_that_reaches_its_spot(self):
        locs = get_areas()["locs"]
        spot = lambda name: door_key(int(locs[name]["x"]), int(locs[name]["y"]))
        steps = lambda *rows: [off & {"TPHoru", "GinsoKey", "Stomp", "Health=15"}
                               for off in self.offs(["--competitive", "--fass=" + "|".join("%s:%s" % row for row in rows)])[1]]
        # the first pickup is free, and with no Ginso teleporter the key there is the way to the second
        self.assertEqual(steps((spot("FirstPickup"), "MUEV/0/HC/1"), (spot("LowerGinsoPlant"), "TPHoru"), (2, "SK4")),
                         [{"GinsoKey", "TPHoru", "Health=15"}, {"TPHoru"}, set()])
        # the fourth turn-in, and the final escape, which nothing comes after
        self.assertEqual(steps((36, "TPHoru")), [{"TPHoru"}, set()])
        self.assertEqual(steps((FINALE_LOC, "TPHoru")), [{"TPHoru"}, set()])
        # a buried item is back in the pool once its depth is in reach; an early one counts from the start
        self.assertEqual(steps((20000050, "SK4"), (30000050, "EV0")), [{"Stomp", "TPHoru"}, {"TPHoru"}])
        # neither row adds to a pool without the item
        self.assertEqual(steps((20000050, "TPHoru"), (30000050, "TPHoru")), [{"TPHoru"}] * 2)

    def test_a_roll_leaves_open_what_the_starts_own_kit_opens(self):
        from seedbuilder.generator import SeedGenerator
        from test.cli_helpers import cli_lines
        gens = []

        def stop(gen):
            gens.append(gen)
            raise KeyboardInterrupt()
        flags = ["--enemy-rando", "--start", "Ginso", "--starting-health", "4", "--starting-energy", "2", "--starting-skills", "2"]
        for seed in map(str, range(20)):
            with mock.patch.object(SeedGenerator, "form_areas", stop), self.assertRaises(KeyboardInterrupt):
                cli_lines(flags, seed=seed)
            gen, start = gens.pop(), "GinsoTeleporter"
            tags, kit = gen.logic_path_tags(1), gen.off_tokens(1, {(1, 2)}, enemytags.tokens(gen.meta), pool=False)
            graph = enemytags._graph(gen.meta, enemytags._usable(tags, kit), True)
            self.assertEqual(enemytags._reach(graph, start, gen.enemy_logic[1].met), enemytags._reach(graph, start), seed)

    def test_a_roll_leaves_a_buried_items_depth_in_reach_without_it(self):
        from test.cli_helpers import cli_lines
        for seed in ("0", "1", "2"):
            files = cli_lines(["--enemy-rando", "--preset", "casual", "--fass=20000200:SK4"], seed=seed)
            self.assertIn("randomizer0.bfr", files, seed)

    def test_an_item_another_world_holds_counts_for_its_owner(self):
        def horu(*extra):
            """Whether the Horu teleporter is off at each step, by world."""
            offs = self.offs(["--players", "2", "--share-mode", "multiworld"] + list(extra))
            return [["TPHoru" in off for off in offs[p]] for p in (1, 2)]
        self.assertEqual(horu("--competitive", "--fass", "2.919772:TPHoru@1"), [[True, False], [True, True]])
        self.assertEqual(horu("--fass", "2.919772:TPHoru"), [[False, False], [True, False]])
        # one shared copy serves both worlds
        self.assertEqual(horu("--shared-items", "teleporters", "--fass", "2.919772:TPHoru"), [[True, False], [True, False]])

    def test_enemy_rando_seeds_generate_whatever_their_pool_leaves_out(self):
        from test.cli_helpers import cli_lines
        for pool in ("--competitive", "--hard", "--closed-dungeons"):
            for seed in ("a", "b", "c"):
                files = cli_lines(["--preset", "casual", "--enemy-rando", pool], seed=seed)
                self.assertIn("randomizer0.bfr", files, (pool, seed))

    def test_a_generated_world_rolls_and_reads_with_the_minimums(self):
        from test.cli_helpers import cli_lines
        with mock.patch.object(enemytags, "roll_world", wraps=enemytags.roll_world) as rolls, \
                mock.patch.object(enemytags, "EnemyLogic", wraps=enemytags.EnemyLogic) as logic:
            files = cli_lines(["--enemy-rando"], seed="one")
        self.assertIn("//Enemies=floors=on", files["randomizer0.bfr"])
        self.assertTrue(rolls.call_args_list and all(c[0][6] is True for c in rolls.call_args_list))
        self.assertTrue(logic.call_args_list and all(c[0][2] is True for c in logic.call_args_list))


class Readers(unittest.TestCase):
    def setUp(self):
        from reachable import Map
        self.saved = (Map.areas, Map.entrance_areas, Map.meta, Map.enemy_edges)

    def tearDown(self):
        from reachable import Map
        Map.areas, Map.entrance_areas, Map.meta, Map.enemy_edges = self.saved

    def test_the_tracker_follows_the_roll(self):
        from reachable import Map, full_state
        meta = parse(TINY)[0]
        with mock.patch("reachable.get_areas", return_value=meta):
            Map.areas, Map.enemy_edges = {}, {}
            Map.build()
            plain = set(Map.get_reachable_areas(full_state(), ["casual-core"], need_reached_with=False))
            rolls = vanilla_rolls()
            rolls[slot(VALLEY_FRONKEY)] = variant("mortarWormEnemy")
            rolled = set(Map.get_reachable_areas(full_state(), ["casual-core"], need_reached_with=False, enemy_rolls=rolls))
            no_stomp = set(Map.get_reachable_areas(full_state(["Stomp"]), ["casual-core"], need_reached_with=False, enemy_rolls=rolls))
        self.assertEqual(plain - rolled, {"Cell"})
        self.assertEqual(plain - no_stomp, {"Cell", "Ledge"})

    def test_the_tracker_reads_a_rolled_birds_chase_as_its_world_plays_it(self):
        from reachable import Map, full_state
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Bird %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Bird:Birds(45chase)\n" % SORROW_BIRD)[0]
        rolls = vanilla_rolls()
        rolls[slot(SORROW_BIRD)] = next(i for i, v in enumerate(enemyroll.table()["variants"]) if v["kind"] == "Birds" and v["chase"] < 45)
        with mock.patch("reachable.get_areas", return_value=meta):
            Map.areas, Map.enemy_edges = {}, {}
            Map.build()
            walk = lambda floors: set(Map.get_reachable_areas(full_state(), ["casual-core"], need_reached_with=False,
                                                              enemy_rolls=rolls, enemy_floors=floors))
            self.assertNotIn("Cell", walk(False))
            self.assertIn("Cell", walk(True))
            self.assertNotIn("Cell", walk(False))

    def test_the_tracker_applies_arena_kills(self):
        from reachable import Map, full_state
        t = enemyroll.table()
        rolls = vanilla_rolls()
        spot = next(i for i, p in enumerate(t["placements"]) if p["arena"] and p["scene"] == "ginsoTreePuzzles")
        rolls[spot] = variant("floatTurretEnemyFire")
        killers = enemyroll.KILLERS["Elementals"]
        state = full_state(killers)
        modes = ["casual-core", "standard-core"]
        before = set(Map.get_reachable_areas(state, modes, need_reached_with=False))
        after = set(Map.get_reachable_areas(full_state(killers), modes, need_reached_with=False, enemy_rolls=rolls))
        self.assertIn("GinsoMiniBossDoor", before - after)

    def test_the_ap_yaml_carries_what_the_roll_drops(self):
        from archipelago.convert import ap_variations
        from archipelago.yaml_emit import make_config
        meta = parse(TINY)[0]
        rolls = vanilla_rolls()
        rolls[slot(VALLEY_FRONKEY)] = variant("mortarWormEnemy")
        with mock.patch("seedbuilder.enemytags.get_areas", return_value=meta):
            config = make_config({}, [], {}, ["casual-core"], variations=ap_variations([Variation.ENEMY_RANDO]), enemy_rolls=rolls)
            vanilla = make_config({}, [], {}, ["casual-core"], variations=ap_variations([Variation.ENEMY_RANDO]), enemy_rolls=vanilla_rolls())
            plain = make_config({}, [], {}, ["casual-core"], variations=ap_variations([]), enemy_rolls=rolls)
        self.assertEqual(config["graph_overrides"], [
            {"home": "SunkenGladesRunaway", "target": "Cell", "remove": True},
            {"home": "SunkenGladesRunaway", "target": "Ledge", "paths": [{"tags": ["casualCore"], "reqs": ["Stomp"]}]},
        ])
        self.assertNotIn("graph_overrides", vanilla)
        self.assertNotIn("graph_overrides", plain)

    def test_the_ap_yaml_reads_a_rolled_birds_chase_as_its_world_plays_it(self):
        from archipelago.convert import ap_variations
        from archipelago.yaml_emit import make_config
        meta = parse("loc: Cell 0 0 EC1 1 Glades\n--@name Bird %s\nhome: SunkenGladesRunaway\n"
                     "\tpickup: Cell --@ Bird:Birds(45chase)\n" % SORROW_BIRD)[0]
        rolls = vanilla_rolls()
        rolls[slot(SORROW_BIRD)] = next(i for i, v in enumerate(enemyroll.table()["variants"]) if v["kind"] == "Birds" and v["chase"] < 45)
        with mock.patch("seedbuilder.enemytags.get_areas", return_value=meta):
            config = lambda floors: make_config({}, [], {}, ["casual-core"], variations=ap_variations([Variation.ENEMY_RANDO]),
                                                enemy_rolls=rolls, enemy_floors=floors)
            self.assertEqual(config(False)["graph_overrides"], [{"home": "SunkenGladesRunaway", "target": "Cell", "remove": True}])
            self.assertNotIn("graph_overrides", config(True))

    def test_the_apworld_replaces_an_overridden_edges_paths(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "archipelago", "oride_apworld", "oride", "__init__.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('paths = override.get("paths", paths) + override.get("add_paths", [])', src)

    def test_a_plando_downloads_the_roll_its_name_makes(self):
        from seedbuilder.seedparams import SeedGenParams
        from types import SimpleNamespace
        meta = parse(TINY)[0]
        from enums import LogicPath
        params = SimpleNamespace(seed="En", enemy_rolls=None, sync=SimpleNamespace(mode=None), enemy_opts=None, enemy_floors=False, is_plando=True,
                                 logic_paths=[LogicPath.CASUAL_CORE], variations=[Variation.ENEMY_RANDO], world_params=lambda w: params,
                                 unplaced_tokens=lambda w, m: frozenset())
        with mock.patch("seedbuilder.enemytags.get_areas", return_value=meta), \
                mock.patch.object(enemytags, "roll_world", wraps=enemytags.roll_world) as spy:
            got = SeedGenParams.enemy_rolls_for(params, 1)
        self.assertEqual(got, enemytags.roll_world("En", 1, None, CASUAL, meta=meta))
        # a plando plays without the minimums
        self.assertIs(spy.call_args[1]["floors"], False)
        params.enemy_rolls = {"1": vanilla_rolls()}
        self.assertEqual(SeedGenParams.enemy_rolls_for(params, 1), vanilla_rolls())

    def test_a_world_plays_the_minimums_its_line_says(self):
        from seedbuilder.seedparams import SeedGenParams
        from types import SimpleNamespace
        params = SimpleNamespace(sync=SimpleNamespace(mode=None), enemy_opts=None, enemy_floors=False, is_plando=True, world_params=lambda w: params)
        self.assertIs(SeedGenParams.enemy_floors_for(params, 1), False)
        # a plando game stored before there were any, or a generated seed without them, is older than the tags
        params.enemy_floors = None
        self.assertIsNone(SeedGenParams.enemy_floors_for(params, 1))
        params.is_plando, params.enemy_floors = False, False
        self.assertIsNone(SeedGenParams.enemy_floors_for(params, 1))
        params.enemy_opts = {"floors": "on"}
        self.assertTrue(SeedGenParams.enemy_floors_for(params, 1))
        params.enemy_opts, params.enemy_floors = {"walkers": "off"}, True
        self.assertTrue(SeedGenParams.enemy_floors_for(params, 1))
        self.assertEqual(enemyopts.meta_line(params.enemy_opts, params.enemy_floors), "//Enemies=walkers=off;floors=on")

    def test_an_older_seeds_yaml_leaves_the_tags_unread(self):
        from archipelago import convert
        from types import SimpleNamespace
        from enums import KeyMode
        from seedbuilder.seedparams import SeedGenParams
        for floors, read in ((True, True), (False, None)):
            params = SimpleNamespace(players=1, logic_paths=[], key_mode=KeyMode.CLUES, variations=[], spawn="Glades", start=None, key=None,
                                     ap_death_link=False, enemy_opts=None, enemy_rolls=None, enemy_floors=floors, ks_door_order=None,
                                     ap_mode=False, world_params=lambda w: params, spawn_for=lambda w: "Glades", get_seed_data=lambda w: [])
            with mock.patch.object(convert, "build_ap_config") as build:
                SeedGenParams.ap_config(params, 1)
            self.assertIs(build.call_args[1]["enemy_floors"], read)


class TrackerRoute(tracker_inventory_test.RoutesCase):
    """The tracker's reachable poll walks each world with the minimums its seed plays."""

    def placements(self):
        return []

    def walked(self, floors, rolls, plando=False, key="enemy_floors"):
        from reachable import Map
        params = self.game.params.get()
        params.variations, params.enemy_floors, params.enemy_rolls, params.is_plando = [Variation.ENEMY_RANDO], floors, rolls, plando
        params.put()
        with mock.patch.object(Map, "get_reachable_areas", return_value=[]) as walk:
            self.reach(1)
        return [c[1][key] for c in walk.call_args_list]

    def test_a_generated_seed_walks_with_the_minimums(self):
        self.assertEqual(self.walked(True, {"1": vanilla_rolls(), "2": vanilla_rolls()}), [True, True])

    def test_a_plando_walks_without_them(self):
        self.assertEqual(self.walked(False, {"1": vanilla_rolls(), "2": vanilla_rolls()}, plando=True), [False, False])

    def test_a_plando_game_from_before_the_tags_walks_without_reading_them(self):
        self.assertEqual(self.walked(None, {"1": vanilla_rolls(), "2": vanilla_rolls()}, plando=True), [None, None])

    def test_a_generated_seed_from_before_the_tags_walks_without_reading_them(self):
        self.assertEqual(self.walked(False, {"1": vanilla_rolls(), "2": vanilla_rolls()}), [None, None])


if __name__ == "__main__":
    unittest.main()
