"""Box lines preplaced from the seedgen form ride the rolled seed as written."""
import unittest
from unittest import mock

from models import SavedSeedParams, Seed
from seedbuilder.seedparams import BoxLine, SeedGenParams

BOX = "BX|item|189,-215,195,-209||SK|2"
KILL = "BX|kill|0,0,1,1"
POOL = {"TP|Grove": [1], "TP|Swamp": [1], "TP|Grotto": [1], "TP|Valley": [1], "TP|Sorrow": [1], "TP|Ginso": [1],
        "TP|Horu": [1], "TP|Forlorn": [1], "HC|1": [12], "EC|1": [15], "AC|1": [33], "RB|0": [3], "RB|1": [3],
        "RB|6": [3], "RB|9": [1], "RB|10": [1], "RB|11": [1], "RB|12": [1], "RB|13": [3], "RB|15": [3]}
BASE = {"seed": "boxes", "paths": ["casual-core"], "itemPool": POOL, "selectedPool": "Custom",
        "fass": [{"loc": "919772", "item": "SK|0"}]}


def roll(**extra):
    with mock.patch.object(SeedGenParams, "put", lambda self: None):
        params = SeedGenParams.from_json(dict(BASE, **extra), store=False)
        assert params.generate(store=False)
    return params


class BoxPreplacementTests(unittest.TestCase):
    def test_box_lines_end_the_seed(self):
        lines = roll(boxes=[{"line": BOX, "world": 1}]).get_seed(1, include_sync=False).splitlines()
        self.assertEqual(lines[-1], BOX)

    def test_boxes_leave_the_placements_alone(self):
        plain = roll().get_seed(1, include_sync=False)
        boxed = roll(boxes=[{"line": BOX, "world": 1}]).get_seed(1, include_sync=False)
        self.assertEqual(plain, "".join(l + "\n" for l in boxed.splitlines() if not l.startswith("BX|")))

    def test_only_box_lines_are_kept(self):
        params = roll(boxes=[{"line": "  " + BOX}, {"line": "919772|SK|0|Glades"}, {"line": BOX, "world": "x"}, "BX|kill|0,0,1,1"])
        self.assertEqual([(b.player, b.line) for b in params.boxes], [("1", BOX)])

    def test_a_world_blob_s_boxes_land_in_that_world(self):
        params = SeedGenParams.from_json(dict(BASE, worldSettings=[{}, {"boxes": [{"line": BOX}]}]), store=False)
        self.assertEqual([(b.player, b.line) for b in params.boxes], [("2", BOX)])

    def test_to_json_hands_boxes_back_for_a_reroll(self):
        params = SeedGenParams.from_json(dict(BASE, boxes=[{"line": BOX, "world": 1}]), store=False)
        params.spoilers = [""]
        self.assertEqual(params.to_json()["boxes"], [{"line": BOX, "world": 1}])

    def test_a_reroll_keeps_every_box_once(self):
        first = SeedGenParams.from_json(dict(BASE, players=2, coopGameMode="Multiworld", tracking=True,
                                             boxes=[{"line": KILL, "world": 2}],
                                             worldSettings=[{}, {"boxes": [{"line": BOX}]}]), store=False)
        first.spoilers = [""]
        again = SeedGenParams.from_json(dict(first.to_json(), seed="again"), store=False)
        self.assertEqual([(b.player, b.line) for b in again.boxes], [("2", KILL), ("2", BOX)])

    def test_a_plando_s_boxes_ride_its_seed_but_not_the_form(self):
        plando = Seed(name="boxed", players=1, flags=["Casual", "Clues"], placements=[],
                      boxes=[BoxLine(player="1", line=BOX)])
        with mock.patch.object(SeedGenParams, "put", lambda self: None):
            params = SeedGenParams.from_plando(plando, tracking=False)
        self.assertNotIn("boxes", params.to_json())
        self.assertEqual(params.get_seed(1).splitlines()[-1], BOX)

    def test_a_line_break_inside_a_box_line_drops_it(self):
        rows = [{"line": BOX + "\n2|SK|3|Glades"}, {"line": KILL + "\r2|SK|3|Glades"}, {"line": BOX + "\r\n"}]
        params = SeedGenParams.from_json(dict(BASE, boxes=rows, worldSettings=[{}, {"boxes": rows[:2]}]), store=False)
        self.assertEqual([(b.player, b.line) for b in params.boxes], [("1", BOX)])

    def test_a_preset_keeps_its_world_s_boxes_without_the_world(self):
        out = SavedSeedParams.settings_from({"boxes": [{"line": BOX, "world": 1}, {"line": "BX|kill|0,0,1,1", "world": 2}]}, 2)
        self.assertEqual(out["boxes"], [{"line": "BX|kill|0,0,1,1"}])


if __name__ == "__main__":
    unittest.main()
