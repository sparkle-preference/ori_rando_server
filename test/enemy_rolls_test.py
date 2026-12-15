"""Enemy rando, the server's roll: one variant per placement; pins and roles hold only what no tag can."""
import unittest
from collections import Counter
from unittest import mock

from enums import Variation
from seedbuilder import enemyroll
from seedbuilder.enemyopts import PRESETS
from test.cli_helpers import cli_lines

SWAMP_WORM = "179076552 1311765353 1965435571 -714190241"       # thornfeltSwampB mortar puzzle
BLACKROOT_FROG = "-1085265029 1116939093 62547864 -69710347"     # mangroveFallsGrenadeEscalation inner frog
BLACKROOT_FROG_OUTER = "-1263862459 1297709053 -1731791942 -813992965"
SWAMP_WORMS = (SWAMP_WORM, "1547142916 1242070578 1076469665 -960929759", "-1331566967 1296073427 -1792331335 -68741971",
               "-249436854 1198587105 -576919144 -1477845717", "489288517 1339388509 -2027390305 -1769390776")
ESCAPE_WORM = "-381890202 1294165566 475947455 -1598362597"     # forlornRuinsWindShaftMockupB: the escape's wall
# the Grotto miniboss shark and the rhino before Sein
PINNED = ("932369445 1242227292 -268430943 -774273299", "-143743541 1074805019 2060500608 -640946092")
STOMP_RHINO = "-223003111 1319359586 1741405839 -20331210"  # thornfeltSwampStompAbility
R1_DOOR_BANELING = "-1908002903 1237663352 -1974845260 1530979237"  # mountHoruHubTop
HORU_L2_SWARM = "-341316188 1075694208 -858880871 -508970103"  # mountHoruBigPushBlock, by the log over the lava
GINSO_SPIDER = "-1263549180 1170154257 -1067946366 -187927078"  # ginsoTreeTurrets top-left
GINSO_WORM = "-1125269552 1188639931 305142159 -383820321"      # the miniboss worm: a kill arena, free to roll
FLIERS = ("Birds", "Elementals", "Spiders", "Fish")


def rolled(seed="test", world=1, opts=None):
    t = enemyroll.table()
    rolls = enemyroll.roll(seed, world, opts)
    index = {p["guid"]: i for i, p in enumerate(t["placements"])}
    return t, rolls, lambda guid: None if rolls[index[guid]] is None else t["variants"][rolls[index[guid]]]


def swarm_spot_kinds(opts, seeds):
    """{placement index: the kinds that stood there} over these seeds, for each spot that held a swarm."""
    t = enemyroll.table()
    spots = {i: p["scene"] for i, p in enumerate(t["placements"]) if p["kind"] == "Swarms"}
    # only the swarms' own scenes roll; the rest copies the blank
    redo = ([None] * len(t["placements"]), set(spots.values()))
    rolls = [enemyroll.roll(str(seed), 1, opts, None, redo) for seed in range(seeds)]
    return {i: {"Swarms" if r[i] is None else t["variants"][r[i]]["kind"] for r in rolls} for i in spots}


def parse_meta(line):
    """The rolls on one of our //EnemyRolls= lines, else None."""
    if not line.lower().startswith(enemyroll.META_PREFIX.lower()):
        return None
    version, _, body = line[len(enemyroll.META_PREFIX):].strip().partition(":")
    if version != enemyroll.table()["version"]:
        return None
    rolls = [None if r == "" else int(r) for r in body.split(",")]
    return rolls if len(rolls) == len(enemyroll.table()["placements"]) else None


class TheRoll(unittest.TestCase):
    def test_one_entry_per_placement_and_the_same_every_time(self):
        t, a, _ = rolled()
        self.assertEqual(len(a), len(t["placements"]))
        self.assertEqual(a, enemyroll.roll("test", 1, None))
        self.assertNotEqual(a, enemyroll.roll("test", 2, None))
        self.assertNotEqual(a, enemyroll.roll("other", 1, None))

    def test_puzzle_pins_hold(self):
        for opts in (None, PRESETS["Chaos"]):
            _, _, at = rolled(opts=opts)
            self.assertTrue(at(SWAMP_WORM)["prefab"].startswith("mortarWorm"), opts)
            self.assertEqual(at(BLACKROOT_FROG)["prefab"], "spitterEnemy", opts)

    def test_a_kept_shooter_stays_in_its_family_and_never_becomes_a_laser(self):
        t = enemyroll.table()
        spider = next(p for p in t["placements"] if p["guid"] == GINSO_SPIDER)
        with mock.patch.dict(spider, {"role": "keep"}):
            for seed in ("a", "b", "c", "d", "e"):
                v = rolled(seed)[2](GINSO_SPIDER)
                self.assertIn(v["kind"], ("Spiders", "Elementals"), seed)
                self.assertNotEqual(v["prefab"], "floatingRockLaserEnemy", seed)

    def test_roles_are_left_only_where_no_logic_edge_carries_the_duty(self):
        t = enemyroll.table()
        # the logic's enemies live in areas.ori tags; a role is a puzzle or completion pin, which ! marks
        self.assertEqual({p["guid"]: p["role"] for p in t["placements"] if p["role"]}, {
            ESCAPE_WORM: "keep!", BLACKROOT_FROG: "prefab:spitterEnemy!", BLACKROOT_FROG_OUTER: "prefab:spitterEnemy!",
            HORU_L2_SWARM: "kinds:Slimes+Rhinos+Swarms!",
            **{guid: "keep!" for guid in SWAMP_WORMS}})
        self.assertEqual(sorted(p["guid"] for p in t["placements"] if p["pinned"]), sorted(PINNED))

    def test_nothing_that_breaks_the_log_over_the_lava_rolls_by_it(self):
        t = enemyroll.table()
        log = next(i for i, p in enumerate(t["placements"]) if p["guid"] == HORU_L2_SWARM)
        for opts in (None, PRESETS["Chaos"]):
            self.assertEqual(swarm_spot_kinds(opts, 40)[log], {"Slimes", "Rhinos", "Swarms"}, opts)
        breakers = [k["name"] for k in t["kinds"] if k["name"] not in ("Slimes", "Rhinos", "Swarms")]
        self.assertEqual(swarm_spot_kinds({"pool": breakers}, 40)[log], {"Swarms"})

    def test_the_ginso_miniboss_worm_is_free(self):
        kinds = {rolled(seed)[2](GINSO_WORM)["kind"] for seed in ("a", "b", "c", "d", "e", "f")}
        self.assertGreater(len(kinds), 1)

    def test_the_stomp_tree_rhino_and_the_r1_door_baneling_are_free(self):
        for guid in (STOMP_RHINO, R1_DOOR_BANELING):
            kinds = {(rolled(seed)[2](guid) or {}).get("kind") for seed in ("a", "b", "c", "d", "e", "f")}
            self.assertGreater(len(kinds), 1, guid)

    def test_pool_keep_and_arena_options_bite(self):
        t, rolls, _ = rolled(opts={"pool": ["Frogs"]})
        for p, r in zip(t["placements"], rolls):
            if r is not None:
                self.assertIn(t["variants"][r]["kind"], ("Frogs", p["kind"]))
        t, rolls, _ = rolled(opts={"keep": ["Slimes"]})
        self.assertTrue(all(r is None for p, r in zip(t["placements"], rolls) if p["kind"] == "Slimes"))
        t, rolls, _ = rolled(opts={"arena": "kind"})
        self.assertTrue(all(r is None for p, r in zip(t["placements"], rolls) if p["arena"]))

    def test_floor_spots_lean_toward_slimes_and_away_from_the_bruisers(self):
        t = enemyroll.table()
        counts = Counter()
        for seed in range(12):
            for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, None)):
                # level floor spots that held none of the weighted kinds: every candidate is a change there
                if r is not None and p["spot"] == "floor" and p["flat"] and p["kind"] in ("Fronkeys", "Frogs", "Worms"):
                    counts[t["variants"][r]["kind"]] += 1
        for bruiser in ("Rhinos", "Sharks", "Banelings"):
            self.assertGreater(counts["Slimes"], 2 * counts[bruiser], bruiser)
            self.assertGreater(counts["Fronkeys"], counts[bruiser], bruiser)

    def test_a_bonus_entry_rides_the_line_and_pins_nothing(self):
        t = enemyroll.table()
        rolls = [None] * len(t["placements"])
        arena = next(i for i, p in enumerate(t["placements"]) if p["arena"])
        rolls[arena], rolls[0] = "b40", 1
        line = enemyroll.meta_line(rolls)
        self.assertIn(",b40,", line)
        self.assertEqual(enemyroll.rolls_of(line), rolls)
        self.assertIsNone(enemyroll.rolls_of(line.replace("b40", "bx")))
        self.assertEqual(enemyroll.arena_threats(rolls), enemyroll.arena_threats([None] * len(rolls)))

    def test_walkers_never_hang_over_a_drop(self):
        t = enemyroll.table()
        for seed in range(40):
            for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, None)):
                if r is not None and p["spot"] in ("roof", "wall", "air") and not p["floor"]:
                    self.assertNotIn(t["variants"][r]["kind"], ("Fronkeys", "Frogs", "Swarms"), (seed, p["scene"]))

    def test_swarms_take_floor_and_rhino_spots_and_no_other(self):
        t = enemyroll.table()
        spots = set()
        for opts in (None, PRESETS["Chaos"], dict(PRESETS["Chaos"], pool=["Swarms"])):
            for seed in range(30):
                spots |= {p["spot"] for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, opts))
                          if r is not None and t["variants"][r]["kind"] == "Swarms"}
        self.assertEqual(spots, {"floor", "rhino"})

    def test_a_swarms_own_spot_rolls_swarms_and_never_a_flier(self):
        loose = {"flyingfish": "on", "shootercap": "off"}
        for opts in (None, PRESETS["Mild"], PRESETS["Chaos"], {"flyingfish": "on"}, {"shootercap": "off"}, dict(loose, walkers="off", pools="off")):
            spots = swarm_spot_kinds(opts, 30)
            for i, kinds in spots.items():
                self.assertFalse(kinds & set(FLIERS), (opts, i))
            self.assertIn("Swarms", set().union(*spots.values()), opts)
        # a pool of nothing else leaves the swarm
        for i, kinds in swarm_spot_kinds(dict(loose, pool=list(FLIERS)), 30).items():
            self.assertEqual(kinds, {"Swarms"}, i)

    def test_a_swarms_own_spot_takes_every_ground_kind_that_fits(self):
        t = enemyroll.table()
        fits = {"Rhinos": lambda p: p["charge"] >= enemyroll.RHINO_RUN, "Sharks": lambda p: p["up"] >= enemyroll.SHARK_ROOM,
                "DropSlugs": lambda p: bool(p["ceiling"])}
        took = Counter()
        for name in [k["name"] for k in t["kinds"] if k["name"] not in FLIERS + ("Swarms",)]:
            for i, kinds in swarm_spot_kinds({"pool": [name]}, 30).items():
                p = t["placements"][i]
                if p["role"]:
                    continue
                self.assertEqual(kinds, {"Swarms", name} if fits.get(name, lambda p: True)(p) else {"Swarms"}, (name, p["scene"]))
                took[name] += name in kinds
        # each finer rule lets some of the spots through and not others
        self.assertTrue(all(0 < took[name] < took["Frogs"] for name in fits), took)

    def test_drop_slimes_leave_the_roof_only_for_a_ceiling_without_a_role(self):
        t = enemyroll.table()
        hung = Counter()
        for seed in range(40):
            for opts in (None, PRESETS["Chaos"]):
                for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, opts)):
                    if r is not None and t["variants"][r]["kind"] == "DropSlugs" and p["spot"] != "roof":
                        self.assertTrue(p["ceiling"], (seed, p["scene"]))
                        self.assertFalse(p["role"], (seed, p["scene"]))
                        hung[p["spot"]] += 1
        self.assertGreater(hung["floor"], 0)
        self.assertGreater(hung["air"], 0)

    def test_the_shooter_cap_and_flying_fish_switches(self):
        t = enemyroll.table()
        ranged = lambda rolls: sum(1 for r in rolls if r is not None and t["variants"][r]["kind"] in enemyroll.RANGED)
        capped, free = enemyroll.roll("test", 1, None), enemyroll.roll("test", 1, {"shootercap": "off"})
        self.assertGreater(ranged(free), ranged(capped))
        fish = lambda rolls: sum(1 for p, r in zip(t["placements"], rolls) if r is not None and t["variants"][r]["kind"] == "Fish" and p["spot"] != "water")
        self.assertEqual(fish(capped), 0)
        self.assertGreater(fish(enemyroll.roll("test", 1, {"flyingfish": "on"})), 0)

    def test_a_redo_of_the_narrowed_scenes_is_the_full_roll(self):
        t = enemyroll.table()
        kind = lambda r, p: p["kind"] if r is None else t["variants"][r]["kind"]
        rippled = 0
        for seed in map(str, range(12)):
            base = enemyroll.roll(seed, 1, None)
            # sending every borrowed shooter home frees seats later placements in its scene may take
            slots = [i for i, (p, r) in enumerate(zip(t["placements"], base))
                     if kind(r, p) in enemyroll.RANGED and p["kind"] not in enemyroll.RANGED]
            own = lambda i: frozenset(j for j, v in enumerate(t["variants"]) if v["prefab"] == t["placements"][i]["prefab"])
            allowed = {i: own(i) for i in slots}
            scenes = {t["placements"][i]["scene"] for i in slots}
            full = enemyroll.roll(seed, 1, None, allowed)
            self.assertEqual(enemyroll.roll(seed, 1, None, allowed, (base, scenes)), full, seed)
            rippled += any(full[i] != base[i] for i, p in enumerate(t["placements"]) if i not in allowed and p["scene"] in scenes)
        self.assertGreater(rippled, 0)

    def test_grounded_kinds_take_level_or_gentle_ground_and_the_grotto_shark_is_scripted(self):
        t = enemyroll.table()
        for seed in ("a", "b", "c", "d", "e", "f"):
            rolls = enemyroll.roll(seed, 1, None)
            for p, r in zip(t["placements"], rolls):
                kind = t["variants"][r]["kind"] if r is not None else None
                if p["spot"] == "floor" and kind in enemyroll.GROUNDED and p["kind"] != kind:
                    self.assertTrue(p["gentle"] if kind in enemyroll.SLOPE_OK else p["flat"], (seed, p["scene"], kind))
                if p["scene"] == "moonGrottoEnemyPuzzle" and p["kind"] == "Sharks":
                    self.assertIsNone(r)

    def test_sharks_on_land_get_room_to_jump(self):
        t = enemyroll.table()
        landed = 0
        for seed in range(60):
            for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, None)):
                if r is not None and t["variants"][r]["kind"] == "Sharks" and p["kind"] != "Sharks":
                    self.assertGreaterEqual(p["up"], enemyroll.SHARK_ROOM, (seed, p["scene"]))
                    landed += 1
        self.assertGreater(landed, 0)

    def test_borrowed_walkers_get_a_landing_and_rhinos_a_run(self):
        t = enemyroll.table()
        borrowed = Counter()
        for seed in range(60):
            for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, None)):
                kind = r is not None and t["variants"][r]["kind"]
                if kind in enemyroll.FLOOR_WALKERS and p["kind"] != kind and p["spot"] not in ("air", "water", "shark"):
                    self.assertGreaterEqual(p["landing"], enemyroll.LANDING, (seed, p["scene"], kind))
                    if kind == "Rhinos":
                        self.assertGreaterEqual(p["charge"], enemyroll.RHINO_RUN, (seed, p["scene"]))
                    borrowed[kind] += 1
        self.assertEqual(set(borrowed), set(enemyroll.FLOOR_WALKERS))

    def test_banelings_and_rhinos_take_gentle_slopes_and_sharks_do_not(self):
        t = enemyroll.table()
        sloped = [i for i, p in enumerate(t["placements"])
                  if p["spot"] == "floor" and p["gentle"] and not p["flat"] and p["kind"] not in enemyroll.GROUNDED]
        self.assertTrue(sloped)
        landed = Counter()
        for seed in range(60):
            rolls = enemyroll.roll(str(seed), 1, None)
            for i in sloped:
                if rolls[i] is not None:
                    landed[t["variants"][rolls[i]]["kind"]] += 1
        self.assertGreater(landed["Banelings"], 0)
        self.assertGreater(landed["Rhinos"], 0)
        self.assertEqual(landed["Sharks"], 0)

    def test_an_elemental_behind_a_purple_door_wants_a_killer(self):
        t = enemyroll.table()
        index = {p["guid"]: i for i, p in enumerate(t["placements"])}
        rolls = [None] * len(t["placements"])
        rolls[index[GINSO_WORM]] = next(i for i, v in enumerate(t["variants"]) if v["prefab"] == "floatTurretEnemyFire")
        # vanilla's own elemental rooms and the swamp rhino are always listed
        self.assertEqual(enemyroll.arena_threats([None] * len(rolls)),
                         {"ginsoTreeResurrection": ["Elementals"], "mountHoruProjectileCorridor": ["Elementals"], "thornfeltSwampStompAbility": ["Rhinos"]})
        self.assertEqual(enemyroll.arena_threats(rolls)["ginsoTreePuzzles"], ["Elementals"])
        self.assertEqual(enemyroll.gated_edges({"ginsoTreePuzzles": ["Elementals"], "nowhere": ["Rhinos"]}), {("LowerGinsoTree", "GinsoMiniBossDoor"): ["Elementals"]})
        self.assertEqual(enemyroll.kill_paths((("casual",), "WallJump"), ["Elementals"]), [(("casual",), "WallJump", k) for k in enemyroll.KILLERS["Elementals"]])
        self.assertEqual(enemyroll.kill_paths((("casual",), "Bash", "Grenade"), ["Elementals"]), [(("casual",), "Bash", "Grenade")])
        # a rhino and an elemental together: Charge Jump alone isn't enough, Stomp alone is
        self.assertEqual(enemyroll.kill_paths((("casual",), "ChargeJump"), ["Elementals", "Rhinos"]), [(("casual",), "ChargeJump", k) for k in ("Stomp", "ChargeFlame", "Grenade")])
        self.assertEqual(enemyroll.kill_paths((("casual",), "Stomp"), ["Elementals", "Rhinos"]), [(("casual",), "Stomp")])
        from test.enemy_rando_test import areas_after_form
        from test.cli_helpers import cli_params
        with mock.patch.object(enemyroll, "roll", return_value=rolls):
            areas = areas_after_form(cli_params(["--enemy-rando"]))
        conns = [c for c in areas["LowerGinsoTree|1"].connections if c.target == "GinsoMiniBossDoor|1"]
        self.assertEqual(len(conns), 1)
        for req in conns[0].get_requirements():
            self.assertTrue(any(k + "|1" in req for k in enemyroll.KILLERS["Elementals"]), req)

    def test_purple_door_rooms_never_borrow_an_exploder(self):
        t = enemyroll.table()
        seen = Counter()
        for opts in (None, PRESETS["Chaos"]):
            for seed in range(60):
                for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, opts)):
                    if p["arena"] and r is not None:
                        kind = t["variants"][r]["kind"]
                        seen[kind] += 1
                        self.assertFalse(kind in enemyroll.EXPLODERS and kind != p["kind"], (seed, opts, p["guid"], kind))
        # the rule only bites if exploders could otherwise take these spots
        self.assertGreater(seen["Slimes"], 0)

    def test_ungated_purple_door_rooms_never_borrow_a_kind_that_needs_a_killer(self):
        t = enemyroll.table()
        seen = Counter()
        for opts in (None, PRESETS["Chaos"]):
            for seed in range(60):
                for p, r in zip(t["placements"], enemyroll.roll(str(seed), 1, opts)):
                    if p["arena"] and r is not None:
                        kind, gated = t["variants"][r]["kind"], p["scene"] in enemyroll.ARENA_EDGES
                        seen[kind, gated] += 1
                        self.assertFalse(kind in enemyroll.KILLERS and kind != p["kind"] and not gated, (seed, opts, p["guid"], kind))
        # ungated rooms still roll, and kinds that need a killer still take gated ones
        self.assertGreater(seen["Fronkeys", False], 0)
        self.assertGreater(seen["Rhinos", True], 0)

    def test_bash_alone_clears_a_turret_room(self):
        kinds = enemyroll.gated_edges(enemyroll.arena_threats([None] * len(enemyroll.table()["placements"])))
        path = (("casual",), "GinsoKey", "Bash", "DoubleJump", "WallJump")
        self.assertEqual(enemyroll.kill_paths(path, kinds[("GinsoTeleporter", "TopGinsoTree")]), [path])

    def test_bash_alone_clears_a_laser_room(self):
        t = enemyroll.table()
        rolls = [None] * len(t["placements"])
        spot = next(i for i, p in enumerate(t["placements"]) if p["arena"] and p["scene"] == "mountHoruProjectileCorridor")
        rolls[spot] = next(i for i, v in enumerate(t["variants"]) if v["prefab"] == enemyroll.LASER)
        # one laser among the turrets
        self.assertEqual(enemyroll.arena_threats(rolls)["mountHoruProjectileCorridor"], ["Elementals"])
        kinds = enemyroll.gated_edges(enemyroll.arena_threats(rolls))[("R2", "HoruR2")]
        self.assertEqual(enemyroll.kill_paths((("casual",), "Bash"), kinds), [(("casual",), "Bash")])

    def test_the_line_round_trips(self):
        t, rolls, _ = rolled()
        line = enemyroll.meta_line(rolls)
        self.assertTrue(line.startswith("//EnemyRolls=" + t["version"] + ":"))
        self.assertEqual(parse_meta(line), rolls)
        self.assertIsNone(parse_meta("//EnemyRolls=00000000:1,2"))
        self.assertIsNone(parse_meta("//Enemies=hp=zone"))

    def test_a_stored_line_reads_whatever_a_spot_takes_now(self):
        t = enemyroll.table()
        first = lambda kind: next(i for i, v in enumerate(t["variants"]) if v["kind"] == kind)
        swap = {"Swarms": first("Birds"), "Birds": first("Swarms")}
        rolls = [swap.get(p["kind"]) for p in t["placements"]]
        # the version stored seeds and shipped dlls carry: what a kind or a spot takes is no part of it
        line = "//EnemyRolls=8117e403:" + ",".join("" if r is None else str(r) for r in rolls)
        self.assertEqual(enemyroll.rolls_of(line), rolls)
        self.assertEqual(enemyroll.meta_line(rolls), line)


class TheSeedCarriesIt(unittest.TestCase):
    def test_cli_seed_and_spoiler(self):
        files = cli_lines(["--enemy-rando"])
        seed, spoiler = files["randomizer0.bfr"], files["spoiler0.txt"]
        lines = [l for l in seed if l.startswith("//EnemyRolls=")]
        self.assertEqual(len(lines), 1)
        self.assertIsNotNone(parse_meta(lines[0]))
        self.assertFalse(any("Enemies" in l for l in spoiler))

    def test_no_line_without_the_variation(self):
        seed = cli_lines([])["randomizer0.bfr"]
        self.assertFalse(any(l.startswith("//EnemyRolls=") for l in seed))


class TheDownloadRebuildsIt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import google.auth.credentials
        from google.cloud import ndb
        cls.ndb_client = ndb.Client(project="unit-test", credentials=google.auth.credentials.AnonymousCredentials())

    def setUp(self):
        self._ctx = self.ndb_client.context()
        self._ctx.__enter__()

    def tearDown(self):
        self._ctx.__exit__(None, None, None)

    def test_the_stored_rolls_ride_every_download(self):
        from enums import KeyMode, LogicPath, PathDifficulty
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
        p = SeedGenParams(seed="enemies")
        p.sync = MultiplayerOptions()
        p.spoilers, p.placements = [""], []
        p.logic_paths = [LogicPath.CASUAL_CORE]
        p.key_mode = KeyMode.CLUES
        p.path_diff = PathDifficulty.NORMAL
        p.variations = [Variation.ENEMY_RANDO]
        p.players = 1
        p.tracking = False
        rolls = enemyroll.roll("enemies", 1, None)
        p.enemy_rolls = {"1": rolls}
        self.assertIn(enemyroll.meta_line(rolls), p.get_seed(1).splitlines())
        from seedbuilder import enemytags
        # nothing stored (a plando): rolled from the name on the way out
        p.enemy_rolls = None
        off = enemytags.off_tokens(p.variations)
        named = enemytags.roll_world("enemies", 1, None, enemytags.path_tags(["casual-core"]), off,
                                     earlier=[off | p.unplaced_tokens(1, enemytags.get_areas())])
        self.assertIn(enemyroll.meta_line(named), p.get_seed(1).splitlines())


if __name__ == "__main__":
    unittest.main()
