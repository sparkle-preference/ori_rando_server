"""Enemy rando in an AP yaml: no lure pathsets, and a miniboss room's killers past its door."""
import importlib.util
import json
import os
import unittest
from unittest import mock

from archipelago.convert import ap_variations, build_ap_config
from archipelago.yaml_emit import BASE_DATA_VERSION, DATA_VERSION, arena_killers, emit_yaml, make_config
from enums import Variation
from seedbuilder import enemyroll, enemytags


def apworld_shared():
    # the apworld package imports Archipelago at its root; shared.py stands alone
    path = os.path.join(os.path.dirname(__file__), "..", "archipelago", "oride_apworld", "oride", "shared.py")
    spec = importlib.util.spec_from_file_location("oride_shared_undertest", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def elemental_roll():
    """A roll with an elemental in one gated miniboss room, vanilla everywhere else."""
    t = enemyroll.table()
    rolls = [None] * len(t["placements"])
    scene = next(s for s in enemyroll.ARENA_EDGES if any(p["arena"] and p["scene"] == s for p in t["placements"]))
    spot = next(i for i, p in enumerate(t["placements"]) if p["arena"] and p["scene"] == scene)
    rolls[spot] = next(i for i, v in enumerate(t["variants"]) if v["kind"] == "Elementals")
    return rolls, scene


class YamlTests(unittest.TestCase):
    def test_lure_paths_leave_the_pathsets(self):
        paths = ["standard-core", "standard-lure"]
        plain = make_config({}, [], {}, paths, variations=ap_variations([]))
        enemy = make_config({}, [], {}, paths, variations=ap_variations([Variation.ENEMY_RANDO]))
        self.assertIn("standardLure", plain["pathsets"])
        self.assertNotIn("standardLure", enemy["pathsets"])
        self.assertIn("standardCore", enemy["pathsets"])
        self.assertTrue(enemy["variations"]["enemy_rando"])
        self.assertNotIn("arena_killers", plain)

    def test_a_lure_path_with_its_enemy_rides_in_the_overrides_without_its_tag(self):
        paths = ["casual-core", "standard-core", "standard-lure"]
        vanilla = [None] * len(enemyroll.table()["placements"])
        def lures(logic_paths, rolls=vanilla):
            config = make_config({}, [], {}, logic_paths, variations=ap_variations([Variation.ENEMY_RANDO]), enemy_rolls=rolls, enemy_floors=True)
            held = set(config["pathsets"])
            return [p["reqs"] for o in config.get("graph_overrides", []) if (o["home"], o["target"]) == ("WilhelmLedge", "WilhelmExp")
                    for p in o["paths"] if set(p["tags"]) <= held]
        self.assertIn(["Bash", "WallJump"], lures(paths))
        self.assertNotIn(["Bash", "WallJump"], lures(paths[:2]))
        gone = list(vanilla)
        gone[enemytags.slot_of(enemytags.get_areas()["enemy"]["names"]["SorrowValleyDBirdA"])] = next(
            i for i, v in enumerate(enemyroll.table()["variants"]) if v["prefab"] == "mortarWormEnemy")
        self.assertNotIn(["Bash", "WallJump"], lures(paths, gone))

    def test_an_elemental_arena_sends_its_killers(self):
        rolls, scene = elemental_roll()
        config = make_config({}, [], {}, ["standard-core"], variations=ap_variations([Variation.ENEMY_RANDO]), enemy_rolls=rolls)
        edges = {(k["home"], k["target"]) for k in config["arena_killers"]}
        self.assertTrue(set(enemyroll.ARENA_EDGES[scene]) <= edges, edges)
        for k in config["arena_killers"]:
            self.assertEqual(k["kills"], [list(enemyroll.KILLERS["Elementals"])])
        # vanilla's own elemental rooms ride along; their paths already carry a killer
        vanilla = {(k["home"], k["target"]) for k in arena_killers([None] * len(rolls))}
        self.assertTrue(vanilla and vanilla < edges, vanilla)

    def test_a_rolled_worlds_config_reads_back_from_its_yaml(self):
        if importlib.util.find_spec("yaml") is None:
            self.skipTest("pyyaml not installed (dev-only check)")
        import yaml
        rolls = enemytags.roll_world("yaml", 1, None, enemytags.path_tags(["casual-core"]), floors=True)
        config = make_config({}, [], {}, ["casual-core"], variations=ap_variations([Variation.ENEMY_RANDO]),
                             enemy_rolls=rolls, enemy_floors=True)
        self.assertTrue(config["arena_killers"] and config["graph_overrides"])
        self.assertEqual(yaml.safe_load(emit_yaml(config, "Ori1"))["Ori DE Rando"]["orirando"], config)

    def test_an_enemy_roll_needs_the_newest_apworld_only_for_its_overrides(self):
        rolls = enemytags.roll_world("yaml", 1, None, enemytags.path_tags(["casual-core"]), floors=True)
        stamped = lambda **kw: make_config({}, [], {}, ["casual-core"], **kw)["data_version"]
        enemy = ap_variations([Variation.ENEMY_RANDO])
        self.assertEqual(stamped(), BASE_DATA_VERSION)
        self.assertEqual(stamped(variations=enemy, enemy_rolls=[None] * len(rolls)), BASE_DATA_VERSION)
        self.assertEqual(stamped(variations=enemy, enemy_rolls=rolls), DATA_VERSION)
        self.assertLess(BASE_DATA_VERSION, DATA_VERSION)


class ApworldTests(unittest.TestCase):
    def test_kill_paths_grow_like_the_generator(self):
        kill_paths = apworld_shared().kill_paths
        paths = [{"tags": ["standardCore"], "reqs": ["Bash"]}, {"tags": [], "reqs": ["Climb", "Dash"]}]
        kills = [["Grenade", "Bash", "Stomp"]]
        grown = kill_paths(paths, kills)
        self.assertEqual(grown[0], {"tags": ["standardCore"], "reqs": ["Bash"]})
        self.assertEqual([p["reqs"] for p in grown[1:]], [["Climb", "Dash", "Grenade"], ["Climb", "Dash", "Bash"], ["Climb", "Dash", "Stomp"]])
        # two kinds: a path grows once per kind it can't already kill
        two = kill_paths([{"tags": [], "reqs": ["Stomp"]}], [["Grenade", "Bash", "Stomp"], ["Stomp", "ChargeFlame", "Grenade"]])
        self.assertEqual([p["reqs"] for p in two], [["Stomp"]])
        self.assertEqual([p["reqs"] for p in kill_paths([], [["Grenade"]])], [["Grenade"]])


class EachWorldsYaml(unittest.TestCase):
    def test_a_worlds_own_preset_reaches_its_yaml(self):
        from enums import KeyMode, LogicPath
        from seedbuilder.seedparams import SeedGenParams, spawn_view, world_view

        class Params(object):
            ap_mode, players, player_names, key, ap_death_link, enemy_rolls, enemy_floors = True, 2, [], None, False, None, True
            logic_paths, key_mode, variations = [LogicPath.CASUAL_CORE], KeyMode.CLUES, []
            spawn, spawns, start = "Glades", ["Glades", "Swamp"], None
            world_settings = [None, {"paths": ["casual-core", "standard-core"], "keyMode": "Shards", "variations": ["EnemyRando"]}]

            def world_params(self, w):
                return world_view(self, w)

            def spawn_for(self, w):
                return spawn_view(self, w)

            def get_seed_data(self, w):
                return {}

        seen = {}
        with mock.patch("archipelago.convert.build_ap_config", side_effect=lambda *a, **k: seen.update(k) or {}), \
                mock.patch("archipelago.convert.keystone_tier_list", return_value=[]):
            SeedGenParams.ap_config(Params(), 2)
        self.assertEqual(seen["logic_paths"], ["casual-core", "standard-core"])
        self.assertEqual(seen["key_mode"], "Shards")
        self.assertEqual(seen["spawn_zone"], "Swamp")
        self.assertTrue(seen["variations"].get("enemy_rando"))
        self.assertIs(seen["enemy_floors"], True)

    def test_cli_gen_writes_each_worlds_own_logic_and_enemies(self):
        from test.cli_helpers import cli_lines
        worlds = [{}, {"paths": ["casual-core"], "keyMode": "Shards", "variations": ["EnemyRando"], "spawn": "Swamp", "spawnSKs": 1}]
        with mock.patch("archipelago.convert.build_ap_config", side_effect=build_ap_config) as build:
            files = cli_lines(["--players", "2", "--share-mode", "multiworld", "--ap-export", "skills,teleporters,events",
                               "--world-settings", json.dumps(worlds)])
        plain, enemy = (call.kwargs for call in build.call_args_list)
        self.assertIn("standard-core", plain["logic_paths"])
        self.assertEqual((enemy["logic_paths"], enemy["key_mode"]), (["casual-core"], "Shards"))
        self.assertEqual((plain["spawn_zone"], enemy["spawn_zone"]), ("Glades", "Swamp"))
        rolls = next(l for l in files["randomizer_2.bfr"] if l.startswith("//EnemyRolls="))
        self.assertEqual((plain["enemy_rolls"], enemy["enemy_rolls"]), (None, enemyroll.rolls_of(rolls)))
        self.assertIs(enemy["enemy_floors"], True)
        self.assertEqual(["    graph_overrides:" in files["ap_world_%s.yaml" % p] for p in (1, 2)], [False, True])


if __name__ == "__main__":
    unittest.main()
