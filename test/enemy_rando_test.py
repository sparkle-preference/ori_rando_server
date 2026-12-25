"""Enemy rando, server side: the flag rides the header and a lure path counts while its enemy is there."""
import unittest
from unittest import mock

from enums import Variation
from seedbuilder.generator import SeedGenerator
from test.cli_helpers import cli_lines, cli_params


class _Stop(Exception):
    pass


def areas_after_form(params):
    """The generator's areas right after form_areas, before any walking."""
    sg = SeedGenerator()
    with mock.patch.object(SeedGenerator, "create_warp_paths", side_effect=_Stop):
        try:
            sg.setSeedAndPlaceItems(params)
        except _Stop:
            pass
    return sg.areas


class LurePathsFollowTheRoll(unittest.TestCase):
    PATHS = ["--custom-logic", "casual-core,standard-core,standard-lure"]

    def _roof_to_gauntlet(self, extra):
        areas = areas_after_form(cli_params(self.PATHS + extra))
        conns = [c for c in areas["DeathGauntletRoof|1"].connections if c.target == "DeathGauntlet|1"]
        self.assertEqual(len(conns), 1)
        return conns[0].get_requirements()

    def test_with_lures_the_edge_is_free(self):
        self.assertIn([], self._roof_to_gauntlet([]))

    def test_enemy_rando_keeps_it_while_a_fronkey_stands_on_the_roof(self):
        from seedbuilder import enemyroll, enemytags
        t = enemyroll.table()
        roof = enemytags.slot_of(enemytags.get_areas()["enemy"]["names"]["GroveShortcutAFronkey"])
        for prefab, kept in (("jumperEnemy", [[], ["Stomp|1"]]), ("acidSlugEnemy", [["Stomp|1"]])):
            rolls = [None] * len(t["placements"])
            rolls[roof] = next(i for i, v in enumerate(t["variants"]) if v["prefab"] == prefab)
            with mock.patch.object(enemytags, "roll_world", return_value=rolls):
                self.assertEqual(sorted(self._roof_to_gauntlet(["--enemy-rando"])), kept, prefab)


class HeaderFlag(unittest.TestCase):
    def test_the_flag_rides_the_header_and_the_seed_still_rolls(self):
        seed = cli_lines(["--enemy-rando", "--open-world"])["randomizer0.bfr"]
        self.assertIn("EnemyRando", seed[0])
        self.assertEqual(seed[1], "// SEED_FORMAT: 2")

    def test_the_plando_builder_knows_every_variation(self):
        import os
        import re
        src = open(os.path.join(os.path.dirname(__file__), "..", "map", "src", "PlandoBuilder.js"), encoding="utf-8").read()
        from seedbuilder.seedparams import RETIRED_VARS
        listed = set(re.findall(r'"(\w+)"', re.search(r"const VALID_VARS = \[(.*?)\]", src, re.S).group(1)))
        self.assertEqual(set(v.value for v in Variation) - {v.value for v in RETIRED_VARS} - listed, set())

    def test_variation_round_trips(self):
        self.assertEqual(Variation.mk("EnemyRando"), Variation.ENEMY_RANDO)



class BingoDefeatGoals(unittest.TestCase):
    def test_defeat_goals_leave_the_pool(self):
        import random
        from bingo import BingoGenerator, DefeatGoal
        with_ = BingoGenerator.goal_pool(random.Random(1), True, "normal", True)
        without = BingoGenerator.goal_pool(random.Random(1), True, "normal", True, enemy_rando=True)
        self.assertTrue(any(isinstance(g, DefeatGoal) for g in with_))
        self.assertFalse(any(isinstance(g, DefeatGoal) for g in without))

    def test_deaths_to_a_rolled_enemy_leave_the_pool(self):
        import random
        from bingo import BingoGenerator
        rolled = {"Valley Map Baneling", "Valley Floor Frogs", "Ginso Escape Fronkey", "Stomp Rhino", "R1 Door Baneling"}
        names = lambda pool: {g.name for group in pool if group.name == "DieTo" for g in group.goals}
        with_ = names(BingoGenerator.goal_pool(random.Random(1), True, "normal", True))
        without = names(BingoGenerator.goal_pool(random.Random(1), True, "normal", True, enemy_rando=True))
        self.assertEqual(with_ & rolled, rolled)
        self.assertEqual(without & rolled, set())

    def test_drowning_an_amphibian_is_not_early(self):
        import random
        from bingo import BingoGenerator
        frog = lambda **kw: next(g for g in BingoGenerator.goal_pool(random.Random(1), True, "normal", True, **kw)
                                 if g.name == "DrownFrog")
        self.assertIn("early", frog().tags)
        self.assertNotIn("early", frog(enemy_rando=True).tags)
        self.assertFalse(frog(enemy_rando=True).to_card(random.Random(1)).early)


class EnemyOptions(unittest.TestCase):
    def test_defaults_make_no_line(self):
        from seedbuilder import enemyopts
        self.assertIsNone(enemyopts.meta_line({}))
        self.assertIsNone(enemyopts.meta_line({"hp": "zone", "pool": enemyopts.KINDS, "walkers": "on"}))

    def test_round_trip_and_order(self):
        from seedbuilder import enemyopts
        opts = {"walkers": "off", "pool": ["Slimes", "Frogs"], "hp": "0.5-2"}
        line = enemyopts.meta_line(opts)
        self.assertEqual(line, "//Enemies=pool=Slimes+Frogs;hp=0.5-2;walkers=off")
        self.assertEqual(enemyopts.parse_meta(line), enemyopts.normalize(opts))

    def test_an_old_logic_switch_is_read_and_ignored(self):
        from seedbuilder import enemyopts, enemyroll
        self.assertIsNone(enemyopts.normalize({"logic": "off"}))
        self.assertIsNone(enemyopts.problem({"logic": "off"}))
        self.assertEqual(enemyopts.parse_meta("//Enemies=hp=0.5-2;logic=off"), {"hp": "0.5-2"})
        self.assertEqual(enemyopts.meta_line({"logic": "off", "walkers": "off"}), "//Enemies=walkers=off")
        self.assertEqual(enemyroll.roll("test", 1, {"logic": "off"}), enemyroll.roll("test", 1, None))
        params = cli_params(["--enemy-rando", "--enemy-opts", "logic=off;hp=0.5-2"])
        self.assertEqual(params.enemy_opts, {"hp": "0.5-2"})

    def test_bad_values_are_dropped(self):
        from seedbuilder import enemyopts
        self.assertIsNone(enemyopts.normalize({"hp": "9-0.1", "arena": "sure", "zzz": 1}))
        # an all-unknown pool stays empty, never defaulted
        self.assertEqual(enemyopts.normalize({"pool": ["Dragons"]}), {"pool": []})
        self.assertEqual(enemyopts.normalize({"pool": ["Dragons", "Frogs"]}), {"pool": ["Frogs"]})

    def test_an_empty_pool_is_refused(self):
        from seedbuilder import enemyopts
        self.assertIn("at least one", enemyopts.problem({"pool": []}))
        self.assertIsNone(enemyopts.problem({"pool": ["Frogs"]}))
        from seedbuilder.seedparams import seed_mode_problem
        from types import SimpleNamespace
        p = SimpleNamespace(players=1, start="Glades", variations=[Variation.ENEMY_RANDO], world_settings=None,
                            ap_mode=False, sync=SimpleNamespace(enabled=False), enemy_opts={"pool": []})
        self.assertIn("at least one", seed_mode_problem(p))

    def test_the_presets_say_what_they_mean(self):
        from seedbuilder import enemyopts
        self.assertIsNone(enemyopts.meta_line(enemyopts.PRESETS["Standard"]))
        self.assertEqual(enemyopts.meta_line(enemyopts.PRESETS["Mild"]),
                         "//Enemies=pool=Fronkeys+Frogs+Slimes+Banelings+DropSlugs+Worms+Birds+Swarms+Spiders+Fish;keep=Worms;arena=kind;pools=off;walkers=off")
        self.assertEqual(enemyopts.meta_line(enemyopts.PRESETS["Chaos"]),
                         "//Enemies=hp=0.5-2;dmg=0.5-2;respawn=0.25-1;flyingfish=on;shootercap=off")

    def test_respawn_ranges_only_speed_up(self):
        from seedbuilder import enemyopts
        self.assertEqual(enemyopts.normalize({"respawn": "0.25-1"}), {"respawn": "0.25-1"})
        self.assertEqual(enemyopts.normalize({"respawn": "0.5-0.5"}), {"respawn": "0.5-0.5"})
        self.assertIsNone(enemyopts.normalize({"respawn": "vanilla"}))
        for bad in ("0.5-2", "0.1-1", "1-0.5", "zone", "fast", 1):
            self.assertIsNone(enemyopts.normalize({"respawn": bad}), bad)
            self.assertEqual(enemyopts.problem({"respawn": bad}),
                             "Enemy Rando's respawn range needs two numbers from 0.25 to 1, low first.", bad)
        self.assertIsNone(enemyopts.problem({"respawn": "vanilla"}))
        self.assertIsNone(enemyopts.problem({"respawn": "0.25-1"}))
        # hp and dmg keep their own ceiling
        self.assertEqual(enemyopts.normalize({"hp": "1-4", "dmg": "0.5-2"}), {"hp": "1-4", "dmg": "0.5-2"})

    def test_respawn_sits_after_damage_on_the_line(self):
        from seedbuilder import enemyopts
        opts = {"arena": "kind", "respawn": "0.5-1", "hp": "0.5-2", "flyingfish": "on"}
        line = enemyopts.meta_line(opts)
        self.assertEqual(line, "//Enemies=hp=0.5-2;respawn=0.5-1;arena=kind;flyingfish=on")
        self.assertEqual(enemyopts.parse_meta(line), enemyopts.normalize(opts))

    def test_an_old_line_without_respawn_reads_as_vanilla(self):
        from seedbuilder import enemyopts, enemyroll
        old = "//Enemies=hp=0.5-2;dmg=0.5-2;flyingfish=on;shootercap=off"
        opts = enemyopts.parse_meta(old)
        self.assertNotIn("respawn", opts)
        self.assertEqual(enemyopts.meta_line(opts), old)
        # respawn plays no part in the rolls
        for seed in range(5):
            self.assertEqual(enemyroll.roll(seed, 1, enemyopts.PRESETS["Chaos"]), enemyroll.roll(seed, 1, opts))

    def test_the_cli_takes_respawn(self):
        self.assertEqual(cli_params(["--enemy-rando", "--enemy-opts", "respawn=0.25-1"]).enemy_opts, {"respawn": "0.25-1"})
        with self.assertRaises(SystemExit):
            cli_params(["--enemy-rando", "--enemy-opts", "respawn=0.5-2"])

    def test_the_cli_seed_carries_the_line(self):
        seed = cli_lines(["--enemy-rando", "--open-world", "--enemy-opts", "hp=0.5-2;pool=Frogs+Slimes;walkers=off;respawn=0.5-1"])["randomizer0.bfr"]
        self.assertIn("//Enemies=pool=Frogs+Slimes;hp=0.5-2;respawn=0.5-1;walkers=off;floors=on", seed)
        plain = cli_lines(["--enemy-rando", "--open-world"])["randomizer0.bfr"]
        self.assertEqual([l for l in plain if l.startswith("//Enemies=")], ["//Enemies=floors=on"])
        self.assertFalse(any(l.startswith("//Enemies=") for l in cli_lines(["--open-world"])["randomizer0.bfr"]))

    def test_floors_are_on_only_where_the_line_says_so(self):
        from seedbuilder import enemyopts
        self.assertEqual(enemyopts.meta_line({}, floors=True), "//Enemies=floors=on")
        self.assertEqual(enemyopts.meta_line(enemyopts.PRESETS["Mild"], floors=True),
                         enemyopts.meta_line(enemyopts.PRESETS["Mild"]) + ";floors=on")
        self.assertEqual(enemyopts.parse_meta("//Enemies=walkers=off;floors=on"), {"walkers": "off", "floors": "on"})
        # a line from before the key, or without it, means off
        self.assertEqual(enemyopts.parse_meta("//Enemies=walkers=off"), {"walkers": "off"})
        self.assertIsNone(enemyopts.normalize({"floors": "off"}))
        # never a page option
        self.assertNotIn(enemyopts.FLOORS, enemyopts.SWITCHES)
        self.assertFalse(any(enemyopts.FLOORS in p for p in enemyopts.PRESETS.values()))


class EnemyOptionsDownload(unittest.TestCase):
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

    def test_the_line_is_rebuilt_on_download(self):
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
        p.enemy_opts = {"walkers": "off", "pool": ["Frogs"]}
        self.assertIn("//Enemies=pool=Frogs;walkers=off", p.get_seed(1).splitlines())
        p.enemy_opts = None
        self.assertFalse(any(l.startswith("//Enemies=") for l in p.get_seed(1).splitlines()))
        # a seed generated with floors keeps them on every download
        p.enemy_floors = True
        self.assertIn("//Enemies=floors=on", p.get_seed(1).splitlines())

    def test_a_new_seed_has_floors_and_a_stored_one_keeps_its_line(self):
        from seedbuilder.seedparams import SeedGenParams
        from test.box_preplacement_test import POOL
        blob = {"seed": "floors", "paths": ["casual-core"], "variations": ["EnemyRando"], "itemPool": POOL, "selectedPool": "Custom"}
        with mock.patch.object(SeedGenParams, "put", lambda self: None):
            new = SeedGenParams.from_json(blob, store=False)
            self.assertTrue(new.generate(store=False))
        self.assertIn("//Enemies=floors=on", new.get_seed(1, include_sync=False).splitlines())
        stored = SeedGenParams.from_json(blob, store=False)
        stored.spoilers, stored.placements = new.spoilers, new.placements
        self.assertFalse(any(l.startswith("//Enemies=") for l in stored.get_seed(1, include_sync=False).splitlines()))
        # a plando fill plays as a plando
        with mock.patch.object(SeedGenParams, "put", lambda self: None):
            fill = SeedGenParams.from_json(blob, store=False)
            self.assertTrue(fill.generate(store=False, floors=False))
        self.assertFalse(fill.enemy_floors_for(1))
        self.assertFalse(any(l.startswith("//Enemies=") for l in fill.get_seed(1, include_sync=False).splitlines()))

    def test_only_a_seed_whose_logic_followed_its_roll_names_the_paths_it_shuts(self):
        from enums import KeyMode, LogicPath, PathDifficulty
        from seedbuilder import enemytags
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
        p = SeedGenParams(seed="enemies", players=1, tracking=False, spoilers=[""], placements=[])
        p.sync = MultiplayerOptions()
        p.logic_paths, p.variations = [LogicPath.CASUAL_CORE], [Variation.ENEMY_RANDO]
        p.key_mode, p.path_diff = KeyMode.CLUES, PathDifficulty.NORMAL

        def shut():
            return [l for l in p.get_seed(1).splitlines() if l.startswith(enemytags.SHUT_PREFIX)]
        # stored before the minimums: the fill counted every path
        p.enemy_rolls = {"1": enemytags.roll_world("enemies", 1, None, enemytags.path_tags(["casual-core"]), floors=True)}
        self.assertEqual(shut(), [])
        p.is_plando = True
        self.assertEqual(shut(), [])
        for p.enemy_floors, p.is_plando in ((True, False), (False, True)):
            logic = enemytags.EnemyLogic(p.enemy_rolls["1"], floors=p.enemy_floors)
            self.assertEqual(shut(), [logic.shut_line()])
        p.variations = []
        self.assertEqual(shut(), [])

    def test_a_plando_fill_rolls_and_reads_without_the_minimums(self):
        from seedbuilder import enemytags
        from seedbuilder.seedparams import SeedGenParams
        from test.box_preplacement_test import POOL
        blob = {"seed": "floors", "paths": ["casual-core"], "variations": ["EnemyRando"], "itemPool": POOL, "selectedPool": "Custom"}
        with mock.patch.object(SeedGenParams, "put", lambda self: None), \
                mock.patch.object(enemytags, "roll_world", wraps=enemytags.roll_world) as rolls, \
                mock.patch.object(enemytags, "EnemyLogic", wraps=enemytags.EnemyLogic) as logic:
            self.assertTrue(SeedGenParams.from_json(blob, store=False).generate(store=False, floors=False))
        self.assertTrue(rolls.call_args_list and all(c[0][6] is False for c in rolls.call_args_list))
        self.assertTrue(logic.call_args_list and all(c[0][2] is False for c in logic.call_args_list))

    def test_a_world_preset_at_standard_options_does_not_take_world_ones(self):
        from types import SimpleNamespace
        from seedbuilder.seedparams import world_view
        chaos = {"hp": "0.5-2", "dmg": "0.5-2"}
        # a saved preset leaves Standard options out entirely
        base = SimpleNamespace(enemy_opts=chaos, world_settings=[
            {}, {"variations": ["EnemyRando"]}, {"variations": ["EnemyRando"], "enemyOpts": {"walkers": "off"}}])
        self.assertEqual(world_view(base, 1).enemy_opts, chaos)
        self.assertEqual(world_view(base, 2).enemy_opts, {})
        self.assertEqual(world_view(base, 3).enemy_opts, {"walkers": "off"})

    def test_default_options_load_as_an_empty_object(self):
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
        p.enemy_opts = None
        self.assertEqual(p.to_json()["enemyOpts"], {})

    def test_a_plando_rolls_from_its_name(self):
        from models import Seed
        from seedbuilder import enemyroll, enemytags
        from seedbuilder.seedparams import SeedGenParams
        put, SeedGenParams.put = SeedGenParams.put, lambda self: None
        try:
            params = SeedGenParams.from_plando(Seed(id="uid:En", name="En", players=1, placements=[], flags=["EnemyRando"]))
        finally:
            SeedGenParams.put = put
        params.tracking = False
        off = enemytags.off_tokens(params.variations)
        rolls = enemytags.roll_world("En", 1, None, enemytags.path_tags(["casual-core", "casual-dboost"]), off,
                                     earlier=[off | params.unplaced_tokens(1, enemytags.get_areas())])
        self.assertIn(enemyroll.meta_line(rolls), params.get_seed(1).splitlines())
        # a plando plays without floors
        self.assertFalse(any(l.startswith("//Enemies=") for l in params.get_seed(1).splitlines()))

    def test_a_plando_downloads_the_rolls_its_fill_made(self):
        from models import Seed
        from seedbuilder import enemyroll
        from seedbuilder.seedparams import SeedGenParams
        filled = enemyroll.roll("some fill seed", 1, None)
        self.assertNotEqual(filled, enemyroll.roll("En", 1, None))
        rolls = Seed.get_enemy_rolls({"1": enemyroll.meta_line(filled)})
        put, SeedGenParams.put = SeedGenParams.put, lambda self: None
        try:
            params = SeedGenParams.from_plando(Seed(id="uid:En", name="En", players=1, placements=[], flags=["EnemyRando"],
                                                    enemy_rolls=rolls))
        finally:
            SeedGenParams.put = put
        params.tracking = False
        self.assertIn(enemyroll.meta_line(filled), params.get_seed(1).splitlines())

    def test_only_rolls_made_against_this_table_are_kept(self):
        from models import Seed
        from seedbuilder import enemyroll
        good = enemyroll.roll("x", 1, None)
        line = enemyroll.meta_line(good)
        self.assertEqual(enemyroll.rolls_of(line), good)
        body = line.split(":", 1)[1]
        for bad in (enemyroll.META_PREFIX + "00000000:" + body,     # another table
                    line + ",1",                                    # one placement too many
                    line.replace(":", ":99999,", 1)[:len(line) + 7],  # a variant that doesn't exist
                    enemyroll.META_PREFIX + enemyroll.table()["version"] + ":x",
                    "//Enemies=hp=1", None, 5):
            self.assertIsNone(enemyroll.rolls_of(bad), bad)
        self.assertEqual(Seed.get_enemy_rolls({"1": line, "2": "junk", "w": line}), {"1": good})
        self.assertIsNone(Seed.get_enemy_rolls({"1": "junk"}))
        self.assertIsNone(Seed.get_enemy_rolls(None))

    def test_the_page_presets_mirror_the_server(self):
        import os
        from seedbuilder import enemyopts
        page = open(os.path.join(os.path.dirname(__file__), "..", "map", "src", "MainPage.js"), encoding="utf-8").read()
        mild, chaos = enemyopts.PRESETS["Mild"], enemyopts.PRESETS["Chaos"]
        dropped = [k for k in enemyopts.KINDS if k not in mild["pool"]]
        self.assertIn('Mild: {pool: ENEMY_KINDS.filter(k => ![%s].includes(k)), keep: [%s], arena: "%s", pools: "%s", walkers: "%s"}' % (
            ", ".join('"%s"' % k for k in dropped), ", ".join('"%s"' % k for k in mild["keep"]), mild["arena"], mild["pools"], mild["walkers"]), page)
        self.assertIn('Chaos: {hp: "%s", dmg: "%s", respawn: "%s", flyingfish: "%s", shootercap: "%s"}' % (
            chaos["hp"], chaos["dmg"], chaos["respawn"], chaos["flyingfish"], chaos["shootercap"]), page)
        self.assertIn("const ENEMY_SWITCHES = {%s}" % ", ".join('%s: "%s"' % (k, enemyopts.DEFAULTS[k]) for k in enemyopts.SWITCHES), page)

    def test_every_preset_rolls_wilhelms_cliff_unless_the_switch_keeps_him(self):
        from seedbuilder import enemyopts, enemyroll
        at = [p["guid"] for p in enemyroll.table()["placements"]].index(enemyroll.WILHELM)
        for name, preset in enemyopts.PRESETS.items():
            self.assertNotEqual({enemyroll.roll(s, 1, preset)[at] for s in range(40)}, {None}, name)
        self.assertEqual({enemyroll.roll(s, 1, {"wilhelm": "on"})[at] for s in range(40)}, {None})

    def test_wilhelms_cliff_only_takes_kinds_a_bash_throws(self):
        from seedbuilder import enemyroll
        t = enemyroll.table()
        at = [p["guid"] for p in t["placements"]].index(enemyroll.WILHELM)
        kinds = {t["variants"][r]["kind"] for r in (enemyroll.roll(s, 1, {})[at] for s in range(120)) if r is not None}
        self.assertEqual(kinds, set(enemyroll.THROWN))


class EnemyOptionsRefusals(unittest.TestCase):
    def _params(self, variations, opts=None):
        from types import SimpleNamespace
        return SimpleNamespace(players=1, start="Glades", variations=variations, world_settings=None,
                               ap_mode=False, sync=SimpleNamespace(enabled=False), enemy_opts=opts)

    def test_archipelago_takes_it(self):
        from seedbuilder.seedparams import seed_mode_problem
        with mock.patch("util.ARCHIPELAGO", True):
            p = self._params([Variation.ENEMY_RANDO])
            p.ap_mode, p.tracking = True, True
            self.assertNotIn("Enemy Rando", seed_mode_problem(p) or "")

    def test_a_bad_range_is_refused_not_dropped(self):
        from seedbuilder.seedparams import seed_mode_problem
        self.assertIn("health range", seed_mode_problem(self._params([Variation.ENEMY_RANDO], {"hp": "0.1-2"})))
        self.assertIn("damage range", seed_mode_problem(self._params([Variation.ENEMY_RANDO], {"dmg": "2-1"})))
        self.assertIn("respawn range", seed_mode_problem(self._params([Variation.ENEMY_RANDO], {"respawn": "0.5-2"})))
        self.assertIsNone(seed_mode_problem(self._params([Variation.ENEMY_RANDO], {"hp": "0.5-2", "dmg": "vanilla", "respawn": "0.25-1"})))

    def test_the_cli_refuses_bad_options(self):
        with self.assertRaises(SystemExit):
            cli_params(["--enemy-rando", "--enemy-opts", "hp=9-1"])

    def test_a_non_string_mode_is_a_refusal(self):
        from seedbuilder.seedparams import seed_mode_problem
        self.assertIn("health range", seed_mode_problem(self._params([Variation.ENEMY_RANDO], {"hp": 3})))


if __name__ == "__main__":
    unittest.main()
