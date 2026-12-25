"""Enemy tags in areas.ori: the parser, the lints, the roll's repair, and the logic following the roll."""
import base64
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
BLACKROOT_FROG = "-1085265029 1116939093 62547864 -69710347"    # a grenade escalation frog; role prefab:spitterEnemy!
SORROW_FRONKEY = "-1066136272 1254715520 1582999968 1163788634"  # the Left Sorrow ice puzzle's, 40 hp
BLACKROOT_ARENA_BIRD = "-286380195 1331973895 -1965207132 394059935"  # a grenade escalation room's, 28 hp
FORLORN_BANELING = "1149132243 1207631429 726726824 -1689590143"  # the Forlorn approach wall's
FORLORN_TREE_FRONKEY = "692748525 1125809836 -543104598 -2048984876"  # the two that carry Ori up to the lever
FORLORN_SHAFT_FRONKEY = "-1857291577 1269212293 1048518332 -1453533795"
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

    def test_a_filter_every_roll_there_meets_with_the_minimums_and_without_is_a_lint(self):
        t = enemyroll.table()
        floor = t["floors"]["dashOwlEnemy"]["MaxDistanceFromStartPosition"]
        own = enemytags.chase(slot(SORROW_BIRD), None)
        dead = "Birds(%dchase)" % min(own, min(v["chase"] for v in t["variants"] if v["kind"] == "Birds"))
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:bash | Bird:" + dead))
        self.assertEqual(errors, [])
        self.assertIn("Bird:%s: every Birds roll there meets the filter" % dead, enemytags.lint(meta))
        # one the minimums alone make dead still sorts the birds of a world without them
        for live in ("Birds(%dchase)" % min(floor, own), "Birds(%dchase)" % (max(floor, own) + 1)):
            self.assertEqual(enemytags.lint(parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:bash | Bird:" + live))[0]), [],
                             live)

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

    def test_the_report_lists_what_each_slot_may_narrow_to_and_what_its_role_leaves(self):
        from enums import LogicPath
        casual = {"Casual": [LogicPath.CASUAL_CORE]}
        lines = enemytags.report(parse(TINY)[0], casual)
        self.assertEqual(lines[:2], ["lint: clean", "Casual: 3 tagged slots"])
        fronkey = next(l for l in lines if VALLEY_FRONKEY in l)
        self.assertIn("role None", fronkey)
        self.assertTrue(fronkey.endswith(": jumperEnemy"), fronkey)
        # the default variations turn the Stomp path off, so the Ledge's tag can narrow
        lines = enemytags.report(parse(TINY.replace("casual Stomp", "casual Stomp OpenWorld"))[0], casual)
        fronkey = next(l for l in lines if VALLEY_FRONKEY in l)
        bash = enemytags.set_text(slot(VALLEY_FRONKEY), bash_at(VALLEY_FRONKEY))
        self.assertTrue(fronkey.endswith(": jumperEnemy | %s" % bash), fronkey)
        green = "loc: Cell 0 0 EC1 1 Glades\n--@name Frog %s\nhome: SunkenGladesRunaway\n\tpickup: Cell --@ Frog:Frogs\n" % BLACKROOT_FROG
        frog = next(l for l in enemytags.report(parse(green)[0], casual) if BLACKROOT_FROG in l)
        self.assertTrue(frog.endswith(": fastSpitterEnemy+spitterEnemy; role leaves spitterEnemy"), frog)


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

    def test_a_lure_path_counts_only_where_its_tag_is_met(self):
        self.meta = parse(TINY.replace("casual Stomp", "standard Lure Stomp\n\t\texpert Lure Climb --@ Fronkey:bash"))[0]
        self.conns = self.meta["homes"]["SunkenGladesRunaway"]["conns"]
        bash, untagged, tagged = self.conns["Ledge"]["paths"]
        self.assertTrue(enemytags.is_lure(untagged) and enemytags.is_lure(tagged) and not enemytags.is_lure(bash))
        self.assertEqual(self.paths(self.logic(), "Ledge"), [bash, tagged])
        self.assertIsNone(self.paths(self.logic(fronkey="mortarWormEnemy"), "Ledge"))
        # a roll older than the tags kept no enemy for a lure path
        old = enemytags.EnemyLogic(vanilla_rolls(), self.meta, None)
        self.assertEqual(self.paths(old, "Ledge"), [bash])
        self.assertIn(("SunkenGladesRunaway", "Ledge"), old.touched())

    def test_the_repair_counts_on_no_untagged_lure_path(self):
        way = "loc: Cell 0 0 EC1 1 Glades\n--@name Fronkey " + VALLEY_FRONKEY + "\nhome: SunkenGladesRunaway\n\tpickup: Cell\n\t\tstandard Lure Bash%s\n"
        standard = enemytags.path_tags(lp.value for lp in presets["Standard"])
        for tag, found in (("", False), (" --@ Fronkey:bash", True)):
            graph = enemytags._graph(parse(way % tag)[0], enemytags._usable(standard, ()))
            self.assertEqual(any(target == "Cell" for target, _ in graph.get("SunkenGladesRunaway", ())), found, tag)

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


def shut_keys(line):
    """The path keys on an //EnemyShut= line, as the client reads them."""
    raw = base64.b64decode(line[len(enemytags.SHUT_PREFIX):], validate=True)
    assert line.startswith(enemytags.SHUT_PREFIX) and len(raw) % 3 == 0, line
    return [int.from_bytes(raw[i:i + 3], "big") for i in range(0, len(raw), 3)]


def game_map(text, keys):
    """{(home, target): its paths' words} as the game's map reads areas.ori under a seed's keys; a free way's are [""]."""
    edges, home, target = {}, None, None
    for raw in text.splitlines():
        words = raw.split("--")[0].split()
        if words[:1] == ["home:"]:
            home = words[1]
        elif words[:1] in (["conn:"], ["pickup:"]):
            target = words[1]
            edges[(home, target)] = []
        elif words and words[0] != "loc:":
            edges[(home, target)].append(" ".join(words))
    return {(h, t): [w for w in words or [""] if enemytags.path_key(h, t, w) not in keys] for (h, t), words in edges.items()}


class ShutLine(unittest.TestCase):
    """The //EnemyShut= line names the paths the game's own logic map leaves out."""

    def line(self, text=TINY, **prefabs):
        rolls = vanilla_rolls()
        for guid, prefab in prefabs.items():
            rolls[slot({"frog": SORROW_FROG, "bird": SORROW_BIRD, "fronkey": VALLEY_FRONKEY}[guid])] = variant(prefab)
        return enemytags.EnemyLogic(rolls, parse(text)[0]).shut_line()

    def key(self, target, words=""):
        return enemytags.path_key("SunkenGladesRunaway", target, words)

    def test_it_names_each_path_the_roll_leaves_unmet(self):
        keys = shut_keys(self.line(fronkey="mortarWormEnemy", frog="mortarWormEnemy"))
        self.assertEqual(keys, sorted([self.key("Cell"), self.key("Ledge", "casual Bash"), self.key("Shelf", "expert Glide")]))

    def test_a_conn_lines_tag_shuts_every_path_under_it(self):
        keys = shut_keys(self.line(frog="mortarWormEnemy", bird="mortarWormEnemy"))
        self.assertEqual(keys, sorted([self.key("Shelf", "casual Climb"), self.key("Shelf", "expert Glide")]))

    def test_a_roll_that_meets_every_tag_names_no_path(self):
        # the game leaves out every lure path when there is no line at all
        self.assertEqual(self.line(), enemytags.SHUT_PREFIX)

    def test_it_names_the_lure_paths_that_do_not_count(self):
        lures = TINY.replace("casual Stomp", "casual Stomp\n\t\tstandard Lure Bash\n\t\texpert Lure Bash --@ Fronkey:bash")
        self.assertEqual(shut_keys(self.line(lures)), [self.key("Ledge", "standard Lure Bash")])
        keys = shut_keys(self.line(lures, fronkey="mortarWormEnemy"))
        self.assertEqual([self.key("Ledge", w) in keys for w in ("standard Lure Bash", "expert Lure Bash")], [True, True])

    def test_a_path_worded_like_one_that_counts_is_not_named(self):
        twice = TINY.replace("\t\tcasual Stomp\n", "\t\tcasual Stomp\n\t\tcasual  Bash --@ Bird:vanilla\n")
        self.assertEqual(shut_keys(self.line(twice, fronkey="mortarWormEnemy")), [self.key("Cell")])
        self.assertIn(self.key("Ledge", "casual Bash"), shut_keys(self.line(twice, fronkey="mortarWormEnemy", bird="mortarWormEnemy")))

    def test_a_paths_key_never_changes(self):
        # released clients work out the same ones from areas.ori
        self.assertEqual(enemytags.path_key("SunkenGladesRunaway", "GladesMain", "casual Bash Health=3"), 0xd8b797)
        self.assertEqual(enemytags.path_key("SpiritTreeRefined", "ChargeFlameAreaStump"), 0xeb48b9)

    def test_the_games_map_keeps_the_paths_the_logic_does_without_arena_kills(self):
        with open(AREAS, encoding="utf-8") as f:
            text = f.read()
        meta = get_areas()
        for seed, preset, floors in (("a", "Casual", True), ("b", "Standard", False), ("c", "Expert", True), ("d", "Master", True)):
            tags = enemytags.path_tags(lp.value for lp in presets[preset])
            logic = enemytags.EnemyLogic(enemytags.roll_world(seed, 1, None, tags, meta=meta, floors=floors), meta, floors)
            for (home, target), kept in game_map(text, shut_keys(logic.shut_line())).items():
                conn = meta["homes"][home]["conns"][target]
                paths = logic.paths(home, target, conn, kills=False)
                words = dict(zip(conn["words"], conn["paths"]))
                self.assertEqual([words[w] for w in kept if w], paths or [], (seed, home, target))
                self.assertEqual(kept == [""], paths == [], (seed, home, target))


class RealTags(unittest.TestCase):
    """Real-file climbs keep their paths under the rolls that can carry them and lose them under the rest."""

    @classmethod
    def setUpClass(cls):
        cls.meta = get_areas()

    def paths(self, home, target, rolls=None, floors=False, **prefabs):
        rolls = list(rolls or vanilla_rolls())
        for name, prefab in prefabs.items():
            rolls[slot(self.meta["enemy"]["names"][name])] = variant(prefab)
        conn = self.meta["homes"][home]["conns"][target]
        return [tuple(p[1:]) for p in enemytags.EnemyLogic(rolls, self.meta, floors).paths(home, target, conn, kills=False) or ()]

    def test_the_bash_climb_to_wilhelms_ledge_needs_three_of_its_birds(self):
        for home in ("ValleyStompless", "ValleyMain"):
            self.assertIn(("Bash",), self.paths(home, "WilhelmLedge", SorrowValleyDBirdA=enemyroll.LASER))
            for bird in ("SorrowValleyDBirdB", "SorrowValleyDBirdC", "SorrowValleyDBirdD"):
                self.assertNotIn(("Bash",), self.paths(home, "WilhelmLedge", **{bird: enemyroll.LASER}), (home, bird))

    def test_one_of_wilhelms_birds_may_shoot_and_the_rest_may_be_fish_on_the_climb_to_his_ledge(self):
        birds = ("SorrowValleyDBirdB", "SorrowValleyDBirdC", "SorrowValleyDBirdD")
        for home in ("ValleyStompless", "ValleyMain"):
            for bird in birds:
                fish = {b: "fishEnemy" for b in birds if b != bird}
                for prefab in ("floatTurretEnemyFire", "floatTurretEnemyWood", "shootingSpiderEnemy", "fishEnemy"):
                    self.assertIn(("Bash",), self.paths(home, "WilhelmLedge", **{bird: prefab}, **fish), (home, bird, prefab))
                self.assertNotIn(("Bash",), self.paths(home, "WilhelmLedge", **{bird: "swarmEnemyLarge"}), (home, bird))
                # one fire elemental carries it whatever stands at the other two
                lasers = {b: enemyroll.LASER for b in fish}
                self.assertIn(("Bash",), self.paths(home, "WilhelmLedge", **{bird: "floatTurretEnemyFire"}, **lasers), (home, bird))
                self.assertNotIn(("Bash",), self.paths(home, "WilhelmLedge", **{bird: "floatTurretEnemyWood"}, **lasers), (home, bird))
            self.assertNotIn(("Bash",), self.paths(home, "WilhelmLedge", SorrowValleyDBirdD="floatTurretEnemyWood",
                                                   SorrowValleyDBirdC="floatTurretEnemyWood"))

    def test_a_turret_elemental_counts_wherever_a_bird_does_by_wilhelms_ledge(self):
        self.assertIn(("Bash",), self.paths("ValleyStompless", "WilhelmLedge", SorrowValleyDBirdD="floatTurretEnemyWood"))
        birds = ("SorrowValleyDBirdA", "SorrowValleyDBirdB", "SorrowValleyDBirdC", "SorrowValleyDBirdD")
        self.assertIn(("Bash",), self.paths("WilhelmLedge", "ValleyStompless", **{b: "floatTurretEnemyWood" for b in birds}))
        self.assertNotIn(("Bash",), self.paths("WilhelmLedge", "ValleyStompless", **{b: enemyroll.LASER for b in birds}))

    def test_the_wilhelm_exp_lure_needs_the_bird_nearest_the_ledge(self):
        lure = ("Bash", "WallJump")
        self.assertIn(lure, self.paths("WilhelmLedge", "WilhelmExp"))
        self.assertIn(lure, self.paths("WilhelmLedge", "WilhelmExp", SorrowValleyDBirdB="floatTurretEnemyFire"))
        self.assertNotIn(lure, self.paths("WilhelmLedge", "WilhelmExp", SorrowValleyDBirdA="floatTurretEnemyFire"))

    def test_a_lured_bird_chases_at_least_as_far_as_the_slots_own(self):
        lure, at = ("Bash", "WallJump"), slot(self.meta["enemy"]["names"]["SorrowValleyDBirdA"])
        bird = {v["chase"]: i for i, v in enumerate(enemyroll.table()["variants"]) if v["kind"] == "Birds"}
        for chase in sorted(bird):
            rolls = vanilla_rolls()
            rolls[at] = bird[chase]
            kept = lure in self.paths("WilhelmLedge", "WilhelmExp", rolls)
            self.assertEqual(kept, enemytags.chase(at, bird[chase]) >= enemytags.chase(at, None), chase)

    def test_the_expert_bashes_to_the_wilhelm_exp_need_a_flier_at_the_bird_nearest_the_ledge(self):
        climb, double = ("Bash", "Climb"), ("Bash",)
        for prefab in ("dashOwlEnemy", "floatTurretEnemyWood", "shootingSpiderEnemy"):
            paths = self.paths("WilhelmLedge", "WilhelmExp", SorrowValleyDBirdA=prefab)
            self.assertIn(climb, paths, prefab)
            self.assertIn(double, paths, prefab)
        paths = self.paths("WilhelmLedge", "WilhelmExp", SorrowValleyDBirdA=enemyroll.LASER)
        self.assertNotIn(climb, paths)
        self.assertNotIn(double, paths)
        # swarms don't fly, so none stands in for the bird
        paths = self.paths("WilhelmLedge", "WilhelmExp", SorrowValleyDBirdA="swarmEnemyLarge")
        self.assertNotIn(climb, paths)
        self.assertNotIn(double, paths)

    def test_any_flier_but_a_laser_stands_in_for_a_bird(self):
        self.assertIn(("Bash", "Glide", "ChargeJump", "WallJump"),
                      self.paths("HoruInnerEntrance", "HoruMapLedge", HoruHubMidElementalE="floatTurretEnemyWood"))
        for prefab in ("floatTurretEnemyFire", "floatTurretEnemyWood", "shootingSpiderEnemy", "spreadshotSpiderEnemy", "fishEnemy", enemyroll.LASER):
            self.assertEqual(("Bash",) in self.paths("SorrowMapstoneArea", "SorrowMapstone", SorrowMapBird=prefab, SorrowMapFrog="acidSlugEnemy"),
                             prefab != enemyroll.LASER, prefab)

    def test_a_fish_carries_a_climb_wherever_any_bird_does_and_gets_to_ori(self):
        t = enemyroll.table()
        birds, fish = ({i for i, v in enumerate(t["variants"]) if v["kind"] == k} for k in ("Birds", "Fish"))
        edges, _ = enemytags.compiled(self.meta)
        # where the bird is too far off for a fish to notice Ori from
        far = {("SpiderWaterArea", target, "GroveSpiderIntroductionSpiderB") for target in ("GroveAboveSpiderWaterExp", "GroveAboveSpiderWaterHealthCell", "HollowGrove")} | {
            ("SpiderWaterArea", "SpiderSacArea", "GroveSpiderCavernPuzzleSpiderA"), ("HoruFieldsPushBlock", "HoruFieldsEnergyCell", "GroveBElementalC"),
            ("HorufieldsHoruDoor", "HoruFieldsPushBlock", "GroveBElementalB"),
            ("WilhelmLedge", "SorrowBashLedge", "SorrowValleyDBirdA"), ("WilhelmLedge", "SorrowBashLedge", "SorrowValleyDBirdB"),
            ("ValleyStompless", "KuroPerchExp", "SorrowValleyDBirdC"), ("ValleyMain", "KuroPerchExp", "SorrowValleyDBirdC")}
        names, left = {slot(guid): name for name, guid in self.meta["enemy"]["names"].items()}, set()
        for edge, (tags, free) in edges.items():
            for path, tag in zip(self.meta["homes"][edge[0]]["conns"][edge[1]]["paths"], tags or ()):
                doubles = any("DoubleBash" in x for x in path[0]) or (any(x.startswith("master") for x in path[0]) and "Bash" in path)
                # a lured bird is the placed one or a farther chaser, which no fish is
                if tag and not doubles and not any(x.endswith("Lure") for x in path[0]):
                    for at, rolls in (atom for branch in tag for atom in branch):
                        if t["placements"][at]["spot"] == "air" and birds <= rolls and not fish <= rolls:
                            left.add((*edge, names[at]))
        self.assertEqual(left, far)

    def test_a_laser_carries_a_bash_only_where_ori_starts_on_the_ground_and_can_hide_from_it(self):
        # no worm carries any of these, so the laser is alone
        worms = [variant("mortarWormEnemy")] * len(vanilla_rolls())
        for name, kept, edges in (
                ("GinsoWoodElemental", True, (
                    ("UpperGinsoDoorOpened", "GinsoTeleporter", ("Bash", "DoubleJump"), ("Bash", "Glide"), ("Bash",)),
                    ("GinsoTeleporter", "TopGinsoTree", ("GinsoKey", "Bash", "DoubleJump", "WallJump"), ("GinsoKey", "Bash", "DoubleJump", "Climb")),
                    ("TopGinsoTree", "GinsoEscape", ("Bash", "ChargeJump"), ("Bash", "DoubleJump"), ("Bash", "Glide", "WallJump"),
                     ("Bash", "Glide", "Climb"), ("Bash",)))),
                ("GroveBElementalA", True, (
                    ("HoruFieldsPushBlock", "HoruFieldsPlant", ("Bash", "ChargeFlame")),
                    ("HoruFieldsPushBlock", "HoruFieldsEnergyCell", ("Bash", "DoubleJump"), ("Bash", "Glide"), ("Bash",)))),
                ("HoruHubMidElementalF", True, (("R4OuterEntrance", "HoruLavaDrainedRightExp", ("Bash",)),)),
                ("GroveBElementalA", False, (("HoruFields", "HoruFieldsPushBlock", ("Bash",)),)),
                ("GroveBElementalB", False, (("HoruFields", "HoruFieldsPushBlock", ("Bash",)),)),
                ("GroveBElementalC", False, (("HoruFields", "HoruFieldsPushBlock", ("Bash",)),
                                             ("HoruFields", "HorufieldsHoruDoor", ("Bash", "Glide", "WallJump")))),
                ("HoruHubMidElementalF", False, (("HoruInnerEntrance", "HoruLavaDrainedRightExp", ("Open", "Glide", "Bash"), ("Open", "Bash")),)),
                ("HoruHubMidElementalE", False, (("HoruInnerEntrance", "R3OuterEntrance", ("Open", "Bash")),))):
            for home, target, *climbs in edges:
                fire, laser = (self.paths(home, target, worms, **{name: e}) for e in ("floatTurretEnemyFire", enemyroll.LASER))
                for path in climbs:
                    self.assertIn(path, fire, (name, home, target))
                    self.assertEqual(path in laser, kept, (name, home, target, path))

    def test_r2s_corridor_takes_a_flier_at_each_of_its_eight_spots_and_no_laser(self):
        kits = [("Stomp", "Bash", "Glide") + kit + (way,) for kit in ((), ("DoubleJump",)) for way in ("WallJump", "Climb", "ChargeJump")]
        self.assertLessEqual(set(kits), set(self.paths("R2", "HoruR2")))
        for x in "ABCDEFGH":
            for prefab, kept in (("dashOwlEnemy", True), ("shootingSpiderEnemy", True), (enemyroll.LASER, False)):
                got = set(self.paths("R2", "HoruR2", **{"HoruProjectileCorridorElemental" + x: prefab}))
                self.assertEqual(set(kits) & got, set(kits) if kept else set(), (x, prefab))

    def double_bash(self, home, target, path=("Bash",), **rolled):
        """Whether the edge keeps this expert DoubleBash path with these slots rolled to these variants."""
        rolls = vanilla_rolls()
        for name, r in rolled.items():
            rolls[slot(self.meta["enemy"]["names"][name])] = r
        conn = self.meta["homes"][home]["conns"][target]
        return any(p[0] == ["expertDoubleBash"] and tuple(p[1:]) == path
                   for p in enemytags.EnemyLogic(rolls, self.meta).paths(home, target, conn, kills=False) or ())

    def flier(self, kind, name, test):
        """A variant of this kind whose count of double bashes at this named slot passes the test."""
        at = slot(self.meta["enemy"]["names"][name])
        return next(i for i, v in enumerate(enemyroll.table()["variants"])
                    if v["kind"] == kind and test(enemytags.double_bashes(at, i)))

    def test_the_double_bash_up_the_hub_to_r1_takes_shooters_or_low_down_a_flier_and_no_laser(self):
        low, high = ("HoruHubMidElementalE", "HoruHubMidElementalB", "HoruHubMidElementalC"), ("HoruHubMidElementalD", "HoruHubTopElemental", "HoruHubClimbTurret")
        climb = ("HoruInnerEntrance", "R1OuterEntrance")
        for name in low + high:
            for prefab in ("floatTurretEnemyWood", "shootingSpiderEnemy"):
                self.assertTrue(self.double_bash(*climb, **{name: variant(prefab)}), (name, prefab))
            self.assertFalse(self.double_bash(*climb, **{name: variant(enemyroll.LASER)}), name)
            for kind in ("Birds", "Fish"):
                self.assertEqual(self.double_bash(*climb, **{name: self.flier(kind, name, lambda n: n >= 3)}), name in low, (name, kind))

    def test_each_expert_double_bash_up_the_hub_takes_every_flier_on_its_way(self):
        low, mid, high = (("HoruHubMidElementalE", "HoruHubMidElementalB"), ("HoruHubMidElementalC",), ("HoruHubMidElementalD",))
        top = ("HoruHubTopElemental", "HoruHubClimbTurret", "HoruHubLavaElemental")
        drained = ("Open", "Bash")
        for target, path, names in (("L3OuterEntrance", drained, low), ("L2OuterEntrance", drained, low + mid), ("R2OuterEntrance", drained, low + mid),
                                    ("HoruMapLedge", ("Bash",), low + mid + high), ("R1OuterEntrance", ("Bash",), low + mid + high + top[:2]),
                                    ("L1OuterEntrance", ("Bash",), low + mid + high + top)):
            self.assertTrue(self.double_bash("HoruInnerEntrance", target, path), target)
            for name in low + mid + high + top:
                self.assertEqual(self.double_bash("HoruInnerEntrance", target, path, **{name: variant(enemyroll.LASER)}), name not in names, (target, name))

    def test_a_stand_in_on_a_double_bash_line_takes_as_many_double_bashes_as_a_bird(self):
        birds = ("ThreeBirdCellBirdA", "ThreeBirdCellBirdB", "ThreeBirdCellBirdC")
        for edge in (("LowerValley", "ValleyThreeBirdLever"), ("ValleyThreeBirdLever", "ValleyMainFACS"),
                     ("ValleyThreeBirdLever", "LowerValley")):
            self.assertTrue(self.double_bash(*edge), edge)
            for n, kept in ((2, False), (3, True)):
                fish = {b: self.flier("Fish", b, lambda m: m == n if n == 2 else m >= n) for b in birds}
                self.assertEqual(self.double_bash(*edge, **fish), kept, (edge, n))

    def test_a_fish_standing_in_on_a_double_bash_line_with_no_wall_takes_three(self):
        # the last counts the heuristic's own fish, not a stand-in's
        for name, edge, others in (("HoruHubMidElementalC", ("HoruInnerEntrance", "R1OuterEntrance"), {}),
                                   ("HoruHubMidElementalC", ("HoruInnerEntrance", "L1OuterEntrance"), {})):
            two, three = self.flier("Fish", name, lambda n: n == 2), self.flier("Fish", name, lambda n: n >= 3)
            self.assertFalse(self.double_bash(*edge, **dict(others, **{name: two})), name)
            self.assertTrue(self.double_bash(*edge, **dict(others, **{name: three})), name)

    def test_double_bashes_off_a_rhino_a_slime_or_a_swarm_top_out_at_one_launch(self):
        swarm = self.flier("Swarms", "HoruHubMidElementalC", lambda n: n >= 3)
        self.assertFalse(self.double_bash("HoruInnerEntrance", "R1OuterEntrance", HoruHubMidElementalC=swarm))
        frog = slot(self.meta["enemy"]["names"]["SorrowGetChargeJumpFrog"])
        healthy = max((i for i, v in enumerate(enemyroll.table()["variants"]) if v["prefab"] == "acidSlugEnemy"),
                      key=lambda i: enemytags.health(frog, i))
        for prefab in ("armouredRammingEnemy", "acidSlugEnemy"):
            rolls = vanilla_rolls()
            rolls[frog] = variant(prefab) if prefab != "acidSlugEnemy" else healthy
            self.assertNotIn(("Bash",), self.paths("AboveChargeJumpArea", "AboveChargeJumpAbilityCell", rolls), prefab)
        paths = self.paths("SwampKeyDoorOpened", "RightSwamp", SwampStompAbilityWorm="armouredRammingEnemy")
        self.assertNotIn(("Water", "Bash"), paths)

    def test_the_climb_from_l1_to_r1_takes_anything_bashable_by_it(self):
        for prefab in ("dropSlugEnemy", "mortarWormEnemy", "jumperEnemy"):
            self.assertIn(("Bash",), self.paths("L1OuterEntrance", "R1OuterEntrance", HoruHubMidSlimeF=prefab,
                                                HoruHubMidElementalD=enemyroll.LASER), prefab)

    def test_a_fish_standing_in_on_a_double_bash_line_takes_three_double_bashes_or_two_by_a_wall(self):
        t = enemyroll.table()
        fish = [i for i, v in enumerate(t["variants"]) if v["prefab"] == "fishEnemy"]
        spots = next(k["spots"] for k in t["kinds"] if k["name"] == "Fish")
        edges, _ = enemytags.compiled(self.meta)
        for (home, target), (tags, _) in edges.items():
            for path, tag in zip(self.meta["homes"][home]["conns"][target]["paths"], tags or ()):
                sets, toks = path[0], path[1:]
                if not tag or not (any("DoubleBash" in s for s in sets) or (any(s.startswith("master") for s in sets) and "Bash" in toks)):
                    continue
                need = 2 if "WallJump" in toks or "Climb" in toks else 3
                for at, rolls in (atom for branch in tag for atom in branch):
                    p = t["placements"][at]
                    # a fish's own spot keeps the fish placed there
                    if p["spot"] in spots and p["kind"] != "Fish":
                        weak = [r for r in fish if r in rolls and enemytags.double_bashes(at, r) < need]
                        self.assertEqual(weak, [], (home, target, path, at))

    def test_no_tag_takes_a_swarm_at_an_air_spot_or_an_elemental_on_the_ground(self):
        t = enemyroll.table()
        swarms, elementals = ({i for i, v in enumerate(t["variants"]) if v["kind"] == k} for k in ("Swarms", "Elementals"))
        edges, _ = enemytags.compiled(self.meta)
        for edge, (tags, free) in edges.items():
            for tag in [x for x in tags or () if x] + ([free] if free else []):
                for s, rolls in (atom for branch in tag for atom in branch):
                    spot = t["placements"][s]["spot"]
                    self.assertFalse(rolls & {"air": swarms, "floor": elementals, "rhino": elementals}.get(spot, set()), (edge, s))

    def test_r4s_swarm_spot_rolls_ground_enemies_and_the_bashable_ones_carry_its_bashes(self):
        t, at = enemyroll.table(), slot(self.meta["enemy"]["names"]["HoruLaserPuzzleSwarm"])
        # only the slot's own scene rolls; the rest copies the blank
        redo = (vanilla_rolls(), {t["placements"][at]["scene"]})
        for opts in (None, enemyopts.PRESETS["Chaos"]):
            rolls = {enemyroll.roll(str(seed), 1, opts, None, redo)[at] for seed in range(40)} - {None}
            self.assertFalse({t["variants"][r]["kind"] for r in rolls} & {"Birds", "Elementals", "Spiders", "Fish"}, opts)
        climbs = (("HoruR4CutsceneTrigger", "HoruR4DrainedExp", ("Bash",)),
                  ("HoruR4CutsceneTrigger", "HoruR4LaserExp", ("Bash",)))
        for home, target, path in climbs:
            for prefab in ("jumperEnemy", "spitterEnemy", "acidSlugEnemy", "kamikazeSootEnemy", "armouredRammingEnemy", "swarmEnemyMedium"):
                self.assertIn(path, self.paths(home, target, HoruLaserPuzzleSwarm=prefab), (home, target, prefab))
            for prefab in ("mortarWormEnemy", "floatTurretEnemyFire"):
                self.assertNotIn(path, self.paths(home, target, HoruLaserPuzzleSwarm=prefab), (home, target, prefab))

    def test_the_bashes_up_to_r4s_ledge_go_off_the_rolling_ball_and_ask_for_no_enemy(self):
        for home, target in (("HoruR4StompHideout", "HoruR4CutsceneTrigger"), ("HoruR4PuzzleEntrance", "HoruR4LaserExp")):
            self.assertTrue(self.double_bash(home, target, HoruLaserPuzzleSwarm=variant(enemyroll.LASER)), (home, target))
        for home, target in (("HoruR4StompHideout", "HoruR4CutsceneTrigger"), ("HoruR4PuzzleEntrance", "HoruR4LaserExp"),
                             ("HoruR4PuzzleEntrance", "HoruR4CutsceneTrigger")):
            self.assertIn(("Bash", "ChargeJump"), self.paths(home, target, HoruLaserPuzzleSwarm=enemyroll.LASER), (home, target))

    def test_the_bash_to_the_outer_swamp_health_cell_takes_what_lifts_ori_three_launches(self):
        at = slot(self.meta["enemy"]["names"]["SwampASwarm"])
        for i, v in enumerate(enemyroll.table()["variants"]):
            rolls = vanilla_rolls()
            rolls[at] = i
            # a dying swarm throws two more up
            kept = v["kind"] in ("Fronkeys", "Swarms", "Frogs", "Banelings", "Worms")
            self.assertEqual(("Bash",) in self.paths("OuterSwampSwarmLedge", "OuterSwampHealthCell", rolls), kept, i)

    def test_an_enemy_out_of_shot_of_a_climb_never_carries_it(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        # both climbs are some hundred units from these two scenes' enemies, farther than any enemy shoots
        far = ("sorrowPassForestB", "mistyWoodsProjectileBashing")
        for home, target, path, near in (("LowerValley", "MistyEntrance", ("Bash", "WallJump"), "sorrowPassEntranceA"),
                                         ("MistyEntrance", "MistyEntranceTreeExp", ("Bash",), "mistyWoodsJumpProjectile")):
            carried = set()
            for at, p in enumerate(enemyroll.table()["placements"]):
                if p["scene"] in far + (near,):
                    rolls = list(lasers)
                    rolls[at] = variant("mortarWormEnemy")
                    if path in self.paths(home, target, rolls):
                        carried.add(p["scene"])
            self.assertEqual(carried, {near}, (home, target))

    def test_the_bashes_by_the_three_bird_cell_need_its_three_birds_or_fish_and_let_one_of_them_shoot(self):
        birds = ("ThreeBirdCellBirdA", "ThreeBirdCellBirdB", "ThreeBirdCellBirdC")
        for home, target, path in (("ValleyEntry", "ValleyThreeBirdAbilityCell", ("Bash", "OpenWorld")), ("ValleyThreeBirdLever", "ValleyThreeBirdAbilityCell", ("Bash",)),
                                   ("ValleyEntry", "ValleyThreeBirdLever", ("Bash", "OpenWorld")), ("ValleyStompFloor", "ValleyThreeBirdLever", ("Bash",))):
            for bird in birds:
                fish = {b: "fishEnemy" for b in birds if b != bird}
                for prefab in ("floatTurretEnemyFire", "spreadshotSpiderEnemy", "fishEnemy"):
                    self.assertIn(path, self.paths(home, target, **{bird: prefab}, **fish), (home, target, bird, prefab))
                self.assertNotIn(path, self.paths(home, target, **{bird: enemyroll.LASER}), (home, target, bird))
                # two shooters this close kill each other
                self.assertNotIn(path, self.paths(home, target, **{b: "floatTurretEnemyWood" for b in fish}), (home, target, bird))

    def test_the_casual_bashes_out_of_the_valley_entrance_go_off_a_ground_enemy_and_a_flier(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        climbs = (("ValleyEntryTree", ("Bash", "Climb")), ("ValleyPostStompDoor", ("Stomp", "WallJump", "Bash")),
                  ("ValleyPostStompDoor", ("WallJump", "Bash", "OpenWorld")))
        for target, path in climbs:
            for flier in ("ValleyOverworldForestABirdC", "ValleyOverworldForestABirdD"):
                for prefab in ("jumperEnemy", "spitterEnemy", "fastSpitterEnemy", "kamikazeSootEnemy", "mortarWormEnemy"):
                    for bird in ("dashOwlEnemy", "fishEnemy", "floatTurretEnemyFire", "spreadshotSpiderEnemy"):
                        self.assertIn(path, self.paths("ValleyEntry", target, lasers, **{"ValleyEntryFronkey": prefab, flier: bird}), (target, prefab, bird))
                for prefab in ("swarmEnemyLarge", "armouredRammingEnemy", "acidSlugEnemy"):
                    self.assertNotIn(path, self.paths("ValleyEntry", target, lasers, **{"ValleyEntryFronkey": prefab, flier: "dashOwlEnemy"}), (target, prefab))
            self.assertNotIn(path, self.paths("ValleyEntry", target, lasers, ValleyEntryFronkey="jumperEnemy"), target)

    def test_the_double_bash_up_the_cliff_to_misty_goes_off_a_baneling_or_in_the_open_a_worm_or_a_healthy_fronkey_or_spitter(self):
        lasers, t = [variant(enemyroll.LASER)] * len(vanilla_rolls()), enemyroll.table()
        for x in "ABCD":
            name = "ValleyEntranceAFrog" + x
            at = slot(self.meta["enemy"]["names"][name])
            for i, v in enumerate(t["variants"]):
                rolls = list(lasers)
                rolls[at] = i
                kept = v["kind"] == "Banelings" or x != "A" and (
                    v["kind"] == "Worms" or v["kind"] in ("Fronkeys", "Frogs") and enemytags.double_bashes(at, i) >= 14)
                for wall in ("WallJump", "Climb"):
                    self.assertEqual(("Bash", wall) in self.paths("LowerValley", "MistyEntrance", rolls), kept, (name, i, wall))

    def test_a_climb_takes_any_roll_enough_for_it(self):
        self.assertIn(("Bash",), self.paths("L1OuterEntrance", "R1OuterEntrance",
                                            HoruHubMidSlimeF="mortarWormEnemy", HoruHubMidElementalD="dashOwlEnemy"))
        self.assertIn(("Glide", "Bash"), self.paths("DeathGauntletDoorOpened", "DeathGauntlet", GroveShortcutASlime="mortarWormFireEnemy"))

    def test_a_swarm_on_the_floor_carries_a_climb_one_launch_clears(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for home, target, path, name in (("OuterSwampLowerArea", "OuterSwampSwarmLedge", ("Bash",), "SwampFloorWormB"),
                                         ("LowerSorrow", "SorrowMainShaftKeystoneArea", ("Bash", "WallJump"), "SorrowHubRFrogC")):
            self.assertIn(path, self.paths(home, target, lasers, **{name: "swarmEnemyLarge"}), (home, target))

    def test_a_climb_with_a_second_stretch_takes_no_enemy_a_bash_leaves_below_it(self):
        for home, target, path, name in (("GladesMain", "GladesMainAttic", ("expertCore", "Bash"), "GladesWaterholeFronkeyB"),
                                         ("GladesMain", "GladesMainAttic", ("expertDoubleBash", "Bash"), "GladesWaterholeFronkeyB"),
                                         ("GrenadeArea", "GrenadeAreaExp", ("expertDoubleBash", "Bash", "DoubleJump"),
                                          "BlackrootChargeDashIntroRBaneling")):
            conn = self.meta["homes"][home]["conns"][target]
            # double bashes off a baneling have no end, one bash leaves it below
            for prefab, kept in (("jumperEnemy", True), ("spitterEnemy", True), ("mortarWormEnemy", True),
                                 ("kamikazeSootEnemy", path[0] == "expertDoubleBash"), ("swarmEnemyLarge", False),
                                 ("starSlugEnemy", False), ("armouredRammingEnemy", False)):
                rolls = vanilla_rolls()
                rolls[slot(self.meta["enemy"]["names"][name])] = variant(prefab)
                paths = enemytags.EnemyLogic(rolls, self.meta).paths(home, target, conn, kills=False)
                self.assertEqual(path in [tuple(p[0]) + tuple(p[1:]) for p in paths], kept, (target, path, prefab))

    def test_a_tag_takes_swarms_on_the_floor_where_it_takes_rhinos(self):
        t = enemyroll.table()
        swarms, rhinos = ({i for i, v in enumerate(t["variants"]) if v["kind"] == k} for k in ("Swarms", "Rhinos"))
        edges, _ = enemytags.compiled(self.meta)
        for edge, (tags, free) in edges.items():
            # a swarm stands there in vanilla (one is a lure's), or the climb starts at a drop, which a rhino keeps 5 from
            if edge in (("OuterSwampSwarmLedge", "OuterSwampHealthCell"), ("SpiderWaterArea", "DeathGauntletRoof"), ("LowerSorrow", "SorrowSpikeKeystone"), ("L2", "HoruL2")):
                continue
            for tag in [x for x in tags or () if x] + ([free] if free else []):
                for s, rolls in (atom for branch in tag for atom in branch):
                    if t["placements"][s]["spot"] in ("floor", "rhino"):
                        self.assertEqual(swarms & rolls, swarms if rhinos <= rolls else set(), (edge, s))

    def carried_alone(self, home, target, path, prefab):
        """name -> whether this prefab at that slot of the path's tag alone keeps the path; air spots left out."""
        conn, names, t = self.meta["homes"][home]["conns"][target], self.meta["enemy"]["names"], enemyroll.table()
        tag = next(tag for p, tag in zip(conn["paths"], conn["enemy"]) if tuple(p[1:]) == path)
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        return {name: path in self.paths(home, target, lasers, **{name: prefab}) for branch in tag for name, _ in branch
                if t["placements"][slot(names[name])]["spot"] != "air"}

    def test_a_double_bash_climb_past_one_launch_takes_no_swarm_slime_or_rhino(self):
        for home, target, path in (("HoruTeleporter", "HoruInnerEntrance", ("Open", "Bash")),
                                   ("HoruFields", "HoruFieldsPushBlock", ("Bash",)),
                                   ("LowerSorrow", "SorrowSpikeKeystone", ("Bash",)),
                                   ("LowerSorrow", "SorrowMainShaftKeystoneArea", ("Bash",)),
                                   ("LeftSorrow", "LeftSorrowKeystones", ("Bash",)),
                                   ("LeftSorrowKeystones", "LeftSorrowKeystone2", ("Bash",)),
                                   ("LeftSorrowKeystones", "LeftSorrowKeystone3", ("Bash",)),
                                   ("LeftSorrowKeystones", "LeftSorrowKeystone4", ("Bash",)),
                                   ("LeftSorrowKeystones", "LeftSorrowEnergyCell", ("Bash",)),
                                   ("ValleyPostStompDoor", "ValleyRight", ("Bash",)),
                                   ("MistyBeforeDocks", "MistyAbove200xp", ("Bash",))):
            for prefab, kept in (("jumperEnemy", True), ("fastSpitterEnemy", True), ("swarmEnemyLarge", False),
                                 ("acidSlugEnemy", False), ("starSlugEnemy", False), ("armouredRammingEnemy", False)):
                self.assertEqual(set(self.carried_alone(home, target, path, prefab).values()), {kept}, (home, target, prefab))

    def test_a_double_bash_climb_past_one_launch_keeps_the_slimes_where_slimes_are_all_that_stand_there(self):
        for prefab, kept in (("jumperEnemy", True), ("starSlugEnemy", True), ("swarmEnemyLarge", False), ("armouredRammingEnemy", False)):
            self.assertEqual(set(self.carried_alone("HollowGrove", "HollowGroveTreeAbilityCell", ("Bash",), prefab).values()), {kept}, prefab)

    def test_a_worm_by_a_double_bash_climb_past_one_launch_carries_it(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for home, target, name, other in (("LowerSorrow", "SorrowSpikeKeystone", "SorrowHubRSlimeA", "SorrowHubRFrogB"),
                                          ("MistyBeforeDocks", "MistyAbove200xp", "MistyDocksFrog", None)):
            self.assertIn(("Bash",), self.paths(home, target, lasers, **{name: "mortarWormEnemy"}), (home, target))
            if other:
                self.assertNotIn(("Bash",), self.paths(home, target, lasers, **{other: "mortarWormEnemy"}), (home, target))

    def test_a_double_bash_climb_takes_a_body_with_the_health_for_two_double_bashes(self):
        self.assertIn(("Bash",), self.paths("AboveChargeJumpArea", "AboveChargeJumpAbilityCell", SorrowGetChargeJumpFrog="jumperEnemy"))

    def test_double_bashes_off_a_worms_shot_or_a_baneling_have_no_end(self):
        for prefab in ("mortarWormFireEnemy", "kamikazeSootEnemy"):
            paths = self.paths("SwampKeyDoorOpened", "RightSwamp", SwampStompAbilityWorm=prefab)
            self.assertIn(("Water", "Bash"), paths, prefab)
            self.assertIn(("Bash", "Health=5"), paths, prefab)
            self.assertIn(("Bash",), self.paths("AboveChargeJumpArea", "AboveChargeJumpAbilityCell", SorrowGetChargeJumpFrog=prefab))
        self.assertIn(("Bash", "ChargeJump"), self.paths("GrenadeArea", "GrenadeAreaExp", BlackrootChargeDashIntroRBaneling="mortarWormEnemy"))
        self.assertNotIn(("Bash", "ChargeJump"), self.paths("GrenadeArea", "GrenadeAreaExp", BlackrootChargeDashIntroRBaneling="dashOwlEnemy"))

    def test_only_a_healthy_fronkey_or_fast_spitter_carries_the_double_bashes_to_right_swamp(self):
        double_bashes = {("Water", "Bash"), ("Bash", "Health=5")}
        at = slot(self.meta["enemy"]["names"]["SwampStompAbilityWorm"])
        for floors in (False, True):
            self.assertLessEqual(double_bashes, set(self.paths("SwampKeyDoorOpened", "RightSwamp", floors=floors,
                                                               SwampStompAbilityWorm="mortarWormEnemy")))
            for i, v in enumerate(enemyroll.table()["variants"]):
                need = {"jumperEnemy": 6, "fastSpitterEnemy": 8, "spitterEnemy": 99}.get(v["prefab"])
                if need:
                    rolls = vanilla_rolls()
                    rolls[at] = i
                    carried = double_bashes & set(self.paths("SwampKeyDoorOpened", "RightSwamp", rolls, floors))
                    self.assertEqual(carried, double_bashes if enemytags.double_bashes(at, i) >= need else set(), (i, floors))

    def test_the_ginso_escape_double_bashes_need_their_chain(self):
        for exp in ("GinsoEscapeProjectileExp", "GinsoEscapeHangingExp", "GinsoEscapeComplete"):
            self.assertIn(("Bash",), self.paths("GinsoEscape", exp), exp)
            self.assertIn(("Bash",), self.paths("GinsoEscape", exp, GinsoWaterRisingBtmFronkeyB="kamikazeSootEnemy"), exp)
            self.assertNotIn(("Bash",), self.paths("GinsoEscape", exp, GinsoWaterRisingBtmFronkeyB="armouredRammingEnemy"), exp)

    def test_a_climb_its_lanterns_carry_needs_no_enemy(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for home, target, path in (("OutsideForlorn", "OutsideForlornCliff", ("Bash", "Glide")),
                                   ("OutsideForlorn", "OutsideForlornCliff", ("Bash", "DoubleJump")),
                                   ("ValleyTeleporter", "ValleyPostStompDoor", ("Bash", "Water")),
                                   ("ValleyRight", "ValleyTeleporter", ("Bash", "Glide")),
                                   ("ValleyRight", "ValleyTeleporter", ("Bash",)),
                                   ("ValleyStompless", "MistyEntrance", ("Bash", "OpenWorld")),
                                   ("ValleyMain", "MistyEntrance", ("Bash",)),
                                   ("HoruInnerEntrance", "HoruLavaDrainedLeftExp", ("Open", "Bash"))):
            self.assertIn(path, self.paths(home, target, lasers), (home, target))

    def test_a_climb_takes_only_the_enemies_that_carry_it(self):
        laser, l3 = enemyroll.LASER, ("L3", "HoruL3", ("Bash", "Glide", "WallJump", "Stomp"))
        for (home, target, path), others, name, takes, leaves in (
                (("MistyBeforeDocks", "MistyAbove200xp", ("Bash", "Glide", "Climb", "DoubleJump")), {}, "MistyDocksFrog",
                 ("spitterEnemy", "mortarWormEnemy"), ("jumperEnemy", "acidSlugEnemy")),
                (("LowerValley", "LowerValleyPlantApproach", ("Bash", "DoubleJump")), {"ValleyEntranceAFrogD": "mortarWormEnemy"}, "ValleyEntranceAFrogC",
                 ("fastSpitterEnemy", "mortarWormEnemy"), ("spitterEnemy", "jumperEnemy")),
                (("LowerValley", "LowerValleyPlantApproach", ("Bash", "Glide")), {"ValleyEntranceAFrogD": "mortarWormEnemy"}, "ValleyEntranceAFrogC",
                 ("spitterEnemy", "mortarWormEnemy"), ("jumperEnemy",)),
                (("MistyPostFeatherTutorial", "MistyFrogNookExp", ("Bash",)), {"MistyIntroSlime": "jumperEnemy"}, "MistyIntroFrogB",
                 ("spitterEnemy",), ("jumperEnemy", "mortarWormEnemy")),
                (("LeftSorrow", "LeftSorrowAbilityCell", ("Bash", "Glide")), {}, "SorrowLeverSpider", ("dashOwlEnemy", "floatTurretEnemyWood"), (laser,)),
                (("MoonGrottoAboveTeleporter", "MoonGrottoSwampAccessArea", ("Bash",)), {}, "GrottoHubSplitBSpider", ("dashOwlEnemy",), (laser,)),
                (("MoonGrottoAboveTeleporter", "MoonGrottoSwampAccessArea", ("Bash",)), {}, "GrottoHubSplitCSpider", ("dashOwlEnemy",), (laser,)),
                (("MoonGrottoSwampAccessArea", "GrottoSwampDrainAccessExp", ("Bash", "DoubleJump", "Glide")), {}, "GrottoHubSplitBSpider",
                 ("dashOwlEnemy", "floatTurretEnemyFire"), (laser,)),
                (("UpperGinsoRedirectArea", "UpperGinsoTree", ("Bash", "WallJump")), {}, "GinsoBashRedirectArtWormB", ("spitterEnemy",), ("jumperEnemy",)),
                (("UpperGinsoEnergyCellWarp", "UpperGinsoTree", ("Bash",)), {}, "GinsoBashRedirectArtWormA", ("mortarWormFireEnemy",), ("fastSpitterEnemy",)),
                (("TopGinsoTree", "TopGinsoLeftLowerExp", ("Bash", "DoubleJump")), {}, "GinsoTurretsSpider", ("dashOwlEnemy",), (laser,)),
                (l3, {"HoruBreakyPathBtmWorm": "jumperEnemy"}, "HoruBreakyPathBtmElementalA", ("shootingSpiderEnemy", "dashOwlEnemy"), (laser,)),
                (l3, {}, "HoruBreakyPathBtmElementalB", ("dashOwlEnemy", "shootingSpiderEnemy"), (laser,)),
                (l3, {"HoruBreakyPathTopWormA": "mortarWormEnemy"}, "HoruBreakyPathTopWormB", ("mortarWormEnemy",), ("fastSpitterEnemy",)),
                (("MistyPreMortarCorridor", "MistyMortarCorridorHiddenExp", ("DoubleJump", "Bash")), {}, "MistyGlideMazeAWormF", ("mortarWormEnemy",), ("jumperEnemy",)),
                (("LowerSorrow", "SorrowHiddenKeystone", ("Bash", "ChargeJump", "DoubleJump", "WallJump")),
                 {"SorrowHubRWorm": "mortarWormEnemy", "SorrowHubRSlimeA": "jumperEnemy"}, "SorrowHubRDropSlime", ("dropSlugEnemy", "mortarWormEnemy"), ("jumperEnemy",)),
                (("AboveChargeJumpArea", "SorrowTeleporter", ("Bash", "WallJump", "DoubleJump", "Glide")), {}, "SorrowGauntletSpider",
                 ("shootingSpiderEnemy", "floatTurretEnemyFire"), ("dashOwlEnemy", "floatTurretEnemyWood")),
                (("WilhelmLedge", "SorrowBashLedge", ("Bash",)), {"SorrowValleyDBirdB": laser, "SorrowValleyDBirdC": laser}, "SorrowValleyDBirdA",
                 ("floatTurretEnemyFire", "shootingSpiderEnemy"), ("dashOwlEnemy",))):
            for prefab in takes + leaves:
                self.assertEqual(path in self.paths(home, target, **{**others, name: prefab}), prefab in takes, (home, target, path, name, prefab))

    def test_a_shot_carried_out_of_its_room_is_a_spiders(self):
        # an elemental's shot goes as its enemy's room does
        for home, target, path, name in (("GumoHideout", "LeftGumoHideout", ("WallJump", "Bash"), "GrottoMovingPlatformVerticalSpider"),
                                         ("GumoHideout", "SideFallCell", ("Bash",), "GrottoMovingPlatformVerticalSpider"),
                                         ("BelowSunstoneArea", "SunstoneArea", ("Bash",), "SorrowGauntletSpider")):
            for prefab in ("shootingSpiderEnemy", "spreadshotSpiderEnemy", "floatTurretEnemyFire", "floatTurretEnemyWood", enemyroll.LASER, "dashOwlEnemy"):
                self.assertEqual(path in self.paths(home, target, **{name: prefab}), "Spider" in prefab, (home, target, prefab))

    def test_the_main_shafts_second_floor_takes_the_spitter_beside_it(self):
        climb = ("LowerSorrow", "SunstoneArea")
        for worm, ledge, kept in (("mortarWormEnemy", "spitterEnemy", True), ("mortarWormEnemy", "fastSpitterEnemy", True),
                                  ("mortarWormEnemy", "jumperEnemy", False), ("jumperEnemy", "fastSpitterEnemy", False)):
            self.assertEqual(("Bash", "Glide") in self.paths(*climb, SorrowHubRWorm=worm, SorrowShaftLedgeFrog=ledge), kept, (worm, ledge))

    def test_a_healthy_fronkey_of_the_glades_is_led_up_the_charge_flame_shaft(self):
        climb, path = ("LowerChargeFlameArea", "ChargeFlameAreaStump"), ("Bash", "Stomp")
        by_the_cell, by_the_pool = (slot(self.meta["enemy"]["names"][name]) for name in ("GladesSpiritCavernLaserFronkey", "GladesWaterholeFronkey"))
        fronkeys = [i for i, v in enumerate(enemyroll.table()["variants"]) if v["kind"] == "Fronkeys"]
        healthy = next(i for i in fronkeys if enemytags.double_bashes(by_the_pool, i) >= 5)
        weak = next(i for i in fronkeys if enemytags.double_bashes(by_the_cell, i) < 5)
        # as placed: the healthy one by the laser cell, fetched off one of the main room's
        rolls = vanilla_rolls()
        self.assertIn(path, self.paths(*climb, rolls))
        rolls[by_the_cell] = weak
        self.assertNotIn(path, self.paths(*climb, rolls))
        rolls[by_the_pool] = healthy
        self.assertIn(path, self.paths(*climb, rolls))

    def test_the_red_frog_opens_the_floor_to_forlorn_once_a_bird_lets_ori_fetch_it(self):
        climb, birds = ("ValleyStompFloor", "ValleyForlornApproach"), ("ThreeBirdCellBirdA", "ThreeBirdCellBirdB", "ThreeBirdCellBirdC")
        self.assertIn(("Bash",), self.paths(*climb))
        self.assertNotIn(("Bash",), self.paths(*climb, **dict.fromkeys(birds, "armouredRammingEnemy")))
        others = dict.fromkeys(("ValleyEntranceAFrogC", "ValleyEntranceAFrogD"), "jumperEnemy")
        self.assertIn(("Bash",), self.paths(*climb, ThreeBirdClimbFrog="fastSpitterEnemy", **others))
        self.assertNotIn(("Bash",), self.paths(*climb, ThreeBirdClimbFrog="jumperEnemy", **others))

    def test_the_bashes_that_bring_an_enemy_along_are_lure_paths_and_name_it(self):
        for home, target, paths, name, brought in (
                ("Swamp", "InnerSwampDrainExp", [("Bash", "Ability=12", "Health=7")], "SwampActTwoStartFish", "fishEnemy"),
                ("InnerSwampDrainBroken", "Swamp", [("Bash",)], "SwampActTwoStartFish", "fishEnemy"),
                ("ChargeJumpArea", "AboveChargeJumpArea", [("Bash", "Climb"), ("Bash", "WallJump")], "ChargeJumpTreeFrog", "fastSpitterEnemy")):
            conn = self.meta["homes"][home]["conns"][target]
            for path in paths:
                self.assertEqual(["masterLure" in p[0] for p in conn["paths"] if tuple(p[1:]) == path], [True], (home, target, path))
                for prefab in ("fishEnemy", "fastSpitterEnemy", "dashOwlEnemy", "acidSlugEnemy"):
                    self.assertEqual(path in self.paths(home, target, **{name: prefab}), prefab == brought, (home, target, path, prefab))

    def test_the_ways_up_from_the_pit_to_the_forlorn_tree_exp_ask_for_no_enemy(self):
        paths = self.paths("OutsideForlorn", "OutsideForlornTreeExp", [variant(enemyroll.LASER)] * len(vanilla_rolls()))
        self.assertEqual(set(paths), {("WallJump",), ("Climb",), ("ChargeJump",), ("Bash", "Grenade")})

    def test_the_bash_swims_of_glades_and_grove_go_off_the_enemy_in_the_water(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for home, target, path, name in (
                ("SunkenGladesRunaway", "GladesMainPool", ("Bash", "Health=3"), "GladesIntroSplitAFish"),
                ("SpiderWaterArea", "GroveSpiderWaterSwim", ("Bash", "Health=5"), "GroveSpiderIntroductionFishA"),
                ("SpiderWaterArea", "GroveSpiderWaterSwim", ("Bash", "Ability=12", "Health=3"), "GroveSpiderIntroductionFishA")):
            self.assertNotIn(path, self.paths(home, target, lasers), (home, path))
            for prefab in ("fishEnemy", "dashOwlEnemy", "acidSlugEnemy", "spitterEnemy"):
                self.assertIn(path, self.paths(home, target, lasers, **{name: prefab}), (home, path, prefab))

    def test_a_floor_on_the_way_opens_to_the_enemies_that_break_it(self):
        breakers = {"jumperEnemy", "spitterEnemy", "fastSpitterEnemy", "mortarWormEnemy", "mortarWormFireEnemy", "kamikazeSootEnemy"}
        fast, worms, slime = {"fastSpitterEnemy"}, {"mortarWormEnemy", "mortarWormFireEnemy"}, {"dropSlugEnemy"}
        # every other enemy stays the placed one, so a second slot that opened the floor would show
        for home, target, paths, name, opens in (
                ("OuterSwampSwarmLedge", "OuterSwampStompExp", [("Water",), ("Free",)], "SwampFloorWormA", breakers),
                ("SorrowMapstoneArea", "LowerSorrow", [("Bash",)], "SorrowMapFrog", breakers),
                ("DeathGauntlet", "DeathGauntletStompSwim", [("Health=3",)], "DeathGauntletFronkey",
                 {"jumperEnemy", "fastSpitterEnemy", "kamikazeSootEnemy"}),
                ("RightSwamp", "StompAreaExp", [("Bash",), ("ChargeFlame",), ("Dash", "Energy=1", "Ability=6"), ("Grenade",)],
                 "StompTreeWorm", worms),
                ("RightSwamp", "StompAreaRoofExp", [("Bash",)], "StompTreeWorm", worms),
                ("LowerSorrow", "SorrowMapstoneArea", [("Bash", "WallJump"), ("Bash", "Climb"), ("Bash",)], "SorrowShaftFrog",
                 fast | worms | {"kamikazeSootEnemy"}),
                ("LowerSorrow", "LeftSorrow", [("Glide", "Bash"), ("Glide", "WallJump"), ("Glide", "Climb"), ("Glide", "DoubleJump"),
                                               ("Dash", "Bash", "Ability=6"), ("Bash",)], "SorrowHubLFrog", fast),
                ("LowerSorrow", "SorrowHealthCell", [("Bash",)], "SorrowDropSlime", slime),
                ("LowerSorrow", "MiddleSorrow", [("Dash", "Ability=6")], "SorrowShaftFrog", fast),
                ("LowerSorrow", "MiddleSorrow", [("Bash", "Glide")], "SorrowShaftFrog", fast | {"spitterEnemy"}),
                ("LowerSorrow", "MiddleSorrow", [("Bash",)], "SorrowHubRWorm", worms),
                ("LowerSorrow", "SunstoneArea", [("Bash", "Glide")], "SorrowHubRWorm", worms),
                ("MiddleSorrow", "SunstoneArea", [("Bash", "Glide")], "SorrowShaftLedgeFrog", fast | {"spitterEnemy"}),
                ("LeftSorrowLowerDoor", "LeftSorrow", [("Glide", "Bash", "Stomp"), ("Bash", "Stomp", "Health=5"), ("Bash", "Grenade", "Stomp"),
                                                       ("Bash", "DoubleJump", "Stomp")], "SorrowDropSlime", slime),
                ("ChargeJumpDoorOpen", "ChargeJumpArea", [("Glide",)], "ChargeJumpTreeFrog", fast)):
            for prefab in sorted(breakers | slime | {"acidSlugEnemy", "armouredRammingEnemy", "swarmEnemyLarge"}):
                kept = self.paths(home, target, **{name: prefab})
                for path in paths:
                    self.assertEqual(path in kept, prefab in opens, (home, target, path, prefab))

    def test_the_double_bash_to_the_sorrow_maps_floor_needs_a_climb_and_an_opener(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for rolled, kept in (({"SorrowShaftFrog": "fastSpitterEnemy"}, False), ({"SorrowHubRFrogC": "jumperEnemy"}, False),
                             ({"SorrowShaftFrog": "fastSpitterEnemy", "SorrowHubRFrogC": "jumperEnemy"}, True)):
            self.assertEqual(("Bash",) in self.paths("LowerSorrow", "SorrowMapstoneArea", lasers, **rolled), kept, rolled)

    def test_the_floor_over_the_glades_laser_needs_an_enemy_that_opens_it_a_stomp_or_a_charge_jump_off_a_wall(self):
        def paths(floor, over):
            return self.paths("GladesLaserArea", "GladesLaser", GladesLaserFloorFronkey=floor, GladesSpiritCavernLaserBird=over)
        for floor, over in (("jumperEnemy", "dashOwlEnemy"), ("spitterEnemy", "dashOwlEnemy"), ("acidSlugEnemy", "shootingSpiderEnemy"), ("acidSlugEnemy", "floatTurretEnemyWood")):
            self.assertIn(("DoubleJump",), paths(floor, over), (floor, over))
        # these open it only off a Bash
        for floor in ("fastSpitterEnemy", "mortarWormEnemy", "kamikazeSootEnemy"):
            self.assertNotIn(("DoubleJump",), paths(floor, "dashOwlEnemy"), floor)
            self.assertIn(("Bash", "Grenade"), paths(floor, "dashOwlEnemy"), floor)
        for over in ("dashOwlEnemy", enemyroll.LASER):
            shut = [p for p in paths("acidSlugEnemy", over) if p != ("Bash",)]
            self.assertTrue(shut)
            self.assertEqual([p for p in shut if "Stomp" not in p and p != ("ChargeJump", "Climb")], [], over)

    def test_the_way_down_past_left_sorrows_lower_door_goes_off_the_ceiling_slime(self):
        way = ("Bash", "ChargeJump", "Stomp", "Climb")
        self.assertIn(way, self.paths("LeftSorrowLowerDoor", "LeftSorrow", SorrowIcePuzzleSlime="starSlugEnemy"))
        self.assertNotIn(way, self.paths("LeftSorrowLowerDoor", "LeftSorrow", SorrowIcePuzzleSlime="mortarWormEnemy"))

    def test_a_fish_stands_in_for_a_bird_only_where_it_gets_to_ori(self):
        def bash(far, near):
            return ("Bash",) in self.paths("SpiderWaterArea", "HollowGrove", GroveSpiderIntroductionSpiderB=far, GroveSpiderIntroductionSpiderA=near)
        self.assertTrue(bash(enemyroll.LASER, "fishEnemy"))
        self.assertTrue(bash("dashOwlEnemy", enemyroll.LASER))
        self.assertFalse(bash("fishEnemy", enemyroll.LASER))

    def test_the_floor_by_the_charge_jump_door_needs_its_fast_spitter_a_stomp_or_a_charge_jump_with_a_dash_or_a_bashed_grenade(self):
        conn = self.meta["homes"]["ChargeJumpDoorOpen"]["conns"]["ChargeJumpArea"]
        # a Charge Jump hurts only what is ahead of Ori, so standing on a floor he has to be turned along it
        opens = [("Glide", "Stomp")] + [tuple(p[1:]) for p in conn["paths"] if "ChargeJump" in p and ("Dash" in p or "Grenade" in p)]
        self.assertEqual(self.paths("ChargeJumpDoorOpen", "ChargeJumpArea", ChargeJumpTreeFrog="acidSlugEnemy"), opens)

    def test_any_enemy_may_stand_by_the_charge_jump_door_in_casual_and_standard(self):
        frog = slot(self.meta["enemy"]["names"]["ChargeJumpTreeFrog"])
        for preset in ("Casual", "Standard"):
            self.assertNotIn(frog, enemytags.uses(self.meta, enemytags.path_tags(lp.value for lp in presets[preset])), preset)

    def test_the_ways_to_the_charge_flame_tree_and_left_sorrows_middle_door_ask_for_no_enemy(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        for home, target, paths in (("ChargeFlameAreaStump", "ChargeFlameSkillTreeChamber", [("WallJump",), ("Climb",), ("ChargeJump",), ("DoubleJump",)]),
                                    ("LeftSorrowKeystones", "LeftSorrowMiddleDoorClosed", [("Free",)]),
                                    ("LeftSorrowTumbleweedDoorWarp", "LeftSorrowMiddleDoorClosed", [("Free",)]),
                                    ("LeftSorrowMiddleDoorClosed", "LeftSorrowMiddleDoorOpen", [("Keystone=4",), ("Keysanity", "MidSorrowKeys")])):
            for path in paths:
                self.assertIn(path, self.paths(home, target, lasers), (home, target))

    def test_the_bashes_down_to_the_charge_jump_tree_cross_the_thorns_off_one_spider_and_open_the_floors_with_the_others_shot(self):
        for path in (("Bash", "WallJump"), ("Bash", "Climb"), ("Bash",)):
            for name, takes in (("ChargeJumpTreeSpiderA", {"shootingSpiderEnemy", "floatTurretEnemyFire"}),
                                ("ChargeJumpTreeSpiderB", {"shootingSpiderEnemy", "floatTurretEnemyFire", "floatTurretEnemyWood"})):
                for prefab in ("shootingSpiderEnemy", "floatTurretEnemyFire", "floatTurretEnemyWood", enemyroll.LASER, "dashOwlEnemy"):
                    self.assertEqual(path in self.paths("AboveChargeJumpArea", "ChargeJumpArea", **{name: prefab}), prefab in takes, (path, name, prefab))

    def test_the_master_bash_up_from_the_forlorn_approach_needs_one_of_two_banelings(self):
        for near, far, kept in (("kamikazeSootEnemy", "starSlugEnemy", True), ("starSlugEnemy", "kamikazeSootEnemy", True),
                                ("starSlugEnemy", "starSlugEnemy", False)):
            paths = self.paths("ValleyForlornApproach", "ValleyStompFloor", ForlornApproachBaneling=near, ValleyMapBaneling=far)
            self.assertEqual(("Bash",) in paths, kept, (near, far))

    def test_a_climb_read_off_the_level_needs_each_enemy_it_goes_off_and_no_other(self):
        lasers = [variant(enemyroll.LASER)] * len(vanilla_rolls())
        shaft, cliffs = tuple("MistyBashUpWorm" + x for x in "ABC"), ("ValleyCliffsCSpiderA", "ValleyCliffsCSpiderB")
        chimney = ("MistyGetClimbFronkey", "MistyGetClimbSlimeB", "MistyGetClimbSlimeC")
        # the hub from the bottom: the doors of L3 and R3, of L2 and R2, the map, and L1's and R1's at the top
        third = ("HoruHubMidElementalE",)
        half = third + ("HoruHubMidElementalB", "HoruHubMidElementalC")
        whole = half + ("HoruHubMidElementalD", "HoruHubTopElemental", "HoruHubClimbTurret")
        glides, jumps = [[kit + (wall,) for kit in kits for wall in ("WallJump", "Climb")] for kits in (
            (("Bash", "DoubleJump", "Glide"), ("Bash", "Glide", "ChargeJump")), (("Bash", "DoubleJump", "ChargeJump"),))]
        walls = (("WallJump",), ("Climb",))
        drained = [("Open", "ChargeJump", "Bash") + kit + wall for kit in ((), ("DoubleJump",), ("Glide",)) for wall in walls]
        drained += [("Open", "Bash", "DoubleJump", "Glide")]
        # the escape, by how far up the exp is
        up = [("Bash", "DoubleJump", "WallJump"), ("Bash", "DoubleJump", "Climb"), ("Bash", "Dash", "Climb", "Ability=3"), ("Bash", "WallJump"),
              ("Bash", "Climb", "Health=3")]
        low = ("GinsoWaterRisingBtmFronkeyA", "GinsoWaterRisingBtmFronkeyB", "GinsoWaterRisingBtmSpider")
        middle = low + ("GinsoWaterRisingMidWormA", "GinsoWaterRisingMidWormB")
        high = middle + ("GinsoWaterRisingEndFronkey",)
        table = enemyroll.table()
        for home, target, paths, names in (
                ("MistyEntrance", "MistyPostFeatherTutorial",
                 [("WallJump", "Bash", "Glide"), ("Bash", "Glide", "Climb"), ("DoubleJump", "Bash", "Glide"), ("Bash", "Glide")], shaft),
                # one shot double bashed is enough, and the left worm's is the one in reach from the foot
                ("MistyEntrance", "MistyPostFeatherTutorial", [("Bash",)], shaft[:1]),
                ("MistyPostKeystone1", "MistyPreMortarCorridor", [("Bash", "Glide"), ("Bash",)], ("MistyNarrowPassageBird",)),
                ("OuterSwampSwarmLedge", "OuterSwampMortarPlantAccess", [("Bash",)], tuple("SwampMortarWorm" + x for x in "ABCDE")),
                ("OuterSwampSwarmLedge", "OuterSwampMortarAbilityCellLedge", [("Bash", "DoubleJump"), ("Bash",)], tuple("SwampMortarWorm" + x for x in "ABCDE")),
                ("MistyPostMortarCorridor", "MistyPrePlantLedge", [("Bash",)], chimney),
                ("MistyMortarSpikeCave", "MistyKeystone4Ledge",
                 [("WallJump", "Bash", "Glide"), ("Climb", "Bash", "Glide"), ("Bash", "Glide", "DoubleJump"), ("Bash", "Glide"), ("Bash", "Dash", "Ability=6"), ("Bash",)],
                 ("MistyMortarBashWormB",)),
                ("HoruFields", "HoruFieldsPushBlock", [("Bash", "DoubleJump"), ("Bash", "Glide")], tuple("GroveBElemental" + x for x in "ABC")),
                ("HoruFields", "HorufieldsHoruDoor", [("Bash", kit) + wall for kit in ("DoubleJump", "Glide") for wall in walls], ("GroveBElementalC",)),
                ("HoruInnerEntrance", "HoruMapLedge", glides + jumps, whole[:5]),
                ("HoruInnerEntrance", "R1OuterEntrance", glides + jumps, whole),
                ("HoruInnerEntrance", "L1OuterEntrance", glides, whole),
                ("HoruInnerEntrance", "L1OuterEntrance", jumps, whole + ("HoruHubLavaElemental",)),
                # the rest is behind lava until the rooms at the top are done
                ("HoruInnerEntrance", "R2OuterEntrance", glides + jumps, whole),
                *(("HoruInnerEntrance", target, [("Stomp",) + path for path in glides + jumps], whole) for target in (
                    "L2OuterEntrance", "L3OuterEntrance", "L4OuterEntrance", "R3OuterEntrance", "R4OuterEntrance", "HoruBasement", "HoruTeleporter")),
                ("HoruInnerEntrance", "L2OuterEntrance", drained, half), ("HoruInnerEntrance", "R2OuterEntrance", drained, half),
                ("HoruInnerEntrance", "L3OuterEntrance", drained, third), ("HoruInnerEntrance", "R3OuterEntrance", drained, third),
                ("L1OuterEntrance", "HoruMapLedge", [("Bash", "Glide")], ("HoruHubLavaElemental",)),
                ("L1OuterEntrance", "L3OuterEntrance", [("Open", "Bash", "Glide")], ("HoruHubLavaElemental",)),
                ("L1OuterEntrance", "HoruInnerEntrance", [("Bash", "Glide")], ("HoruHubLavaElemental",)),
                ("GinsoEscape", "GinsoEscapeSpiderExp", [("Bash", "DoubleJump"), ("Bash",)], low),
                ("GinsoEscape", "GinsoEscapeJumpPadExp", [("Bash", "DoubleJump"), ("Bash",)], middle),
                ("GinsoEscape", "GinsoEscapeProjectileExp", up + [("Bash", "DoubleJump", "ChargeJump"), ("Bash", "ChargeJump")], middle),
                ("GinsoEscape", "GinsoEscapeHangingExp", up + [("Bash", "DoubleJump", "ChargeJump", "Climb")], high),
                ("GinsoEscape", "GinsoEscapeComplete", up + [("Bash", "DoubleJump", "ChargeJump", "Climb"), ("Bash", "ChargeJump", "Climb")],
                 high + ("GinsoWaterRisingEndSpider",)),
                ("ChargeJumpArea", "AboveChargeJumpArea", [("ChargeJump", "Bash", "Climb"), ("ChargeJump", "Bash", "DoubleJump", "WallJump"),
                                                           ("ChargeJump", "Bash", "WallJump", "Health=5")], ("ChargeJumpTreeSpiderA",)),
                ("ValleyStomplessApproach", "ValleyRightExp", [("Bash",)], cliffs[1:]),
                ("ValleyStomplessApproach", "ValleyStompless", [("Bash",)], cliffs),
                ("ValleyStompless", "ValleyStomplessApproach", [("Bash",)], cliffs[1:]),
                ("ForlornGravityRoom", "ForlornHiddenSpiderExp", [("ForlornKey", "Bash")], ("ForlornGetNightberrySpider",)),
                ("ForlornGravityRoom", "ForlornInnerDoor", [("Bash",)], ("ForlornGetNightberrySpider",)),
                ("ForlornOrbPossession", "ForlornHiddenSpiderExp", [("ForlornKey", "Bash")], ("ForlornGetNightberrySpider",)),
                ("ForlornOrbPossession", "ForlornInnerDoor", [("Bash",)], ("ForlornGetNightberrySpider",))):
            placed = {name: table["placements"][slot(self.meta["enemy"]["names"][name])]["prefab"] for name in names}
            for path in paths:
                self.assertIn(path, self.paths(home, target, lasers, **placed), (home, target))
                for name in names:
                    others = {k: v for k, v in placed.items() if k != name}
                    self.assertNotIn(path, self.paths(home, target, lasers, **others), (home, target, name))

    def test_a_climb_that_takes_every_enemy_takes_a_worm_for_a_worm_a_shooter_for_a_spider_and_any_other_that_can_be_bashed(self):
        bodies = {"jumperEnemy", "spitterEnemy", "acidSlugEnemy"}
        worms = {"mortarWormEnemy", "mortarWormFireEnemy"}
        shooters = {"shootingSpiderEnemy", "spreadshotSpiderEnemy", "floatTurretEnemyFire", "floatTurretEnemyWood"}
        for name, takes, others in (("GinsoWaterRisingBtmFronkeyA", bodies, worms), ("GinsoWaterRisingMidWormA", worms, bodies),
                                    ("GinsoWaterRisingBtmSpider", shooters, {"dashOwlEnemy", enemyroll.LASER})):
            for prefab in takes | others:
                self.assertEqual(("Bash", "DoubleJump", "WallJump") in self.paths("GinsoEscape", "GinsoEscapeComplete", **{name: prefab}),
                                 prefab in takes, (name, prefab))

    def test_the_exp_over_mistys_mortar_corridor_goes_off_the_worm_on_its_ceiling(self):
        lasers, edge = [variant(enemyroll.LASER)] * len(vanilla_rolls()), ("MistyPreMortarCorridor", "MistyMortarCorridorUpperExp")
        for path in (("Bash", "Glide"), ("Bash", "Health=4"), ("Bash",)):
            self.assertNotIn(path, self.paths(*edge, lasers), path)
            self.assertIn(path, self.paths(*edge, lasers, MistyGlideMazeAWormB="mortarWormEnemy"), path)

    def test_only_a_path_that_lists_the_sunstone_names_wilhelms_spitter(self):
        wilhelm = slot(enemyroll.WILHELM)
        edges, _ = enemytags.compiled(self.meta)
        for edge, (tags, free) in edges.items():
            for path, tag in [*zip(self.meta["homes"][edge[0]]["conns"][edge[1]]["paths"], tags or ()), ((), free)]:
                if wilhelm in {s for branch in tag or () for s, _ in branch}:
                    self.assertIn("HoruKey", path, edge)

    def test_no_tag_branch_asks_one_slot_for_sets_that_share_nothing(self):
        edges, _ = enemytags.compiled(self.meta)
        for edge, (tags, free) in edges.items():
            for tag in [t for t in tags or () if t] + ([free] if free else []):
                for branch in tag:
                    sets = {}
                    for s, prefabs in branch:
                        sets[s] = sets.get(s, frozenset(prefabs)) & frozenset(prefabs)
                    self.assertTrue(all(sets.values()), edge)

    def test_the_r1_door_needs_the_door_baneling(self):
        conn = self.meta["homes"]["R1OuterEntrance"]["conns"]["R1OuterDoor"]
        door = slot(self.meta["enemy"]["names"]["R1DoorBaneling"])
        rolls = vanilla_rolls()
        self.assertEqual(enemytags.EnemyLogic(rolls, self.meta).paths("R1OuterEntrance", "R1OuterDoor", conn), [])
        rolls[door] = variant("mortarWormEnemy")
        self.assertIsNone(enemytags.EnemyLogic(rolls, self.meta).paths("R1OuterEntrance", "R1OuterDoor", conn))
        tags = enemytags.path_tags(lp.value for lp in presets["Casual"])
        for seed in ("one", "two", "three", "four", "five"):
            rolls = enemytags.roll_world(seed, 1, None, tags, enemytags.off_tokens(()), self.meta)
            self.assertIn(rolls[door], (None,) + tuple(i for i, v in enumerate(enemyroll.table()["variants"])
                                                       if v["prefab"] == "kamikazeSootEnemy"), seed)

    def test_the_hub_climbs_into_r1_dont_need_the_door_baneling(self):
        climb = ("Bash", "DoubleJump", "Glide", "WallJump")
        for home, path in (("HoruInnerEntrance", climb), ("HoruInnerEntrance", ("Bash", "Grenade", "WallJump")),
                           ("HoruInnerEntrance", ("Bash",)), ("L1OuterEntrance", ("Bash",))):
            self.assertIn(path, self.paths(home, "R1OuterEntrance", R1DoorBaneling="mortarWormEnemy"), (home, path))

    def lever(self, *rolled, floors=False):
        """Whether the casual Bash from the Forlorn approach up to the lever stays with these (guid, roll)s."""
        rolls = vanilla_rolls()
        for guid, r in rolled:
            rolls[slot(guid)] = r
        return ("Bash",) in self.paths("ValleyForlornApproach", "OutsideForlornCliff", rolls, floors)

    def test_the_bash_to_the_forlorn_lever_needs_a_fronkey_or_a_bird(self):
        t = enemyroll.table()
        bird = {v["chase"]: i for i, v in enumerate(t["variants"]) if v["kind"] == "Birds"}
        slime, worm = variant("acidSlugEnemy"), variant("mortarWormEnemy")
        fronkeys = [i for i, v in enumerate(t["variants"]) if v["kind"] == "Fronkeys"]
        tree, shaft = FORLORN_TREE_FRONKEY, FORLORN_SHAFT_FRONKEY
        self.assertTrue(self.lever())
        for fronkey in fronkeys[:3]:
            self.assertTrue(self.lever((tree, fronkey), (shaft, slime)), fronkey)
        self.assertTrue(self.lever((tree, slime)))
        self.assertFalse(self.lever((tree, slime), (shaft, slime)))
        # the minimum raises every rolled bird to the chase the lever needs; without it a bird's own chase counts
        for chase in (15, 30, 45, 150):
            self.assertTrue(self.lever((tree, bird[chase]), (shaft, slime), floors=True), chase)
            self.assertTrue(self.lever((tree, slime), (shaft, bird[chase]), floors=True), chase)
            self.assertEqual(self.lever((tree, bird[chase]), (shaft, slime)), chase >= 45, chase)
        self.assertFalse(self.lever((FORLORN_BANELING, worm)))

    def test_only_the_bash_paths_to_the_forlorn_tree_exp_name_the_tree_fronkey(self):
        rolls = vanilla_rolls()
        rolls[slot(FORLORN_TREE_FRONKEY)] = variant("mortarWormEnemy")
        paths = self.paths("OutsideForlorn", "OutsideForlornTreeExp", rolls)
        for path in (("WallJump",), ("Climb",), ("ChargeJump",)):
            self.assertIn(path, paths)

    def test_the_forlorn_cliff_paths_need_the_cliff_baneling_and_the_long_double_bash_the_lower_one_too(self):
        edge = ("OutsideForlornCliff", "ValleyForlornApproach")
        every = self.paths(*edge)
        self.assertEqual(len(every), len(self.meta["homes"][edge[0]]["conns"][edge[1]]["paths"]))
        self.assertEqual(self.paths(*edge, ForlornCliffBaneling="starSlugEnemy"), [])
        self.assertEqual(self.paths(*edge, ValleyMapBaneling="starSlugEnemy"), [p for p in every if p != ("Bash",)])


class Generator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.untagged = os.path.join(tempfile.mkdtemp(prefix="areas_"), "areas.ori")
        with open(cls.untagged, "w", encoding="utf-8", newline="\n") as f:
            f.write(untagged_text())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(os.path.dirname(cls.untagged), ignore_errors=True)

    def altar(self, extra, prefab=None):
        from test.cli_helpers import cli_params
        from test.enemy_rando_test import areas_after_form
        rolls = vanilla_rolls()
        if prefab:
            rolls[slot(SORROW_FROG)] = variant(prefab)
        with mock.patch.object(enemyroll, "roll", return_value=rolls):
            areas = areas_after_form(cli_params(extra))
        conns = [c for c in areas["SorrowMapstoneArea|1"].connections if c.target == "SorrowMap|1"]
        return [sorted(r) for c in conns for r in c.get_requirements()]

    def test_a_met_tag_keeps_the_path_and_an_unmet_one_drops_it(self):
        met = self.altar(["--enemy-rando"], "fastSpitterEnemy")
        unmet = self.altar(["--enemy-rando"], "acidSlugEnemy")
        self.assertTrue(any("Bash|1" in r for r in met), met)
        self.assertFalse(any("Bash|1" in r for r in unmet), unmet)
        self.assertTrue(any("Stomp|1" in r for r in unmet), unmet)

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

    def test_the_free_ways_out_of_a_start_stay_open(self):
        from test.cli_helpers import cli_params
        from test.enemy_rando_test import areas_after_form
        home, free = "SpiritTreeRefined", ("ChargeFlameSkillTreeChamber", "ChargeFlameAreaStump")
        logic, shut = enemytags.EnemyLogic(vanilla_rolls()), 0
        for seed in map(str, range(8)):
            out = {c.target: c.get_requirements() for c in areas_after_form(cli_params(["--enemy-rando", "--start", "Grove"], seed=seed))[home + "|1"].connections}
            for target in free:
                self.assertEqual(out.get(target + "|1"), [[]], (seed, target))
            logic.rolled = enemytags.rolled(enemyroll.roll(seed, 1, None))
            shut += logic.paths(home, free[0], logic.meta["homes"][home]["conns"][free[0]]) is None
        self.assertGreater(shut, 0)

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

    def plando(self, *items, players=1, flags=("Casual", "EnemyRando")):
        """The params of a plando holding these (code, id, owner)s in player 1's world."""
        import google.auth.credentials
        from google.cloud import ndb
        from models import Seed
        from seedbuilder.seedparams import Placement, SeedGenParams, Stuff
        placements = [Placement(location=str(4 * n + 400), zone="Glades", stuff=[Stuff(code=code, id=id, player="1", owner=str(owner))])
                      for n, (code, id, owner) in enumerate(items)]
        with ndb.Client(project="unit-test", credentials=google.auth.credentials.AnonymousCredentials()).context(), \
                mock.patch.object(SeedGenParams, "put", lambda self: None):
            return SeedGenParams.from_plando(Seed(id="uid:En", name="En", players=players, flags=list(flags), placements=placements))

    # all a world may hold but the Ginso and Horu teleporters
    HAND = ([("SK", str(n), 1) for n in (0, 2, 3, 4, 5, 8, 12, 14, 50, 51)] + [("EV", str(n), 1) for n in range(5)]
            + [("TP", zone, 1) for zone in ("Grove", "Swamp", "Grotto", "Valley", "Sorrow", "Forlorn", "Glades", "Blackroot")]
            + [("HC", "1", 1)] * 12 + [("EC", "1", 1)] * 15 + [("AC", "1", 1)] * 33 + [("KS", "1", 1)] * 40 + [("MS", "1", 1)])

    def test_a_plandos_name_roll_counts_only_what_it_places(self):
        meta = get_areas()
        self.assertEqual(self.plando(*self.HAND).unplaced_tokens(1, meta), {"TPGinso", "TPHoru"})
        self.assertEqual(self.plando(*self.HAND, ("MU", "TP/Ginso/RB/6", 1), ("RP", "TP/Horu", 1)).unplaced_tokens(1, meta), frozenset())
        # an item in another world counts for its owner
        two = self.plando(("SK", "0", 2), ("SK", "4", 1), ("MU", "SK/2@2/SK/3", 1), players=2, flags=("Casual", "EnemyRando", "mode=Multiworld"))
        skills = {"Bash", "Stomp", "ChargeFlame", "WallJump"}
        self.assertEqual([skills - two.unplaced_tokens(w, meta) for w in (1, 2)], [{"Stomp", "WallJump"}, {"Bash", "ChargeFlame"}])
        # with no teleporter to the top of Ginso, what stands by the door has to open it
        params, met, free = self.plando(*self.HAND), 0, 0
        edge = lambda rolls: enemytags.EnemyLogic(rolls, meta).met(enemytags.compiled(meta)[0][("UpperGinsoDoorOpened", "GinsoTeleporter")][0][0])
        for name in map(str, range(8)):
            params.seed, params.enemy_rolls = name, None
            met += edge(params.enemy_rolls_for(1))
            free += edge(enemyroll.roll(name, 1, None))
        self.assertEqual(met, 8)
        self.assertLess(free, 8)

    def test_a_plando_game_keeps_the_enemies_of_its_first_download(self):
        for mode, worlds in (("mode=Shared", ["1"]), ("mode=Multiworld", ["1", "2"])):
            params = self.plando(*self.HAND, players=2, flags=("Casual", "EnemyRando", mode))
            self.assertEqual(sorted(params.enemy_rolls), worlds)
            with mock.patch.object(enemytags, "roll_world", return_value=vanilla_rolls()):
                self.assertEqual({w: params.enemy_rolls_for(int(w)) for w in worlds}, params.enemy_rolls)

    def test_a_plando_that_names_no_logic_preset_keeps_casuals_ways_open(self):
        params, meta, free = self.plando(*self.HAND, flags=["EnemyRando"]), get_areas(), 0
        casual = enemytags.path_tags(lp.value for lp in presets["Casual"])
        off = OFF | {"TPGinso", "TPHoru"}
        whole = reach(meta, casual, off=off)
        for name in map(str, range(6)):
            params.seed, params.enemy_rolls = name, None
            self.assertEqual(reach(meta, casual, params.enemy_rolls_for(1), off), whole, name)
            free += reach(meta, casual, enemyroll.roll(name, 1, None), off) == whole
        self.assertLess(free, 6)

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


    def test_a_roll_older_than_the_tags_keeps_every_tagged_path_but_the_lures_and_owes_the_arena_kills(self):
        from archipelago.convert import ap_variations
        from archipelago.yaml_emit import make_config
        from reachable import Map
        meta, t = get_areas(), enemyroll.table()
        rolls = [None if p["arena"] else variant(enemyroll.LASER) for p in t["placements"]]
        rolls[next(i for i, p in enumerate(t["placements"]) if p["scene"] == "ginsoTreePuzzles" and p["arena"])] = variant("floatTurretEnemyFire")
        old, new = enemytags.EnemyLogic(rolls, meta, None), enemytags.EnemyLogic(rolls, meta)
        for home, target in new.edges:
            conn = meta["homes"][home]["conns"][target]
            self.assertEqual(old.paths(home, target, conn, kills=False) or [], [p for p in conn["paths"] if not enemytags.is_lure(p)], (home, target))
        self.assertEqual(old.kills, new.kills)
        self.assertEqual(set(Map.enemy(rolls, floors=None)), set(old.kills) | old.lures)
        config = lambda floors: make_config({}, [], {}, ["casual-core"], variations=ap_variations([Variation.ENEMY_RANDO]),
                                            enemy_rolls=rolls, enemy_floors=floors)
        self.assertNotIn("graph_overrides", config(None))
        self.assertIn("graph_overrides", config(False))
        self.assertEqual(config(None)["arena_killers"], config(False)["arena_killers"])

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

    def test_a_plando_game_that_stored_no_roll_walks_without_one(self):
        self.assertEqual(self.walked(False, None, plando=True, key="enemy_rolls"), [None, None])

    def test_a_generated_seed_from_before_the_tags_walks_without_reading_them(self):
        self.assertEqual(self.walked(False, {"1": vanilla_rolls(), "2": vanilla_rolls()}), [None, None])


if __name__ == "__main__":
    unittest.main()
