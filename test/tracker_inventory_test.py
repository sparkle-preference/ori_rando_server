"""The inventory behind the site's map and item tracker: items delivered off the map, and mapstones.

The server never grants a multiworld slot item or a slotless Archipelago item (the owner's
client does), so the tracker reads them back from the slot bits and the owner's manifest.

Run from the repo root:  python3 -m unittest test.tracker_inventory_test -v
"""
import contextlib
import unittest

from test.ndb_base import EmulatorTestCase, NdbTestCase

GID = 778001
BASH, WALL_JUMP, KEYSTONE, MAPSTONE = ("SK", 0), ("SK", 3), ("KS", 1), ("MS", 1)


def spot(i, *stuff, **owners):
    """The i'th location, holding one (code, id) per world; owners={"1": "2"} hands world 1's to world 2."""
    from seedbuilder.seedparams import Placement, Stuff
    from util import coords_in_order
    return Placement(location=str(coords_in_order[i]), zone="Glades", stuff=[
        Stuff(code=code, id=id, player=str(w), owner=owners.get(str(w))) for w, (code, id) in enumerate(stuff, 1)])


def manifest(world, slot, finder, code, id):
    from seedbuilder.seedparams import Placement, Stuff
    return Placement(location=str(-(slot + 2)), zone="Glades",
                     stuff=[Stuff(code="MW", id="%s,,%s,%s" % (finder, code, id), player=str(world))])


def params_of(*placements):
    from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
    return SeedGenParams(seed="x", players=2, placements=list(placements), str_paths=["casual-core"],
                         sync=MultiplayerOptions(str_mode="Multiworld", enabled=True, cloned=False))


# world 1 holds world 2's Bash in slot 17; world 2 holds its own Wall Jump
CROSSED = (spot(0, ("MW", "2,17,SK,0"), ("EX", "15")), manifest(2, 17, 1, "SK", "0"),
           spot(1, ("EX", "15"), ("SK", "3")))


class InventoryCase(NdbTestCase):

    def world(self, pid, found=(), slots=(), extras=None):
        """Player `pid` holding the pickups at the `found` spots, the given slots and slotless items."""
        from models import Player
        p = Player(id="%s.%s" % (GID, pid), skills=0, events=0, teleporters=0, bonuses={}, hints={})
        p.have_bflds = [sum(1 << i % 32 for i in found if i // 32 == word) for word in range(8)]
        p.seen_bflds = list(p.have_bflds)
        for slot in slots:
            p.mark_slot(slot, delay_put=True)
        p.extra_items = extras
        return p

    def inventories(self, placements, players, shared=(), unshared=True):
        from models import Game
        game = Game(id=GID, str_mode="Multiworld", str_shared=list(shared))
        params = params_of(*placements)
        game.fetch_params = lambda: params
        return game.get_inventories(players, unshared, True)


class DeliveredInventoryTestCase(InventoryCase):

    def test_a_found_slot_counts_for_its_owner(self):
        inv = self.inventories(CROSSED, [self.world(1, found=[0]), self.world(2, found=[1], slots=[17])])
        self.assertEqual(inv["unshared"], {1: {}, 2: {WALL_JUMP: 1, BASH: 1}})

    def test_an_unfound_slot_counts_for_nobody(self):
        inv = self.inventories(CROSSED, [self.world(1), self.world(2, found=[1])])
        self.assertEqual(inv["unshared"], {1: {}, 2: {WALL_JUMP: 1}})

    def test_a_slot_is_read_from_its_owners_own_manifest(self):
        # both worlds have a slot 0, holding different things
        placements = [manifest(1, 0, 2, "SK", "0"), manifest(2, 0, 1, "KS", "1"), manifest(2, 1, 1, "KS", "1")]
        inv = self.inventories(placements, [self.world(1), self.world(2, slots=[0, 1])])
        self.assertEqual(inv["unshared"], {1: {}, 2: {KEYSTONE: 2}})

    def test_a_plando_item_placed_in_another_world_counts_for_its_owner(self):
        # no stored manifest line: the seed's rows make one up for slot 0
        placements = [spot(0, ("SK", "0"), ("EX", "15"), **{"1": "2"})]
        inv = self.inventories(placements, [self.world(1, found=[0]), self.world(2, slots=[0])])
        self.assertEqual(inv["unshared"], {1: {}, 2: {BASH: 1}})

    def test_a_tree_holding_another_worlds_item_is_still_the_finders_tree(self):
        from models import trees_by_coords
        from util import coords_in_order
        coord, tree = next(iter(trees_by_coords.items()))
        at = coords_in_order.index(coord)
        placements = [spot(at, ("SK", "0"), ("EX", "15"), **{"1": "2"})]
        inv = self.inventories(placements, [self.world(1, found=[at]), self.world(2)])
        self.assertEqual(inv["unshared"], {1: {(tree.code, tree.id): 1}, 2: {}})

    def test_another_worlds_plando_item_is_not_shared_by_its_finder(self):
        placements = [spot(0, ("SK", "0"), ("EX", "15"), **{"1": "2"})]
        inv = self.inventories(placements, [self.world(1, found=[0]), self.world(2)], shared=["Skills"])
        self.assertEqual(inv, {(1, 2): {}, "unshared": {1: {}, 2: {}}})

    def test_a_delivered_item_is_its_owners_alone_in_a_game_that_shares_it(self):
        players = [self.world(1, found=[0]), self.world(2, found=[1], slots=[17])]
        inv = self.inventories(CROSSED, players, shared=["Skills"])
        self.assertEqual(inv, {(1, 2): {WALL_JUMP: 1}, "unshared": {1: {}, 2: {BASH: 1}}})

    def test_the_shared_inventory_alone_never_reads_slots(self):
        # the sanity check grants from this read
        players = [self.world(1, found=[0]), self.world(2, found=[1], slots=[17])]
        inv = self.inventories(CROSSED, players, shared=["Skills"], unshared=False)
        self.assertEqual(inv, {(1, 2): {WALL_JUMP: 1}})

    def test_slotless_archipelago_items_count(self):
        extras = [[0, "SK", "0"], [3, "KS", "1"], [4, "EX", "50"], [7, "TW", "Warp to Ginso Escape,510,910,GinsoEscape"]]
        inv = self.inventories([], [self.world(1, extras=extras), self.world(2)])
        self.assertEqual(inv["unshared"], {1: {BASH: 1, KEYSTONE: 1}, 2: {}})

    def test_a_manifest_line_without_its_four_fields_is_skipped(self):
        placements = [manifest(2, 0, 1, "SK", "0"), manifest(2, 1, 1, "KS", "1")]
        placements[0].stuff[0].id = "1,Bash"
        inv = self.inventories(placements, [self.world(1), self.world(2, slots=[0, 1])])
        self.assertEqual(inv["unshared"][2], {KEYSTONE: 1})


class MapstoneInventoryTestCase(InventoryCase):

    def test_a_mapstone_counts_found_delivered_or_inside_a_multipickup(self):
        placements = [spot(0, ("MS", "1"), ("EX", "15")), spot(1, ("MU", "MS/1/EX/15/MS/1"), ("EX", "15")),
                      manifest(1, 3, 2, "MS", "1")]
        inv = self.inventories(placements, [self.world(1, found=[0, 1], slots=[3]), self.world(2, found=[0, 1])])
        self.assertEqual(inv["unshared"], {1: {MAPSTONE: 4}, 2: {}})


class AltarTableTestCase(unittest.TestCase):

    def test_every_zone_a_turn_in_can_name_is_one_of_the_nine_pedestals(self):
        import models
        from util import get_areas
        named = {models.pbc[coords].area for coords in models.map_coords_by_zone.values()}
        self.assertEqual(named, {area for area in get_areas()["locs"] if area.endswith("Map")})
        self.assertEqual(len(named), len(models.MAP_TURN_INS))


class _OuterContext(object):
    """Hands the request middleware the context the test is already inside."""

    def context(self):
        return contextlib.nullcontext()


class RoutesCase(EmulatorTestCase):
    """A real two-world game on the emulator, and the tracker's two polls."""
    MODES = "casual-core"

    def placements(self):
        raise NotImplementedError

    def setUp(self):
        super(RoutesCase, self).setUp()
        import main
        import models
        from cache import Cache
        from models import Game, User
        self.addCleanup(setattr, User, "get", User.__dict__["get"])
        User.get = staticmethod(lambda: None)
        self.addCleanup(setattr, models, "client", models.client)
        models.client = _OuterContext()
        self.addCleanup(setattr, main.app, "secret_key", main.app.secret_key)
        main.app.secret_key = main.app.secret_key or "inventory-test"
        self.client = main.app.test_client()
        Cache.remove_game(GID)
        params = params_of(*self.placements())
        params.put()
        self.game = Game(id=GID, params=params.key, players=[], str_mode="Multiworld", str_shared=[],
                         has_history=True)
        self.game.put()
        for pid in (1, 2):
            self.game.player(pid)

    def reach(self, pid):
        r = self.client.get("/tracker/game/%s/fetch/update" % GID, query_string={"modes": self.MODES})
        self.assertEqual(r.status_code, 200)
        return set(r.get_json()["players"][str(pid)]["reachable"])

    def items(self, pid):
        r = self.client.get("/tracker/game/%s/fetch/items/%s" % (GID, pid))
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def skills(self, pid):
        return self.items(pid)["skills"]


class DeliveredRoutesTestCase(RoutesCase):
    """Before and after world 1 finds world 2's Wall Jump."""

    def placements(self):
        return [spot(0, ("MW", "2,0,SK,3"), ("EX", "15")), manifest(2, 0, 1, "SK", "3")]

    def find(self):
        from models import Game
        from pickups import Pickup
        from util import coords_in_order
        status = Game.with_id(GID).found_pickup(1, Pickup.n("MW", "2,0,SK,3", 2), coords_in_order[0], False, False, "Glades")
        self.assertEqual(status, 200)

    def test_the_owners_map_gains_what_the_item_opens(self):
        before = {pid: self.reach(pid) for pid in (1, 2)}
        self.find()
        self.assertEqual(self.reach(1), before[1])
        self.assertGreater(self.reach(2), before[2])

    def test_the_owners_item_tracker_shows_it(self):
        self.assertEqual([self.skills(1), self.skills(2)], [[], []])
        self.find()
        self.assertEqual([self.skills(1), self.skills(2)], [[], ["Wall Jump"]])


class MapstoneRoutesTestCase(RoutesCase):
    """The Glades pedestal on world 1's map: past the first door, and it wants a mapstone."""
    MODES = "casual-core OPEN_WORLD"
    TEN_STONES = "/".join(10 * ["MS/1"])

    def placements(self):
        return [spot(0, ("MS", "1"), ("EX", "15")), spot(1, ("MS", "1"), ("EX", "15")),
                spot(2, ("MU", self.TEN_STONES), ("EX", "15")), manifest(2, 0, 1, "EX", "15")]

    def setUp(self):
        super(MapstoneRoutesTestCase, self).setUp()
        from util import coords_in_order
        self.stones = coords_in_order[:3]
        self.held = []

    def tick(self, *coords):
        """A tick from world 1 with these coords added to what it has."""
        import netcode
        from util import coords_in_order
        self.held += coords
        words = [0] * 8
        for i in map(coords_in_order.index, self.held):
            words[i // 32] |= 1 << i % 32
        payload = {"%s_%s" % (kind, w): str(bits) for kind in ("have", "seen") for w, bits in enumerate(words)}
        self.assertEqual(netcode.tick(GID, 1, dict(payload, x="0", y="0"))[0], 200)

    def report(self, coords, code, id, zone="sunkenGlades"):
        import netcode
        self.assertEqual(netcode.found_pickup(GID, 1, coords, code, id, {"zone": zone})[0], 200)

    def pick_up(self, coords, code, id, zone="sunkenGlades"):
        """World 1's report of a pickup, a poll of both pages, then the tick that says it has it."""
        self.report(coords, code, id, zone)
        self.reach(1)
        self.items(1)
        self.tick(coords)

    def test_the_pedestal_is_in_logic_from_a_found_stone_to_its_turn_in(self):
        self.assertNotIn("GladesMap", self.reach(1))
        self.pick_up(self.stones[0], "MS", "1")
        self.assertIn("GladesMap", self.reach(1))
        self.pick_up(24, "EX", "15")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_a_second_stone_keeps_it_in_logic_until_the_second_turn_in(self):
        self.tick(self.stones[0], self.stones[1])
        self.pick_up(24, "EX", "15", zone="hollowGrove")
        self.assertIn("GladesMap", self.reach(1))
        self.pick_up(28, "EX", "15", zone="moonGrotto")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_a_turn_in_at_it_takes_it_out_of_logic_with_stones_to_spare(self):
        self.tick(self.stones[2])
        self.pick_up(24, "EX", "15", zone="hollowGrove")
        self.assertIn("GladesMap", self.reach(1))
        self.pick_up(28, "EX", "15")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_a_turn_in_past_the_first_history_chunk_still_takes_it_out(self):
        from models import HIST_CHUNK_SIZE, Game
        from pickups import Pickup
        from util import coords_in_order
        game = Game.with_id(GID)
        finder = game.player(1)
        for coords in coords_in_order[3:3 + HIST_CHUNK_SIZE]:
            game.record_history(finder, Pickup.n("EX", "15"), coords, False, "sunkenGlades")
        self.tick(self.stones[2])
        self.pick_up(24, "EX", "15")
        self.assertNotIn("GladesMap", self.reach(1))

    def lines(self, coords):
        from models import Game
        return [hl for hl in Game.with_id(GID).history([1]) if hl.coords == coords]

    def test_an_own_turn_in_reported_after_its_tick_still_takes_it_out(self):
        self.tick(self.stones[2], 24)
        self.assertIn("GladesMap", self.reach(1))
        self.report(24, "EX", "15")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_a_report_after_its_tick_is_filed_once(self):
        self.tick(self.stones[0])
        for _ in range(2):
            self.report(self.stones[0], "MS", "1")
        self.assertEqual(len(self.lines(self.stones[0])), 1)

    def test_a_resent_report_is_not_filed_again(self):
        self.report(self.stones[0], "MS", "1")
        self.tick(self.stones[0])
        self.report(self.stones[0], "MS", "1")
        self.assertEqual(len(self.lines(self.stones[0])), 1)

    def test_a_cross_world_turn_in_reported_after_its_tick_still_takes_it_out(self):
        self.tick(self.stones[2], 24)
        self.assertIn("GladesMap", self.reach(1))
        self.report(24, "MW", "2,0,EX,15")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_a_fresh_save_answers_for_its_own_turn_ins_only(self):
        self.tick(self.stones[2])
        self.pick_up(24, "EX", "15", zone="hollowGrove")
        self.pick_up(28, "EX", "15")
        self.assertNotIn("GladesMap", self.reach(1))
        self.held = [self.stones[2]]
        self.pick_up(24, "EX", "15", zone="hollowGrove")
        self.assertIn("GladesMap", self.reach(1))
        self.pick_up(28, "EX", "15", zone="valleyOfTheWind")
        self.assertIn("GladesMap", self.reach(1))

    def test_spare_stones_open_nothing_once_all_nine_are_turned_in(self):
        self.tick(self.stones[2], *range(24, 56, 4))
        self.assertIn("GladesMap", self.reach(1))
        self.pick_up(56, "EX", "15", zone="sorrowPass")
        self.assertNotIn("GladesMap", self.reach(1))

    def test_the_item_tracker_counts_a_turn_in(self):
        self.tick(self.stones[0])
        self.assertEqual(self.items(1)["maps"], 0)
        self.pick_up(24, "EX", "15")
        self.assertEqual(self.items(1)["maps"], 1)
