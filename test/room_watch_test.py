import unittest
from types import SimpleNamespace
from unittest import mock

from archipelago import room_watch as rw
from seedbuilder.seedparams import spawn_view

ID = {i["name"]: k for k, i in rw.ITEMS.items()}
LOC = {l["name"]: k for k, l in rw.LOCS.items()}
WALL_JUMP, DASH, CLIMB, KEYSTONE = ID["Wall Jump"], ID["Dash"], ID["Climb"], ID["Keystone"]
ROOM, TRACKER = "R" * 22, "T" * 22
LOGIC = {"spawn": "Glades", "modes": ["casual-core"], "tiers": None, "checks": frozenset(rw.ZONE),
         "start": [], "entrances": None, "rolls": None, "floors": False}


class FakeKey(object):
    def id(self):
        return 77


class FakeGame(object):
    key = FakeKey()

    def visible_players(self):
        return []


class FakeLink(object):
    room = ROOM
    slot_names = ["Ori1"]


class TestRoomLink(unittest.TestCase):
    def test_room_links(self):
        for text in ("https://archipelago.gg/room/%s" % ROOM, "archipelago.gg/room/%s/" % ROOM,
                     " http://www.archipelago.gg/room/%s?x=1 " % ROOM):
            self.assertEqual(rw.room_from_link(text), ROOM, text)
        for text in ("archipelago.gg", "https://archipelago.gg/tracker/%s" % ROOM,
                     "https://evil.example/archipelago.gg/room/%s" % ROOM, "archipelago.gg/room/short", None):
            self.assertIsNone(rw.room_from_link(text), text)


class TestWorldLogic(unittest.TestCase):
    """What a world's walk starts from."""
    def logic(self, world, spawn, spawns=()):
        view = SimpleNamespace(variations=[], logic_paths=[], key_mode=None)
        params = SimpleNamespace(key=None, spawn=spawn, spawns=list(spawns), world_params=lambda w: view,
                                 get_seed_data=lambda w: [],
                                 ap_config=lambda w: {"reserved_locations": [], "local_progression": {}})
        params.spawn_for = lambda w: spawn_view(params, w)
        rw._logic.clear()
        self.addCleanup(rw._logic.clear)
        with mock.patch.object(rw, "keystone_tier_map", return_value=None):
            return rw.world_logic(params, world)

    def test_each_world_starts_where_its_seed_does(self):
        self.assertEqual(self.logic(2, "Random", ["Glades", "Grotto"])["spawn"], "Grotto")

    def test_one_start_for_everyone(self):
        self.assertEqual(self.logic(2, "Swamp")["spawn"], "Swamp")

    def test_the_final_escape_is_in_logic_once_its_door_is_reached(self):
        for areas, found in ((["HoruEscapeInnerDoor"], {"FinalEscape"}), (["HoruTeleporter"], set())):
            with mock.patch.object(rw.Map, "get_reachable_areas", return_value=areas):
                self.assertEqual(rw._reach(LOGIC, [], None), found)

    def test_an_unknown_start_has_no_walk(self):
        self.assertIsNone(self.logic(1, "Random"))


class TestReport(unittest.TestCase):
    def setUp(self):
        for cache in (rw._rooms, rw._trackers, rw._logic):
            cache.clear()
        self.items, self.checked, self.status = [], [], 10
        self.players = [["Ori1", "Ori DE Rando"], ["Link", "Zelda"]]
        get = mock.patch.object(rw, "_get", side_effect=self.fake_get)
        get.start()
        self.addCleanup(get.stop)
        self.logic = dict(LOGIC)
        logic = mock.patch.object(rw, "world_logic", side_effect=lambda params, world: self.logic)
        logic.start()
        self.addCleanup(logic.stop)

    def fake_get(self, path):
        if path == "room_status/" + ROOM:
            return {"tracker": TRACKER, "players": self.players, "last_port": 38281}
        self.assertEqual(path, "tracker/" + TRACKER)
        return {"player_items_received": [{"player": 1, "team": 0, "items": [[i, 0, f, 0] for i, f in self.items]}],
                "player_checks_done": [{"player": 1, "team": 0, "locations": self.checked}],
                "player_status": [{"player": 1, "team": 0, "status": self.status}]}

    def report(self, seen):
        rw._trackers.clear()
        return rw.report(FakeGame(), None, FakeLink(), 1, seen)

    def test_first_poll_says_what_is_in_logic_without_alerts(self):
        self.items = [(WALL_JUMP, 2)]
        rep = self.report(None)
        self.assertEqual((rep["received"], rep["alerts"]), (1, []))
        self.assertIn("DashAreaAbilityCell", dict(rep["in_logic"])["Blackroot"])

    def test_item_from_another_slot_alerts_with_what_it_opens(self):
        self.items = [(DASH, 2), (WALL_JUMP, 2)]
        rep = self.report(1)
        self.assertEqual(len(rep["alerts"]), 1)
        alert = rep["alerts"][0]
        self.assertEqual(alert["items"], [["Wall Jump", "Link"]])
        self.assertIn("DashAreaAbilityCell", dict(alert["opens"])["Blackroot"])

    def test_own_finds_never_alert(self):
        self.items = [(WALL_JUMP, 1)]
        self.assertEqual(self.report(0)["alerts"], [])

    def test_item_that_opens_nothing_is_quiet(self):
        self.items = [(DASH, 2)]
        rep = self.report(0)
        self.assertEqual(rep["alerts"], [])

    def test_checked_locations_do_not_count(self):
        self.items = [(WALL_JUMP, 2)]
        first = dict(self.report(0)["alerts"][0]["opens"])
        self.checked = [LOC[n] for ns in first.values() for n in ns]
        self.assertEqual(self.report(0)["alerts"], [])

    def test_each_item_is_credited_on_top_of_the_ones_before(self):
        self.items = [(WALL_JUMP, 2), (CLIMB, 2)]
        rep = self.report(0)
        # Climb reaches nothing Wall Jump hadn't
        self.assertEqual([a["items"] for a in rep["alerts"]], [[["Wall Jump", "Link"]]])

    def test_a_burst_shares_one_alert(self):
        self.items = [(DASH, 2)] * rw.BURST + [(WALL_JUMP, 2)]
        rep = self.report(0)
        self.assertEqual(len(rep["alerts"]), 1)
        self.assertEqual(len(rep["alerts"][0]["items"]), rw.BURST + 1)

    def test_seen_past_the_list_alerts_nothing(self):
        self.items = [(WALL_JUMP, 2)]
        rep = self.report(5)
        self.assertEqual((rep["received"], rep["alerts"]), (1, []))

    def test_goal(self):
        self.status = rw.GOAL_DONE
        self.assertTrue(self.report(0)["goal"])

    def test_without_logic_alerts_by_kind(self):
        self.logic = None
        self.items = [(DASH, 2), (ID["Ability Cell"], 2), (KEYSTONE, 0)]
        rep = self.report(0)
        self.assertFalse(rep["logic"])
        self.assertEqual([a["items"] for a in rep["alerts"]], [[["Dash", "Link"]], [["Keystone", "the server"]]])

    def test_slot_missing_from_room(self):
        self.players = [["Someone", "Zelda"]]
        with self.assertRaises(rw.RoomError):
            self.report(0)


if __name__ == "__main__":
    unittest.main()
