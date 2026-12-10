"""Unit tests for the netcode/cache rework (2026-07).

Self-contained: no datastore emulator, no memcached, no Flask app. Model logic
runs in an in-memory ndb context (anonymous credentials, no RPCs) and the
memcached client is replaced with a faithful stub.

Run from the repo root:  python3 -m unittest test.netcode_test -v
"""
import json
import time as time_mod
import unittest
from datetime import datetime, timedelta

from google.cloud import ndb
from google.cloud.ndb.model import _BaseValue

import cache as cache_mod
import models
import util
from test.ndb_base import NdbTestCase
from enums import MultiplayerGameType
from models import BingoCard, BingoCardProgress, Game, HistoryLine, Player
from pickups import Pickup


class FakeMemcache(object):
    """In-memory stand-in for a pymemcache client.

    Faithful where it matters: add() can only report an existing-key failure
    when called with noreply=False. This mirrors real pymemcache, where the
    default noreply makes add() return True unconditionally -- the bug that
    silently disabled san_check's rate limiting for years. If someone removes
    noreply=False from the gate calls, the gate tests below fail.
    """

    def __init__(self):
        self.d = {}
        self.versions = {}

    def get(self, key):
        return self.d.get(key)

    def gets(self, key):
        return (self.d[key], self.versions.get(key, 0)) if key in self.d else (None, None)

    def set(self, key, value, expire=0, noreply=None):
        self.d[key] = value
        self.versions[key] = self.versions.get(key, 0) + 1
        return True

    def cas(self, key, value, cas, expire=0, noreply=False):
        if key not in self.d:
            return None
        if self.versions.get(key, 0) != cas:
            return False
        return self.set(key, value)

    def add(self, key, value, expire=0, noreply=None):
        exists = key in self.d
        if not exists:
            self.set(key, value)
        if noreply is False:
            return not exists
        return True  # with noreply, pymemcache cannot report failure

    def delete(self, key, noreply=None):
        self.d.pop(key, None)

    def get_many(self, keys):
        return {k: self.d[k] for k in keys if k in self.d}

    def delete_multi(self, keys, noreply=None):
        for k in keys:
            self.d.pop(k, None)


def fake_memcached_cache():
    mc = cache_mod.MemcachedCache.__new__(cache_mod.MemcachedCache)
    mc.memcache = FakeMemcache()
    mc._registered = {}
    return mc


class TestBfieldChecksum(unittest.TestCase):
    def test_stable_and_type_agnostic(self):
        a = util.bfield_checksum(str(x) for x in [1, 2, 3])
        b = util.bfield_checksum([1, 2, 3])
        self.assertEqual(a, b)
        self.assertEqual(util.bfield_checksum([0] * 8), util.bfield_checksum(["0"] * 8))

    def test_sensitive(self):
        base = util.bfield_checksum([1, 2, 3])
        self.assertNotEqual(base, util.bfield_checksum([1, 2, 4]))
        self.assertNotEqual(base, util.bfield_checksum([3, 2, 1]))


class TestJsonDefault(unittest.TestCase):
    def test_unwraps_base_values(self):
        board = {"progress": {"1": {"completed": _BaseValue(False),
                                    "count": _BaseValue(3),
                                    "subgoals": [_BaseValue("a")]}}}
        out = json.loads(json.dumps(board, default=util.json_default))
        self.assertEqual(out["progress"]["1"],
                         {"completed": False, "count": 3, "subgoals": ["a"]})

    def test_coerces_unknown_to_str(self):
        class Weird(object):
            def __str__(self):
                return "weird"
        self.assertEqual(json.dumps({"x": Weird()}, default=util.json_default),
                         '{"x": "weird"}')


class TestSplitCache(unittest.TestCase):
    def setUp(self):
        self.mc = fake_memcached_cache()

    def test_split_layout_round_trips(self):
        mc = self.mc
        mc.set_pos(7, 1, 10, 20)
        mc.set_pos(7, 2, 30, 40)
        self.assertEqual(mc.get_pos(7), {1: (10, 20), 2: (30, 40)})
        self.assertIn("7.1.pos", mc.memcache.d)
        # merge semantics: subset writes don't clobber other players
        mc.set_have(7, {1: [100, 2]})
        mc.set_have(7, {2: [200, 2]})
        self.assertEqual(mc.get_have(7), {1: [100, 2], 2: [200, 2]})
        mc.set_reachable(7, {1: {"m": ["a"]}})
        mc.set_reachable(7, {2: {"m": ["b"]}})
        self.assertEqual(mc.get_reachable(7), {1: {"m": ["a"]}, 2: {"m": ["b"]}})
        mc.clear_reach(7, 1)
        self.assertEqual(mc.get_reachable(7)[1], {})
        self.assertEqual(sorted(mc._pids(7)), [1, 2])

    def test_the_fake_cannot_accept_what_pymemcache_rejects(self):
        """FakeMemcache stands in for pymemcache's PooledClient. If it accepts a
        parameter the real client does not, cache.py can call something that
        only works in tests -- which is how remove_game shipped a key_prefix
        argument pymemcache has never had."""
        import inspect
        from pymemcache.client.base import PooledClient
        for name in ("get", "gets", "set", "cas", "add", "delete", "get_many", "delete_multi"):
            fake = set(inspect.signature(getattr(FakeMemcache, name)).parameters)
            real = set(inspect.signature(getattr(PooledClient, name)).parameters)
            self.assertLessEqual(fake, real,
                                 "FakeMemcache.%s accepts %s, which PooledClient does not"
                                 % (name, sorted(fake - real)))

    def test_registration_is_read_once_until_the_game_is_removed(self):
        mc = self.mc
        reads = []
        real_gets = mc.memcache.gets
        mc.memcache.gets = lambda key: reads.append(key) or real_gets(key)
        mc.set_pos(7, 1, 10, 20)
        mc.set_pos(7, 1, 11, 21)
        mc.set_have(7, {1: [100]})
        self.assertEqual(reads.count("7.pids"), 1)
        mc.remove_game(7)
        mc.set_pos(7, 1, 12, 22)
        self.assertEqual(mc._pids(7), [1], "a removed game never re-registered its player")

    def test_players_registering_at_once_all_land(self):
        mc = self.mc
        real_gets = mc.memcache.gets

        def beaten(key):
            got = real_gets(key)
            mc.memcache.gets = real_gets
            mc.memcache.set(key, [2])  # player 2 lands between this read and its write
            return got
        mc.memcache.gets = beaten
        mc.set_pos(7, 1, 10, 20)
        self.assertEqual(sorted(mc._pids(7)), [1, 2])
        mc.memcache.gets = beaten
        mc.set_pos(7, 3, 10, 20)
        self.assertEqual(sorted(mc._pids(7)), [2, 3], "the swap overwrote a write it never saw")

    def test_a_registration_that_never_lands_is_not_remembered(self):
        mc = self.mc
        mc.memcache.add = lambda **kw: False
        mc.set_pos(7, 1, 10, 20)
        self.assertEqual(mc._registered, {})

    def test_the_tick_cache_is_one_read(self):
        mc = self.mc
        mc.set_seen_checksum((7, 1), 55)
        mc.set_output((7, 1), "0,0,0,,")
        trips = []
        real_many = mc.memcache.get_many
        mc.memcache.get_many = lambda keys: trips.append(keys) or real_many(keys)
        mc.memcache.get = lambda key: self.fail("a second trip for %s" % key)
        self.assertEqual(mc.get_tick_cache((7, 1)), (55, "0,0,0,,"))
        self.assertEqual(len(trips), 1)
        self.assertEqual(mc.get_tick_cache((7, 2)), (None, None))

    def test_split_remove_game_cleans_per_player_keys(self):
        mc = self.mc
        mc.set_pos(7, 1, 10, 20)
        mc.set_have(7, {1: [100]})
        mc.remove_game(7)
        self.assertEqual(mc.get_pos(7), {})
        self.assertEqual(mc.get_have(7), {})
        self.assertEqual(mc._pids(7), [])
        leftovers = [k for k in mc.memcache.d if k.startswith("7.")]
        self.assertEqual(leftovers, [])

    def test_gates_require_noreply_false(self):
        # if san_check/second_strike stop passing noreply=False, FakeMemcache
        # reverts to pymemcache's lying default and these assertions fail
        mc = self.mc
        self.assertTrue(mc.san_check(99))
        self.assertFalse(mc.san_check(99))
        self.assertFalse(mc.second_strike(99))
        self.assertTrue(mc.second_strike(99))


class TestDevCache(unittest.TestCase):
    def test_ttl_and_add(self):
        c = cache_mod.TLRUCacheWithCustomExpiry(64, timer=time_mod.monotonic)
        c.set("k", "v", time=0.05)
        self.assertEqual(c.get("k"), "v")
        self.assertTrue(c.add("other", 1, time=10))
        self.assertFalse(c.add("other", 2, time=10))
        time_mod.sleep(0.08)
        self.assertIsNone(c.get("k"))

    def test_python_cache_merge_and_gates(self):
        pc = cache_mod.PythonCache()
        pc.set_have(7, {1: [100]})
        pc.set_have(7, {2: [200]})
        self.assertEqual(pc.get_have(7), {1: [100], 2: [200]})
        pc.set_reachable(7, {1: {"m": ["a"]}})
        pc.set_reachable(7, {2: {"m": ["b"]}})
        self.assertEqual(pc.get_reachable(7), {1: {"m": ["a"]}, 2: {"m": ["b"]}})
        self.assertTrue(pc.san_check(98))
        self.assertFalse(pc.san_check(98))
        self.assertFalse(pc.second_strike(98))
        self.assertTrue(pc.second_strike(98))


class TestGivePickup(NdbTestCase):
    def test_delay_put_semantics(self):
        p = Player(id="9.1", skills=0, events=0, teleporters=0, bonuses={}, hints={})
        sk = Pickup.n("SK", "50")
        ev = Pickup.n("EV", "0")
        rb = Pickup.n("RB", "17")  # stacking bonus
        for pk in [sk, ev, rb, rb]:
            p.give_pickup(pk, delay_put=True)
        self.assertTrue(p.has_pickup(sk))
        self.assertTrue(p.has_pickup(ev))
        self.assertEqual(p.bonuses["17"], 2)
        p.give_pickup(rb, remove=True, delay_put=True)
        self.assertEqual(p.bonuses["17"], 1)
        p.give_pickup(sk, coords=555, finder=2, delay_put=True)
        self.assertEqual(p.hints["555"], 2)


class TestHistoryMerge(NdbTestCase):
    """history() merges every storage layout unconditionally — old games hold
    lines in any of the three."""

    def _game(self):
        t0 = datetime(2026, 7, 20, 12, 0, 0)
        legacy = HistoryLine(pickup_code="SK", pickup_id="5", coords=100, player=2, timestamp=t0)
        p1 = Player(id="9.1", history=[
            HistoryLine(pickup_code="EX", pickup_id="4", coords=200, player=None,
                        timestamp=t0 + timedelta(seconds=30)),
            HistoryLine(pickup_code="EC", pickup_id="1", coords=300, player=1,
                        timestamp=t0 + timedelta(seconds=10)),
        ])
        g = Game(id="9")
        g.hls = [legacy]
        g.get_players = lambda: [p1]
        return g

    def test_merged_ordering_backfill_filtering(self):
        g = self._game()
        h = g.history()
        self.assertEqual([x.coords for x in h], [100, 300, 200])  # timestamp order
        self.assertEqual(h[2].player, 1)  # backfilled from owning player
        self.assertEqual(len(g.history([1])), 2)
        self.assertEqual([x.coords for x in g.history([2])], [100])

    def test_duplicate_lines_across_layouts_collapse(self):
        # guards the one unsafe merge shape: the pre-2018 read-time migration
        # copied Player.history into Game.hls without clearing the source
        g = self._game()
        g.hls = list(g.hls) + [HistoryLine(pickup_code="EC", pickup_id="1", coords=300,
                                           player=1, timestamp=datetime(2026, 7, 20, 12, 0, 10))]
        self.assertEqual([x.coords for x in g.history()], [100, 300, 200])


class TestBingoDebounce(NdbTestCase):
    """BingoCard.update: gains instant; losses staged then confirmed by the
    same player; teammates can't fast-track; meta squares bypass everything."""

    def _setup(self, goal_type="int", target=3, completed_by=None, meta=False,
               goal_method=None, subgoals=None):
        card = BingoCard(name="TestGoal", goal_type=goal_type, target=target,
                         square=0, meta=meta, goal_method=goal_method,
                         subgoals=subgoals or [])
        card.completed_by = completed_by if completed_by is not None else []
        p1 = Player(id="9.1", bingo_prog=[BingoCardProgress(square=0)])
        p2 = Player(id="9.2", bingo_prog=[BingoCardProgress(square=0)])
        return card, p1, p2

    def test_gain_is_immediate(self):
        card, p1, p2 = self._setup()
        ev = card.update({"value": 5}, p1, [], p1.key)
        self.assertIsNotNone(ev)
        self.assertFalse(ev.loss)

    def test_loss_staged_then_confirmed_by_same_player(self):
        card, p1, p2 = self._setup(completed_by=[1])
        p1.bingo_prog[0].completed = True
        p1.bingo_prog[0].count = 3
        # regression arrives: staged, not applied
        ev = card.update({"value": 1}, p1, [], p1.key)
        self.assertIsNone(ev)
        self.assertTrue(p1.bingo_prog[0].pending_loss)
        # second consecutive regressed update: loss applies
        ev = card.update({"value": 1}, p1, [], p1.key)
        self.assertIsNotNone(ev)
        self.assertTrue(ev.loss)
        self.assertFalse(p1.bingo_prog[0].pending_loss)

    def test_restore_before_confirm_self_heals_silently(self):
        card, p1, p2 = self._setup(completed_by=[1])
        p1.bingo_prog[0].completed = True
        p1.bingo_prog[0].count = 3
        self.assertIsNone(card.update({"value": 1}, p1, [], p1.key))  # staged
        ev = card.update({"value": 4}, p1, [], p1.key)  # stale post superseded
        self.assertIsNone(ev)  # no gain event: square never visibly lost
        self.assertFalse(p1.bingo_prog[0].pending_loss)

    def test_teammate_cannot_stage_someone_elses_loss(self):
        card, p1, p2 = self._setup(completed_by=[1])
        # p1 completed it once, but p1's stored progress has already regressed
        p1.bingo_prog[0].completed = False
        p1.bingo_prog[0].count = 1
        # p2 (never completed it) posts: sees team regression but must not stage
        ev = card.update({"value": 1}, p2, [p1], p1.key)
        self.assertIsNone(ev)
        self.assertFalse(p2.bingo_prog[0].pending_loss)

    def test_teammate_progress_keeps_square_completed(self):
        card, p1, p2 = self._setup(completed_by=[1])
        p1.bingo_prog[0].completed = True
        p1.bingo_prog[0].count = 3
        # p2 posts an incomplete state; team stays complete via p1 -> no event
        ev = card.update({"value": 0}, p2, [p1], p1.key)
        self.assertIsNone(ev)

    def test_meta_bypasses_debounce_both_directions(self):
        card, p1, p2 = self._setup(goal_type="bool", target=None,
                                   completed_by=[1], meta=True)
        p1.bingo_prog[0].completed = True
        ev = card.update({"value": False}, p1, [p2], p1.key)
        self.assertIsNotNone(ev)  # immediate loss, no staging
        self.assertTrue(ev.loss)
        card.completed_by = []
        ev = card.update({"value": True}, p1, [p2], p1.key)
        self.assertIsNotNone(ev)
        self.assertFalse(ev.loss)

    def test_multi_and_union_across_team(self):
        subgoals = [{"name": "A"}, {"name": "B"}]
        card, p1, p2 = self._setup(goal_type="multi", goal_method="and",
                                   target=None, subgoals=subgoals)
        p2.bingo_prog[0].completed_subgoals = ["B"]
        ev = card.update({"total": 1, "value": {"A": {"value": True},
                                                "B": {"value": False}}},
                         p1, [p2], p1.key)
        self.assertIsNotNone(ev)  # union {A} | {B} completes the "and"
        self.assertFalse(ev.loss)


class TestMultiworldFoundPickup(NdbTestCase):
    """Game.found_pickup in MULTIWORLD mode: an MW find flips the owner's
    slot bit and busts their tick cache; own-world finds are server-passive.
    Shared categories (mw shared singletons, 2026-07-23) fan out to every
    player; MW pickups, TW warps and EV5 never do."""

    def setUp(self):
        super(TestMultiworldFoundPickup, self).setUp()
        self._txn = Player.mark_slot_txn
        self._btxn = Player.mark_slots_txn
        self._pbtxn = Player.transaction_pickup_batch
        self._chunked = Player.append_hl_chunked_txn
        self._stxn = Player.signal_send_txn
        self._ctxn = Player.claim_shared_released_txn
        self._utxn = Player.unclaim_shared_released_txn
        self._hist = Game.mark_history_txn
        Game.mark_history_txn = staticmethod(lambda key: None)

    def tearDown(self):
        Player.mark_slot_txn = self._txn
        Player.mark_slots_txn = self._btxn
        Player.transaction_pickup_batch = self._pbtxn
        Player.append_hl_chunked_txn = self._chunked
        Player.signal_send_txn = self._stxn
        Player.claim_shared_released_txn = self._ctxn
        Player.unclaim_shared_released_txn = self._utxn
        Game.mark_history_txn = self._hist
        super(TestMultiworldFoundPickup, self).tearDown()

    def _game(self, shared=None, extra_pids=()):
        finder = Player(id="77.1", skills=0, events=0, teleporters=0, bonuses={}, hints={})
        owner = Player(id="77.2", skills=0, events=0, teleporters=0, bonuses={}, hints={})
        players = {1: finder, 2: owner}
        for pid in extra_pids:
            players[pid] = Player(id="77.%s" % pid, skills=0, events=0, teleporters=0, bonuses={}, hints={})
        for p in players.values():
            p.put = lambda *a, **k: None
        g = Game(id="77", str_mode="Multiworld", str_shared=shared or [])
        g.players = [p.key for p in players.values()]
        g.get_players = lambda: list(players.values())
        g.player = lambda pid, create=True, delay_put=False: players[pid]
        g.hist = []
        # bypass the transactional history write
        Player.append_hl_chunked_txn = staticmethod(lambda pkey, hl, once=False: g.hist.append(hl) or True)
        by_key = {p.key: p for p in players.values()}
        Player.mark_slot_txn = staticmethod(lambda pkey, slot: by_key[pkey].mark_slot(slot))
        Player.mark_slots_txn = staticmethod(
            lambda pkey, slots: sum(1 for s in slots if by_key[pkey].mark_slot(s)))
        Player.claim_shared_released_txn = staticmethod(
            lambda pkey, coords: by_key[pkey].claim_shared_released(coords))
        Player.unclaim_shared_released_txn = staticmethod(lambda pkey, coords: setattr(
            by_key[pkey], "shared_released", [c for c in by_key[pkey].shared_released if c not in coords]))
        # release's finish message rides the txn variant now; land it on the
        # in-memory entity so tests can read p.signals
        Player.signal_send_txn = staticmethod(
            lambda pkey, signal: (signal not in by_key[pkey].signals
                                  and (by_key[pkey].signals.append(signal) or True)))
        Player.transaction_pickup_batch = staticmethod(
            lambda pkeys, grants: [by_key[k].give_pickup(g_[0], g_[1], delay_put=True)
                                   for k in pkeys for g_ in grants])
        return g, finder, owner

    def test_mw_find_flips_owner_slot_and_busts_cache(self):
        from cache import Cache
        g, finder, owner = self._game()
        Cache.set_seen_checksum(owner.idpts(), 999)
        pickup = Pickup.n("MW", "2,17,Bash")
        status = g.found_pickup(1, pickup, 555, False, False, "Glades")
        self.assertEqual(status, 200)
        self.assertTrue(owner.slot_check(17))
        self.assertIsNone(Cache.get_seen_checksum(owner.idpts()))
        self.assertEqual(finder.skills, 0)  # the finder gets nothing granted
        self.assertEqual(owner.skills, 0)   # ...and neither does the owner (client-side grant)
        self.assertEqual(len(g.hist), 1)    # but history remembers
        self.assertEqual(g.hist[0].pickup_code, "MW")

    def test_repeat_find_is_idempotent(self):
        from cache import Cache
        g, finder, owner = self._game()
        pickup = Pickup.n("MW", "2,17,Bash")
        g.found_pickup(1, pickup, 555, False, False, "Glades")
        Cache.set_seen_checksum(owner.idpts(), 123)  # owner ticked since
        g.found_pickup(1, pickup, 555, False, False, "Glades")
        self.assertTrue(owner.slot_check(17))
        # no re-flip: the owner's rearmed cache survives the duplicate
        self.assertEqual(Cache.get_seen_checksum(owner.idpts()), 123)

    def test_a_find_or_release_clears_the_owners_map_and_item_caches(self):
        from cache import Cache
        g, finder, owner = self._game()
        for deliver in (lambda: g.found_pickup(1, Pickup.n("MW", "2,17,Bash"), 555, False, False, "Glades"),
                        lambda: g.mw_release(1, params=self._FakeParams())):
            Cache.set_reachable(77, {1: {"m": ["a"]}, 2: {"m": ["b"]}})
            Cache.set_items(77, 2, ({"skills": []}, {}))
            deliver()
            self.assertEqual(Cache.get_reachable(77), {1: {"m": ["a"]}, 2: {}})
            self.assertEqual(Cache.get_items(77, 2), ({}, {}))

    def test_own_world_find_is_server_passive(self):
        g, finder, owner = self._game()
        status = g.found_pickup(1, Pickup.n("SK", "0"), 999, False, False, "Glades")
        self.assertEqual(status, 200)
        self.assertEqual(finder.skills, 0)  # no server-side grant in MW
        self.assertEqual(owner.skills, 0)
        self.assertEqual(len(g.hist), 1)

    class _FakeParams(object):
        """Finisher's world holds two of P2's items, one manifest line (P1's
        own slot, must be ignored), and an own-world pickup."""
        def get_seed_data(self, pid):
            assert pid == 1
            return [("100", "MW", "2,3,Keystone", "Glades"),
                    ("200", "MW", "2,7,Bash", "Grove"),
                    ("-2", "MW", "2,,SK,50", "Grotto"),
                    ("300", "SK", "0", "Glades")]

    def test_release_grants_unfound_items_to_owners(self):
        from cache import Cache
        g, finder, owner = self._game()
        owner.mark_slot(3)  # already found earlier: not re-released
        Cache.set_seen_checksum(owner.idpts(), 55)
        released = g.mw_release(1, params=self._FakeParams())
        self.assertEqual(released, 1)  # only slot 7 was new
        self.assertTrue(owner.slot_check(7))
        self.assertIsNone(Cache.get_seen_checksum(owner.idpts()))
        self.assertTrue(any(s.startswith("msg:") for s in owner.signals))
        # releasing again: nothing new, no duplicate signal spam
        again = g.mw_release(1, params=self._FakeParams())
        self.assertEqual(again, 0)
        self.assertEqual(len([s for s in owner.signals if s.startswith("msg:")]), 1)

    class _FakeSharedParams(object):
        """Finisher's world holds one of P2's items and four local lines: an
        unfound shared skill, one already picked up, a shared skill inside a
        multipickup, and a warp (never shared)."""
        def get_seed_data(self, pid):
            return [("200", "MW", "2,7,Bash", "Grove"),
                    ("300", "SK", "12", "Valley"),
                    ("400", "SK", "0", "Glades"),
                    ("500", "MU", "EC/1/SK/4", "Grotto"),
                    ("600", "TW", "Warp to Grove,1,2,Grove", "Grove")]

    def test_release_hands_out_unfound_shared_items(self):
        """Regression (game 136058): shared items are local lines with no slot,
        so the slot pass cannot see them and a finished world kept them."""
        g, finder, owner = self._game(shared=["Skills"])
        finder.shared_released = [400]  # SK|0's find already handed it out
        released = g.mw_release(1, params=self._FakeSharedParams())
        self.assertEqual(released, 3)  # slot 7, Climb, and the multipickup's Stomp
        for p in (finder, owner):
            self.assertTrue(p.has_pickup(Pickup.n("SK", "12")), "Climb goes to everyone")
            self.assertTrue(p.has_pickup(Pickup.n("SK", "4")), "so does a multipickup's share")
            self.assertFalse(p.has_pickup(Pickup.n("EC", "1")), "unshared children stay put")
        self.assertEqual(finder.signals, [])  # the finisher already knows
        self.assertEqual(owner.signals, ["msg:@Player 1 finished! 3 items from their world released to you@"])

    def test_release_shared_is_idempotent(self):
        """The client retries /complete until acked; a bonus must not stack."""
        g, finder, owner = self._game(shared=["Skills"])
        g.mw_release(1, params=self._FakeSharedParams())
        skills = owner.skills
        again = g.mw_release(1, params=self._FakeSharedParams())
        self.assertEqual(again, 0)
        self.assertEqual(owner.skills, skills)
        self.assertEqual(len(owner.signals), 1)

    def test_release_leaves_shared_items_alone_when_nothing_is_shared(self):
        g, finder, owner = self._game()
        released = g.mw_release(1, params=self._FakeSharedParams())
        self.assertEqual(released, 1)  # slot 7 only
        self.assertEqual(owner.skills, 0)

    class _FakeShardParams(object):
        def get_seed_data(self, pid):
            return [("700", "RB", "17", "Ginso")]

    def test_a_shared_find_whose_tick_came_first_still_fans_out(self):
        g, finder, owner = self._game(shared=["Skills"])
        finder.seen_coords = lambda: [300, 2]
        g.found_pickup(1, Pickup.n("SK", "12"), 300, False, False, "Valley")
        self.assertTrue(owner.has_pickup(Pickup.n("SK", "12")))

    def test_a_resent_shared_find_grants_once(self):
        g, finder, owner = self._game(shared=["WorldEvents"])
        for _ in range(2):
            g.found_pickup(1, Pickup.n("RB", "17"), 700, False, False, "Ginso")
        self.assertEqual(owner.bonuses.get("17"), 1)

    def test_complete_after_a_find_grants_once(self):
        g, finder, owner = self._game(shared=["WorldEvents"])
        g.found_pickup(1, Pickup.n("RB", "17"), 700, False, False, "Ginso")
        self.assertEqual(g.mw_release(1, params=self._FakeShardParams()), 0)
        self.assertEqual(owner.bonuses.get("17"), 1)

    def test_a_multipickup_claims_its_location_once(self):
        g, finder, owner = self._game(shared=["Skills"])
        for _ in range(2):
            g.found_pickup(1, Pickup.n("MU", "EC/1/SK/4"), 500, False, False, "Grotto")
        self.assertTrue(owner.has_pickup(Pickup.n("SK", "4")))
        self.assertEqual(finder.shared_released, [500])

    def _failing_once(self):
        grant = Player.transaction_pickup_batch

        def fail(pkeys, grants):
            Player.transaction_pickup_batch = grant
            raise RuntimeError("txn failed")
        Player.transaction_pickup_batch = staticmethod(fail)

    def test_a_failed_find_grant_gives_its_claim_back(self):
        g, finder, owner = self._game(shared=["WorldEvents"])
        self._failing_once()
        with self.assertRaises(RuntimeError):
            g.found_pickup(1, Pickup.n("RB", "17"), 700, False, False, "Ginso")
        self.assertEqual(finder.shared_released, [])
        g.found_pickup(1, Pickup.n("RB", "17"), 700, False, False, "Ginso")
        self.assertEqual(owner.bonuses.get("17"), 1)

    def test_a_failed_release_grant_gives_its_claims_back(self):
        g, finder, owner = self._game(shared=["WorldEvents"])
        self._failing_once()
        with self.assertRaises(RuntimeError):
            g.mw_release(1, params=self._FakeShardParams())
        self.assertEqual(finder.shared_released, [])
        g.mw_release(1, params=self._FakeShardParams())
        self.assertEqual(owner.bonuses.get("17"), 1)

    def test_teleporter_touches_and_the_spawn_never_claim(self):
        g, finder, owner = self._game(shared=["Teleporters"])
        for coords in (1, -1, 2, 2):
            self.assertTrue(g.claim_shared_find(finder, coords))
        self.assertEqual(finder.shared_released, [])

    class _FakeApParams(object):
        """AP-mode: finisher's world holds one of P2's items plus two
        AP-reserved slots owned by the world's shadow (K+1 = 3)."""
        players = 2
        ap_mode = True

        def get_seed_data(self, pid):
            assert pid == 1
            return [("100", "MW", "2,3,Keystone", "Glades"),
                    ("400", "MW", "3,0,AP Item #1", "Grove"),
                    ("450", "MW", "3,1,AP Item #2", "Grove"),
                    ("-2", "MW", "4,,SK,50", "Grotto"),
                    ("300", "SK", "0", "Glades")]

    def test_release_skips_ap_shadow_slots(self):
        """ori must never force-check AP slots: whether the room releases on
        goal is the AP room's policy. (self.player(3) would KeyError here if
        the shadow-owned lines slipped through.)"""
        g, finder, owner = self._game()
        released = g.mw_release(1, params=self._FakeApParams())
        self.assertEqual(released, 1)  # P2's slot 3 only
        self.assertTrue(owner.slot_check(3))
        self.assertFalse(owner.slot_check(0))
        self.assertFalse(owner.slot_check(1))

    class _FakeParams3(object):
        """Non-AP params (no ap_mode attr) whose finisher world holds an item
        for player 3 -- the shadow skip must be AP-gated, not pid-gated."""
        def get_seed_data(self, pid):
            return [("400", "MW", "3,5,Bash", "Grove")]

    def test_release_shadow_skip_is_ap_gated(self):
        g, finder, owner = self._game(extra_pids=(3,))
        released = g.mw_release(1, params=self._FakeParams3())
        self.assertEqual(released, 1)
        self.assertTrue(g.player(3).slot_check(5))

    def test_mw_find_processes_even_when_coords_already_seen(self):
        """Regression (game 133746, player 3's missing release): the finder's
        1Hz tick can deliver the seen bit for a location BEFORE its found POST
        arrives, and the seen-coords dedup was silently dropping the whole MW
        branch -- slot flips included. MW skips that dedup (idempotent)."""
        g, finder, owner = self._game()
        finder.seen_coords = lambda: [555, 2]  # tick got there first
        pickup = Pickup.n("MW", "2,17,Bash")
        status = g.found_pickup(1, pickup, 555, False, False, "Glades")
        self.assertEqual(status, 200)
        self.assertTrue(owner.slot_check(17), "slot flip must survive the seen-race")

    def test_shared_singleton_fans_out(self):
        g, finder, owner = self._game(shared=["Skills", "WorldEvents"])
        status = g.found_pickup(1, Pickup.n("SK", "0"), 999, False, False, "Glades")
        self.assertEqual(status, 200)
        self.assertNotEqual(finder.skills, 0)  # finder's server entity converges
        self.assertEqual(owner.skills, finder.skills)
        status = g.found_pickup(2, Pickup.n("EV", "0"), 888, False, False, "Ginso")
        self.assertEqual(status, 200)
        self.assertEqual(owner.events, finder.events)
        self.assertNotEqual(finder.events, 0)

    def test_unshared_category_stays_local(self):
        g, finder, owner = self._game(shared=["Skills"])
        g.found_pickup(1, Pickup.n("EV", "0"), 888, False, False, "Ginso")
        self.assertEqual(finder.events, 0)  # WorldEvents not shared: server-passive
        self.assertEqual(owner.events, 0)

    def test_shared_never_touches_warmth_warps_or_mw(self):
        g, finder, owner = self._game(shared=["Skills", "WorldEvents", "Teleporters"])
        g.found_pickup(1, Pickup.n("EV", "5"), 777, False, False, "Horu")
        self.assertEqual(finder.events, 0)  # each world's finale stays its own
        self.assertEqual(owner.events, 0)
        g.found_pickup(1, Pickup.n("TW", "Warp to Sorrow,-600,400,SorrowWarp"), 666, False, False, "Sorrow")
        self.assertEqual(owner.bonuses, {})  # warps are world-local
        g.found_pickup(1, Pickup.n("MW", "2,17,Bash"), 555, False, False, "Glades")
        self.assertTrue(owner.slot_check(17))
        self.assertEqual(owner.skills, 0)  # slot flip, not a grant


class TestApShadowPlayers(NdbTestCase):
    """AP-mode game creation (Game.from_params): shadow players K+1..2K exist
    from birth as the bridge's durable outbox, and the tick names field
    renders them '<K+w>.Archipelago'. Datastore ops are stubbed at
    Player.get_by_id / put (an in-memory store), session-test style."""

    class _ApParams(object):
        players = 2
        ap_mode = True
        key = None
        variations = []
        player_names = []

        class sync(object):
            shared = []
            mode = MultiplayerGameType.MULTIWORLD
            dedup = False
            teams = None

    def setUp(self):
        super(TestApShadowPlayers, self).setUp()
        self._pput = Player.put
        self._gput = Game.put
        self._uget = models.User.__dict__["get"]
        self.store = {}

        def fake_get_by_id(pid, parent=None):
            return self.store.get(pid)

        def fake_put(p, *a, **k):
            self.store[p.key.id()] = p
            return p.key
        Player.get_by_id = staticmethod(fake_get_by_id)
        Player.put = fake_put
        Game.put = lambda g, *a, **k: g.key
        self.addCleanup(setattr, Game, "add_player_txn", Game.__dict__["add_player_txn"])
        Game.add_player_txn = staticmethod(lambda key, pkey: None)
        models.User.get = staticmethod(lambda: None)

    def tearDown(self):
        del Player.get_by_id  # restore the inherited ndb classmethod
        Player.put = self._pput
        Game.put = self._gput
        models.User.get = self._uget
        super(TestApShadowPlayers, self).tearDown()

    def _patch_key_get(self, game):
        """Route ndb.Key.get through the in-memory store (mw_names_field
        resolves the parent game and its player keys)."""
        orig = ndb.Key.get

        def fake_key_get(k, *a, **kw):
            if k == game.key:
                return game
            return self.store.get(k.id())
        ndb.Key.get = fake_key_get
        self.addCleanup(lambda: setattr(ndb.Key, "get", orig))
        self.addCleanup(setattr, ndb, "get_multi", ndb.get_multi)
        ndb.get_multi = lambda keys: [fake_key_get(k) for k in keys]

    def test_from_params_creates_shadows(self):
        from cache import Cache
        game = Game.from_params(self._ApParams(), gid=70)
        self.assertEqual(game.player_nums(), [1, 2, 3, 4])
        for w in (3, 4):
            self.assertEqual(self.store["70.%s" % w].nickname, "Archipelago")
        for w in (1, 2):
            self.assertIsNone(self.store["70.%s" % w].nickname)
        # no cached position for a shadow: a marker on the tracker map would
        # ask for an inventory only visible players have
        self.assertEqual(sorted(Cache.get_pos(70)), [1, 2])

    def test_names_field_renders_shadow_pairs(self):
        from cache import Cache
        game = Game.from_params(self._ApParams(), gid=71)
        self._patch_key_get(game)
        shadow = self.store["71.3"]
        names = shadow.mw_names_field()
        self.assertEqual(names, "1.Player 1;2.Player 2;3.Archipelago;4.Archipelago")
        # the tick output serves the same field at index 7
        fields = self.store["71.1"].output(include_slots=True).split(",")
        self.assertEqual(fields[7], names)
        self.assertEqual(Cache.get_names(71), names)

    def test_creation_invalidates_stale_names(self):
        from cache import Cache
        Cache.set_names(72, "stale")
        Game.from_params(self._ApParams(), gid=72)
        self.assertIsNone(Cache.get_names(72))

    def test_shadow_creation_is_idempotent(self):
        game = Game.from_params(self._ApParams(), gid=73)
        n = len(self.store)
        game.create_ap_shadows(self._ApParams())
        self.assertEqual(len(self.store), n)
        self.assertEqual(game.player_nums(), [1, 2, 3, 4])

    def test_non_ap_games_get_no_shadows(self):
        params = self._ApParams()
        params.ap_mode = False
        game = Game.from_params(params, gid=74)
        self.assertEqual(game.player_nums(), [1, 2])


class TestRolledPlayerNames(NdbTestCase):
    """Names chosen when the seed was rolled, and what outranks them."""

    def _player(self, **kw):
        return Player(id="9.2", skills=0, events=0, teleporters=0, bonuses={}, hints={}, **kw)

    def test_a_rolled_name_replaces_the_default(self):
        self.assertEqual(self._player().name(), "Player 2")
        self.assertEqual(self._player(seed_name="Bob").name(), "Bob")

    def test_the_nickname_still_wins(self):
        p = self._player(seed_name="Bob", nickname="Archipelago")
        self.assertEqual(p.name(), "Archipelago")

    def test_a_rolled_name_survives_the_wire_sanitizer(self):
        self.assertEqual(self._player(seed_name="Bob").wire_name(), "Bob")
        # blank-after-sanitizing falls back rather than emitting an empty field
        self.assertEqual(self._player(seed_name="!!!").wire_name(), "Player 2")

    def test_bingo_games_store_no_names(self):
        from seedbuilder.seedparams import rolled_player_names
        from enums import Variation
        class P:
            players = 2
            variations = [Variation.BINGO]
            ap_mode = False
        self.assertEqual(rolled_player_names(["Alice", "Bob"], P()), [])

    def test_an_ap_bingo_board_keeps_its_names(self):
        # on an AP board the pid is the world, so the names are slot names
        from seedbuilder.seedparams import rolled_player_names
        from enums import Variation
        class P:
            players = 2
            variations = [Variation.BINGO]
            ap_mode = True
        self.assertEqual(rolled_player_names(["Alice", "Bob"], P()), ["Alice", "Bob"])

    def test_a_one_world_ap_board_keeps_its_one_name(self):
        """K=1 is a room of other games, so this name is how everyone there
        sees the Ori player -- it has to survive to the yaml."""
        from seedbuilder.seedparams import rolled_player_names
        from ap_models import ap_slot_names
        from enums import Variation
        class P:
            players = 1
            variations = [Variation.BINGO]
            ap_mode = True
        self.assertEqual(rolled_player_names(["Alice"], P()), ["Alice"])
        self.assertEqual(ap_slot_names(1, ["Alice"]), ["Alice"])
        self.assertEqual(ap_slot_names(1, []), ["Ori1"])

    def test_names_are_capped_and_trailing_blanks_dropped(self):
        from seedbuilder.seedparams import rolled_player_names
        from ap_models import PLAYER_NAME_MAX
        class P:
            players = 4
            variations = []
        out = rolled_player_names(["z" * 40, "Bob", "", ""], P())
        self.assertEqual(len(out[0]), PLAYER_NAME_MAX)
        self.assertEqual(out[1:], ["Bob"])

    def test_more_names_than_players_are_ignored(self):
        from seedbuilder.seedparams import rolled_player_names
        class P:
            players = 2
            variations = []
        self.assertEqual(rolled_player_names(["A", "B", "C"], P()), ["A", "B"])


class TestApBingoBoard(NdbTestCase):
    """An AP board is per-world like any multiworld's, so the board pid IS the
    world -- a rejoin must never shuffle anyone's AP slot. ap_worlds survives
    only to mark that winning one of these boards is that world's AP goal."""

    def _bingo(self, worlds=3):
        from models import BingoGameData, BingoWorldBoard
        return BingoGameData(id=77, ap_worlds=worlds,
                             boards=[BingoWorldBoard(world=w, board=[])
                                     for w in range(1, worlds + 1)])

    def test_pid_is_the_world(self):
        b = self._bingo()
        for pid in (1, 2, 3):
            self.assertEqual(b.ap_world_for(pid), pid)

    def test_pids_outside_the_worlds_are_refused(self):
        b = self._bingo()
        self.assertIsNone(b.ap_world_for(0))
        # 4..6 are the shadow players holding the bridge's outbox
        self.assertIsNone(b.ap_world_for(4))
        self.assertIsNone(b.ap_world_for(6))

    def test_a_non_ap_board_has_no_world_mapping(self):
        from models import BingoGameData
        self.assertIsNone(BingoGameData(id=78).ap_world_for(1))

    def test_a_one_world_board_maps_only_pid_one(self):
        b = self._bingo(worlds=1)
        self.assertEqual(b.ap_world_for(1), 1)
        # at K=1 pid 2 is the shadow holding the outbox, not a world
        self.assertIsNone(b.ap_world_for(2))
        self.assertIsNone(b.ap_world_for(0))

    def _seed_probe(self, board_id, worlds, players, pid):
        """get_seed against stub params; returns the (player, game_id) pairs
        it asked for, or None if the board refused the pid."""
        from models import BingoGameData
        from enums import Variation
        seen = []
        class _Params:
            variations = [Variation.BINGO]   # else get_seed puts it back
            def get_seed(_s, player=1, game_id=None, verbose_paths=False, include_sync=True):
                seen.append((player, game_id))
                return "flags\n"
        _Params.players = players
        class _ParamsKey:
            def get(self):
                return _Params()
        class _Game:
            params = _ParamsKey()
        class _GameKey:
            def get(self):
                return _Game()
        from models import BingoWorldBoard
        b = BingoGameData(id=board_id, ap_worlds=worlds, board=[],
                          boards=[BingoWorldBoard(world=w, board=[])
                                  for w in range(1, worlds + 1)])
        orig = BingoGameData.game
        BingoGameData.game = property(lambda self: _GameKey())
        try:
            return seen if b.get_seed(pid) is not None else None
        finally:
            BingoGameData.game = orig

    def test_board_seeds_carry_the_game_id(self):
        """Scouted AP item names only reach a seed when get_seed is given the
        game id -- without it a late joiner keeps 'AP Item #n' forever."""
        self.assertEqual(self._seed_probe(91, worlds=3, players=3, pid=2), [(2, 91)])

    def test_a_one_world_board_still_threads_the_game_id(self):
        self.assertEqual(self._seed_probe(92, worlds=1, players=1, pid=1), [(1, 92)])

    def test_a_one_world_board_refuses_the_shadows_pid(self):
        """The solo shortcut must not outrank the per-world branch: at K=1 it
        would hand world 1's seed to pid 2, which drives the bridge's outbox."""
        self.assertIsNone(self._seed_probe(93, worlds=1, players=1, pid=2))

    def test_a_non_ap_solo_board_still_shares_one_seed(self):
        # ordinary solo bingo: everyone races the same seed, unchanged
        self.assertEqual(self._seed_probe(94, worlds=0, players=1, pid=3), [(1, 94)])

    def test_a_shadow_pid_is_never_adopted_onto_the_roster(self):
        """The shadow resolves in the game's Player namespace, so an unguarded
        lookup would durably put it on the board -- and every later render of
        that board 500s on its empty bingo_prog."""
        b = self._bingo(worlds=1)
        self.assertIsNone(b.player(2))
        self.assertEqual(b.players, [])

    def test_a_won_ap_board_reports_the_goal_for_each_world(self):
        """A bingo player never reaches the credits, so without this the room
        never hears that the Ori slot is done."""
        import netcode
        from archipelago import ap_bridge
        told = []
        orig_flag, orig_notify = netcode.ARCHIPELAGO, ap_bridge.notify_goal
        netcode.ARCHIPELAGO = True
        ap_bridge.notify_goal = lambda gid, world: told.append((gid, world))
        try:
            netcode._ap_bingo_goal(self._bingo(worlds=2), 55)   # nothing stashed
            self.assertEqual(told, [])
            won = self._bingo(worlds=2)
            won._ap_goal_worlds = [1, 2]
            netcode._ap_bingo_goal(won, 55)
            self.assertEqual(told, [(55, 1), (55, 2)])
        finally:
            netcode.ARCHIPELAGO, ap_bridge.notify_goal = orig_flag, orig_notify


class TestAPLink(NdbTestCase):
    """The bridge's durable connection record (ap_models.APLink)."""

    def test_make_defaults(self):
        from ap_models import APLink
        link = APLink.make(44, 3)
        self.assertEqual(link.key.id(), 44)
        self.assertEqual(link.slot_names, ["Ori1", "Ori2", "Ori3"])
        self.assertEqual(link.recv_index, [0, 0, 0])
        self.assertFalse(link.enabled)
        self.assertEqual(link.status, "disconnected")

    def test_slot_names_follow_the_yaml_convention(self):
        # to_ap_yaml and APLink.make both go through ap_slot_names: the name in
        # the emitted yaml and the name the bridge connects with must agree
        from ap_models import ap_slot_name, ap_slot_names
        self.assertEqual(ap_slot_name(1), "Ori1")
        self.assertEqual(ap_slot_name("3"), "Ori3")
        self.assertEqual(ap_slot_names(3), ["Ori1", "Ori2", "Ori3"])

    def test_rolled_names_become_slot_names(self):
        from ap_models import APLink
        link = APLink.make(47, 3, ["Alice", "Bob", "Carol"])
        self.assertEqual(link.slot_names, ["Alice", "Bob", "Carol"])

    def test_blank_and_missing_names_fall_back_per_world(self):
        from ap_models import ap_slot_names
        self.assertEqual(ap_slot_names(3, ["Alice", ""]), ["Alice", "Ori2", "Ori3"])

    def test_duplicate_slot_names_are_separated(self):
        # AP refuses a room with two identical slots
        from ap_models import ap_slot_names
        self.assertEqual(ap_slot_names(3, ["Ana", "Ana", "ana"]), ["Ana", "Ana2", "ana3"])

    def test_slot_names_are_wire_safe_and_capped(self):
        from ap_models import ap_slot_names, PLAYER_NAME_MAX
        names = ap_slot_names(2, ["Al|ice/Bob", "z" * 40])
        self.assertNotIn("|", names[0])
        self.assertTrue(all(len(n) <= PLAYER_NAME_MAX for n in names))

    def test_report_shape(self):
        from ap_models import APLink
        link = APLink.make(45, 1)
        link.host, link.port = "ap.example", 38281
        link.enabled, link.status = True, "pending"
        rep = link.report()
        self.assertEqual(rep["host"], "ap.example")
        self.assertEqual(rep["port"], 38281)
        self.assertEqual(rep["slots"], ["Ori1"])
        self.assertEqual(rep["recv_index"], [0])
        self.assertTrue(rep["enabled"])
        self.assertEqual(rep["status"], "pending")
        self.assertIsNone(rep["last_error"])
        self.assertIsNone(rep["last_activity"])  # auto_now lands at put
        # scout progress: empty until the bridge has been in the room
        self.assertEqual(rep["names_total"], [])
        self.assertEqual(rep["names_resolved"], [])
        self.assertEqual((rep["checks_total"], rep["checks_done"]), ([], []))

    def test_report_carries_name_counts(self):
        from ap_models import APLink
        link = APLink.make(46, 2)
        link.name_totals, link.name_counts = [111, 108], [111, 0]
        rep = link.report()
        self.assertEqual(rep["names_total"], [111, 108])
        self.assertEqual(rep["names_resolved"], [111, 0])

    def test_report_carries_check_counts(self):
        from ap_models import APLink
        link = APLink.make(46, 2)
        link.check_totals, link.check_counts = [-1, 108], [-1, 9]
        rep = link.report()
        self.assertEqual((rep["checks_total"], rep["checks_done"]), ([-1, 108], [-1, 9]))


class TestDisplayNames(unittest.TestCase):
    """Sanitizing what the Archipelago room tells us an item is called.

    The label ends up in '<loc>|MW|<owner>,<slot>,<label>|<zone>', which the
    client splits on '|' and then on ',' with maxsplit 3, and also pastes
    unescaped into /found/<coords>/<kind>/<id>."""

    def test_pipe_is_fatal_and_goes(self):
        from ap_models import sanitize_display_name
        self.assertEqual(sanitize_display_name("a|b"), "a b")

    def test_comma_survives(self):
        # last field of a maxsplit-bounded value on both sides of the wire
        from ap_models import sanitize_display_name
        self.assertEqual(sanitize_display_name("Bow, Silver Arrows"), "Bow, Silver Arrows")

    def test_url_and_message_hazards_go(self):
        from ap_models import sanitize_display_name
        for hazard in "/\\?#%$*@\"<>;{}[]^~`\r\n\t":
            self.assertNotIn(hazard, sanitize_display_name("x%sy" % hazard),
                             "%r survived" % hazard)

    def test_harmless_punctuation_stays(self):
        from ap_models import sanitize_display_name
        self.assertEqual(sanitize_display_name("Zelda's Bow (Progressive) 2: A+B & C!"),
                         "Zelda's Bow (Progressive) 2: A+B & C!")

    def test_non_ascii_goes(self):
        from ap_models import sanitize_display_name
        self.assertEqual(sanitize_display_name("Pokeball ★ café"), "Pokeball caf")

    def test_lengths_are_capped(self):
        from ap_models import ap_display_name, ITEM_NAME_MAX, PLAYER_NAME_MAX
        label = ap_display_name("i" * 200, "p" * 200)
        self.assertEqual(label, "%s (%s)" % ("i" * ITEM_NAME_MAX, "p" * PLAYER_NAME_MAX))

    def test_unnameable_item_yields_nothing(self):
        # the caller reads "" as "keep the AP Item #n placeholder"
        from ap_models import ap_display_name
        self.assertEqual(ap_display_name(None, "Ori2"), "")
        self.assertEqual(ap_display_name("|||", "Ori2"), "")

    def test_nameless_player_still_names_the_item(self):
        from ap_models import ap_display_name
        self.assertEqual(ap_display_name("Bash", None), "Bash")


class TestAPNames(NdbTestCase):
    """APNames: one world's scouted labels, stored as JSON (put/get_by_id
    stubbed in-memory, session_golden_test style)."""

    def setUp(self):
        super(TestAPNames, self).setUp()
        from ap_models import APNames
        self.rows = {}

        def fake_put(row, *a, **k):
            self.rows[row.key.id()] = row
            return row.key
        APNames.put = fake_put
        APNames.get_by_id = staticmethod(lambda rid: self.rows.get(rid))

    def tearDown(self):
        from ap_models import APNames
        del APNames.put
        del APNames.get_by_id
        super(TestAPNames, self).tearDown()

    @staticmethod
    def _scout(item, who="Ori2", to="P2", ap_item=1, ap_owner=2):
        from ap_models import APScout
        return APScout(item, who, to, ap_item, ap_owner)

    def test_round_trip_int_keys(self):
        from ap_models import APNames
        entries = {0: self._scout("Bash"), 40: self._scout("A Click", "Questy", "Questy", 42, 3)}
        APNames.store(88, 2, entries, ap_slot=1)
        self.assertEqual(list(self.rows), ["88.2"])
        self.assertEqual(self.rows["88.2"].scouted, 2)
        self.assertEqual(APNames.load(88, 2), (entries, 1))

    def test_worlds_do_not_share_a_row(self):
        # K threads scout concurrently; per-world keys keep them apart
        from ap_models import APNames
        APNames.store(88, 1, {0: self._scout("one")}, ap_slot=1)
        APNames.store(88, 2, {0: self._scout("two")}, ap_slot=2)
        self.assertEqual(APNames.load(88, 1)[0][0].item, "one")
        self.assertEqual(APNames.load(88, 2)[0][0].item, "two")
        self.assertEqual((APNames.load(88, 1)[1], APNames.load(88, 2)[1]), (1, 2))

    def test_missing_or_corrupt_row_is_empty_not_fatal(self):
        from ap_models import APNames
        from cache import Cache
        self.assertEqual(APNames.load(88, 9), ({}, None))
        APNames.store(88, 1, {}, ap_slot=1)
        self.assertEqual(APNames.load(88, 1), ({}, 1))  # a world with no AP locations
        # mutating the row directly models one that was ALWAYS corrupt, so
        # the read-cache must not remember the healthy version
        self.rows["88.1"].names = "not json at all"
        Cache.clear_ap_row(88, 1)
        self.assertEqual(APNames.load(88, 1), ({}, None))

    def test_a_row_from_an_older_build_reads_as_empty(self):
        """Pre-v2 rows hold bare label strings and no room slot, which the
        join can't use. The bridge rescouts on every connection, so
        reporting nothing is a few seconds of placeholders, not a loss."""
        from ap_models import APNames
        from cache import Cache
        APNames.store(88, 1, {0: self._scout("Bash")}, ap_slot=1)
        self.rows["88.1"].names = '{"0": "Bash (Ori2)"}'
        Cache.clear_ap_row(88, 1)  # direct mutation, as above
        self.assertEqual(APNames.load(88, 1), ({}, None))


class TestNameCountVector(unittest.TestCase):
    def test_pads_and_sets(self):
        # -1 padding, so a padded world never reads as a complete "0 of 0"
        from archipelago.ap_bridge import _at_world
        self.assertEqual(_at_world([], 3, 7), [-1, -1, 7])
        self.assertEqual(_at_world(None, 1, 4), [4])
        self.assertEqual(_at_world([1, 2, 3], 2, 9), [1, 9, 3])

    def test_does_not_mutate_the_input(self):
        from archipelago.ap_bridge import _at_world
        vals = [1, 2]
        self.assertEqual(_at_world(vals, 1, 5), [5, 2])
        self.assertEqual(vals, [1, 2])


class TestBingoUpdateFlow(NdbTestCase):
    def test_lock_identity(self):
        self.assertIs(models.bingo_lock(5), models.bingo_lock(5))
        self.assertIsNot(models.bingo_lock(5), models.bingo_lock(6))
        with models.bingo_lock(5):
            pass  # acquirable and releasable

    def _stub_puts(self, *entities):
        for e in entities:
            e.put = lambda *a, **k: None

    def _stub_txns(self, player):
        """The update's Player writes are transactions; point them at the
        in-memory copy so the flow still runs without a datastore."""
        self.saved = None
        for name in ("signal_send_txn", "save_bingo_txn"):
            self.addCleanup(setattr, Player, name, Player.__dict__[name])

        def fake_send(pkey, signal):
            if signal in player.signals:
                return False
            player.signals.append(signal)
            return True

        def fake_save(pkey, prog, tp):
            self.saved = {"prog": prog, "tp": tp}
            player.bingo_prog, player.bingo_last_tp = prog, tp
            return True

        Player.signal_send_txn = staticmethod(fake_send)
        Player.save_bingo_txn = staticmethod(fake_save)

    def _bool_board(self, bingo_count):
        from models import BingoGameData, BingoTeam
        p1 = Player(id="61.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        bgd = BingoGameData(id="61")
        bgd.board = [BingoCard(name="S%d" % i, goal_type="bool", square=i) for i in range(25)]
        bgd.teams = [BingoTeam(captain=p1.key, teammates=[])]
        bgd.players = [p1.key]
        bgd.bingo_count = bingo_count
        bgd.start_time = datetime(2026, 7, 20, 12, 0, 0)
        bgd.game = ndb.Key("Game", 61)
        bgd.get_players = lambda: [p1]
        bgd.archive_evlog = lambda gid: 0
        self._stub_puts(p1, bgd)
        self._stub_txns(p1)
        report = lambda done: bgd.update({"S%d" % i: {"value": i in done} for i in range(25)}, 1, 61)
        return bgd, report

    def test_a_line_is_only_won_when_it_is_full(self):
        bgd, report = self._bool_board(1)
        # the second down report confirms the loss of 24, in the same update that fills the rest of row 5
        for done in ({24}, set(), {20, 21, 22, 23}):
            report(done)
        self.assertEqual(bgd.teams[0].bingos, [])
        self.assertIsNone(bgd.teams[0].place)

    def test_a_held_line_is_lost_and_won_again(self):
        bgd, report = self._bool_board(2)
        row5 = {20, 21, 22, 23, 24}
        for done in (row5, row5 - {24}, row5 - {24}):
            report(done)
        self.assertEqual(bgd.teams[0].bingos, [])
        report(row5)
        self.assertEqual(bgd.teams[0].bingos, ["Row 5"])
        self.assertEqual([e.loss for e in bgd.event_log if e.event_type == "bingo"], [False, True, False])


    def test_a_per_world_board_records_without_a_clock(self):
        """A board each has no clock and nobody to start one. The guard that keeps
        it from starting must not also swallow the report that carries the pickup."""
        from models import BingoGameData, BingoTeam, BingoWorldBoard
        card = BingoCard(name="TestGoal", goal_type="int", target=9, square=0)
        filler = [BingoCard(name="Filler%s" % i, goal_type="int", target=99, square=i)
                  for i in range(1, 25)]
        p1 = Player(id="59.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        bgd = BingoGameData(id="59")
        bgd.board = []
        bgd.boards = [BingoWorldBoard(world=1, board=[card] + filler)]
        bgd.teams = [BingoTeam(captain=p1.key, teammates=[])]
        bgd.bingo_count = 99
        bgd.game = ndb.Key("Game", 59)
        bgd.get_players = lambda: [p1]
        self._stub_puts(p1, bgd)
        self._stub_txns(p1)

        bgd.update({"TestGoal": {"value": 4}}, 1, 59)

        self.assertIsNotNone(self.saved, "the per-world board never heard about the pickup")
        self.assertEqual(self.saved["prog"][0].count, 4)
        self.assertNotIn("clock", " ".join(e.event_type for e in bgd.event_log),
                         "a game with no clock announced one starting")

    def test_the_update_persists_the_progress_it_just_computed(self):
        """Card progress is mutated in place on player.bingo_prog, so there is no
        assignment to notice -- a write that carries only bingo_last_tp leaves the
        board as durable as its cache and no more. (The userboard reads it fresh.)"""
        from models import BingoGameData, BingoTeam
        card = BingoCard(name="TestGoal", goal_type="int", target=9, square=0)
        filler = [BingoCard(name="Filler%s" % i, goal_type="int", target=99, square=i)
                  for i in range(1, 25)]
        p1 = Player(id="57.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        bgd = BingoGameData(id="57")
        bgd.board = [card] + filler
        bgd.teams = [BingoTeam(captain=p1.key, teammates=[])]
        bgd.bingo_count = 99
        bgd.start_time = datetime(2026, 7, 20, 12, 0, 0)
        bgd.game = ndb.Key("Game", 57)
        bgd.get_players = lambda: [p1]
        self._stub_puts(p1, bgd)
        self._stub_txns(p1)

        bgd.update({"TestGoal": {"value": 4}}, 1, 57)

        self.assertIsNotNone(self.saved, "the update never wrote the player")
        self.assertEqual(self.saved["prog"][0].count, 4,
                         "the progress the update computed never reached the write")

    def test_update_full_flow_in_memory(self):
        """The whole non-transactional update path: a posted goal completion
        lands as an event, completed_by membership, score, and a board stash."""
        from models import BingoGameData, BingoTeam
        card = BingoCard(name="TestGoal", goal_type="int", target=3, square=0)
        filler = [BingoCard(name="Filler%s" % i, goal_type="int", target=99, square=i)
                  for i in range(1, 25)]
        p1 = Player(id="55.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        bgd = BingoGameData(id="55")
        bgd.board = [card] + filler
        bgd.teams = [BingoTeam(captain=p1.key, teammates=[])]
        bgd.bingo_count = 99  # out of reach: no win/signal path in this test
        bgd.start_time = datetime(2026, 7, 20, 12, 0, 0)
        bgd.game = ndb.Key("Game", 55)
        bgd.get_players = lambda: [p1]
        self._stub_puts(p1, bgd)
        self._stub_txns(p1)

        bgd.update({"TestGoal": {"value": 5}}, 1, 55)

        self.assertIn(1, card.completed_by)
        square_events = [e for e in bgd.event_log if e.event_type == "square"]
        self.assertEqual(len(square_events), 1)
        self.assertFalse(square_events[0].loss)
        self.assertEqual(bgd.teams[0].score, 1)
        board = getattr(bgd, "_board_json", None)
        self.assertIsNotNone(board)
        self.assertEqual(board["cards"][0]["completed_by"], [1])
        # idempotent re-post: no duplicate events, state stable
        bgd.update({"TestGoal": {"value": 5}}, 1, 55)
        self.assertEqual(len([e for e in bgd.event_log if e.event_type == "square"]), 1)

    def test_winning_update_signals_and_stashes_rebust_pids(self):
        """A win must (a) queue the win signal, (b) stash _signal_pids so the
        route can re-bust the tick checksum after the update lands -- the
        signal_send-time bust alone can be re-armed by an in-flight tick that
        read the winner pre-signal (game 133908: 16s wait for 2nd place)."""
        from models import BingoGameData, BingoTeam
        card = BingoCard(name="TestGoal", goal_type="int", target=3, square=0)
        filler = [BingoCard(name="Filler%s" % i, goal_type="int", target=99, square=i)
                  for i in range(1, 25)]
        p1 = Player(id="56.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        bgd = BingoGameData(id="56")
        bgd.board = [card] + filler
        bgd.teams = [BingoTeam(captain=p1.key, teammates=[])]
        bgd.square_count = 1
        bgd.start_time = datetime(2026, 7, 20, 12, 0, 0)
        bgd.game = ndb.Key("Game", 56)
        bgd.get_players = lambda: [p1]
        self._stub_puts(p1, bgd)
        self._stub_txns(p1)

        bgd.update({"TestGoal": {"value": 5}}, 1, 56)

        self.assertEqual(bgd.teams[0].place, 1)
        self.assertEqual(len([e for e in bgd.event_log if e.event_type == "win"]), 1)
        self.assertEqual(len(p1.signals), 1)
        self.assertTrue(p1.signals[0].startswith("win:$Finished in 1st place"))
        self.assertEqual(bgd._signal_pids, [(56, 1)])


class TestChunkedHistory(NdbTestCase):
    """History lines append into fixed-size child entities while constant-size
    dedup state rides on the Player. The dedup decision must stay bit-identical
    to the legacy scan of `history[:-20]` -- that scan is what stops a client
    replaying old pickups from duplicating the game's history."""

    def _line(self, coords, code="EX", pid=1, id="100"):
        return HistoryLine(player=pid, pickup_code=code, pickup_id=id, coords=coords,
                           timestamp=datetime(2026, 7, 25, 12, 0, 0))

    def _chunked_append(self, p, chunks, hl):
        """Drive the append exactly as append_hl_chunked_txn does, minus the RPCs."""
        n = p.hist_chunk or 0
        while len(chunks) <= n:
            chunks.append(models.HistoryChunk())
        return Player.hl_chunk_append(p, chunks[n], hl)

    def _legacy_append(self, hls, hl):
        if any([h for h in hls[:-models.HIST_TAIL] if h.equals(hl)]):
            return False
        hls.append(hl)
        return True

    def test_chunks_fill_and_seal_at_size(self):
        p, chunks = Player(id="80.1"), []
        for i in range(models.HIST_CHUNK_SIZE * 2 + 5):
            self.assertTrue(self._chunked_append(p, chunks, self._line(1000 + i)))
        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(chunks[0].lines), models.HIST_CHUNK_SIZE)
        self.assertEqual(len(chunks[1].lines), models.HIST_CHUNK_SIZE)
        self.assertEqual(len(chunks[2].lines), 5)
        self.assertEqual(p.hist_chunk, 2)

    def test_once_skips_a_line_the_tail_still_holds(self):
        p, chunks = Player(id="82.1"), []
        self.assertTrue(self._chunked_append(p, chunks, self._line(1000)))
        self.assertTrue(self._chunked_append(p, chunks, self._line(1000)))
        self.assertFalse(Player.hl_chunk_append(p, chunks[0], self._line(1000), once=True))
        self.assertTrue(Player.hl_chunk_append(p, chunks[0], self._line(1001), once=True))
        self.assertEqual(len(chunks[0].lines), 3)

    def test_dedup_state_stays_constant_size(self):
        """The whole point: what rides on the hot Player entity must not grow
        with the game. hist_tail is capped; hist_seen is bounded by the number
        of distinct pickups, not by how many lines were logged."""
        p, chunks = Player(id="81.1"), []
        for i in range(300):
            self._chunked_append(p, chunks, self._line(1000 + (i % 40)))
        self.assertEqual(len(p.hist_tail), models.HIST_TAIL)
        self.assertLessEqual(len(p.hist_seen), 40)

    def test_dedup_matches_legacy_decision_for_decision(self):
        # a nasty sequence: fresh finds, immediate repeats (inside the tail
        # window, legal), and an alt+L-style replay of the whole run so far
        coords = [1000 + i for i in range(40)]
        seq = [self._line(c) for c in coords]
        seq += [self._line(coords[-1])]                      # immediate repeat
        seq += [self._line(c) for c in coords]               # full replay
        seq += [self._line(c) for c in coords[:5]]           # partial replay
        seq += [self._line(9999, code="SK", id="0")]         # something new

        p, chunks, legacy = Player(id="82.1"), [], []
        for hl in seq:
            self.assertEqual(self._chunked_append(p, chunks, hl),
                             self._legacy_append(legacy, hl),
                             "divergence at coords=%s" % hl.coords)
        stored = [hl for c in chunks for hl in c.lines]
        self.assertEqual([h.coords for h in stored], [h.coords for h in legacy])

    def test_replay_of_old_pickup_is_skipped(self):
        p, chunks = Player(id="83.1"), []
        first = self._line(1234)
        self.assertTrue(self._chunked_append(p, chunks, first))
        for i in range(models.HIST_TAIL + 5):  # push it out of the tail window
            self._chunked_append(p, chunks, self._line(2000 + i))
        self.assertFalse(self._chunked_append(p, chunks, self._line(1234)))

    def test_repeat_inside_tail_window_is_kept(self):
        # matches legacy: a duplicate whose original is still within the last 20
        # lines is appended (rollback re-collection shows up in history)
        p, chunks = Player(id="84.1"), []
        self._chunked_append(p, chunks, self._line(1234))
        self._chunked_append(p, chunks, self._line(1235))
        self.assertTrue(self._chunked_append(p, chunks, self._line(1234)))

    def test_distinct_pickups_at_same_coords_are_distinct(self):
        p, chunks = Player(id="85.1"), []
        self.assertTrue(self._chunked_append(p, chunks, self._line(1234, code="EX", id="100")))
        for i in range(models.HIST_TAIL + 2):
            self._chunked_append(p, chunks, self._line(3000 + i))
        self.assertTrue(self._chunked_append(p, chunks, self._line(1234, code="SK", id="0")))


class TestHistoryWriteDispatch(NdbTestCase):
    """found_pickup writes history through the chunked writer only; legacy
    layouts (Game.hls, Player.history) are read-side merges, never written."""

    def setUp(self):
        super(TestHistoryWriteDispatch, self).setUp()
        self._chunked = Player.append_hl_chunked_txn
        self._hist = Game.mark_history_txn
        self.calls = []
        self.marked = []      # kept out of self.calls: the history-write
                              # assertions below are deliberately exact
        Player.append_hl_chunked_txn = staticmethod(
            lambda pkey, hl, once=False: self.calls.append(("chunked", hl.coords)) or True)
        Game.mark_history_txn = staticmethod(lambda key: self.marked.append(key.id()))

    def tearDown(self):
        Player.append_hl_chunked_txn = self._chunked
        Game.mark_history_txn = self._hist
        super(TestHistoryWriteDispatch, self).tearDown()

    def test_the_first_pickup_marks_the_game_as_played(self):
        # the flag the game lists read instead of walking history per game
        g = self._game()
        g.found_pickup(1, Pickup.n("EX", "100"), 20, False, False)
        self.assertEqual(self.marked, ["88"])
        g.found_pickup(1, Pickup.n("EX", "100"), 24, False, False)
        self.assertEqual(self.marked, ["88"])   # once per game, not per pickup

    def _game(self):
        p = Player(id="88.1", skills=0, events=0, teleporters=0, bonuses={}, hints={})
        p.put = lambda *a, **k: None
        g = Game(id="88", str_mode="Bingo")
        g.get_players = lambda: [p]
        g.player = lambda pid, create=True, delay_put=False: p
        g.hls = []
        return g

    def test_find_writes_a_chunked_line_and_nothing_else(self):
        g = self._game()
        g.found_pickup(1, Pickup.n("EX", "100"), 3000, False, False, "Glades")
        self.assertEqual(self.calls, [("chunked", 3000)])
        self.assertEqual(g.hls, [])

    def _seen_game(self, coords):
        """A game whose player's ticks have already marked coords seen."""
        g = self._game()
        g.player(1).seen_coords = lambda: [coords, 2]
        return g

    def test_a_find_reported_after_its_tick_is_filed(self):
        g = self._seen_game(3000)
        self.assertEqual(g.found_pickup(1, Pickup.n("EX", "100"), 3000, False, False, "Glades"), 200)
        self.assertEqual(self.calls, [("chunked", 3000)])

    def test_a_find_already_filed_is_not_filed_again(self):
        g = self._seen_game(3000)
        filed = models.hl_dedup_key(HistoryLine(pickup_code="EX", pickup_id="100", coords=3000))
        for where in ("hist_tail", "hist_seen"):
            p = g.player(1)
            p.hist_tail, p.hist_seen = [], []
            setattr(p, where, [filed])
            g.found_pickup(1, Pickup.n("EX", "100"), 3000, False, False, "Glades")
        self.assertEqual(self.calls, [])

    def test_a_late_multipickup_files_its_children(self):
        g = self._seen_game(500)
        g.found_pickup(1, Pickup.n("MU", "EC/1/SK/4"), 500, False, False, "Grotto")
        self.assertEqual(self.calls, [("chunked", 500), ("chunked", 500)])

    def test_a_late_shared_find_is_left_to_the_resend_guard(self):
        g = self._seen_game(300)
        g.mode, g.shared = MultiplayerGameType.SHARED, [Pickup.n("SK", "12").share_type]
        self.assertEqual(g.found_pickup(1, Pickup.n("SK", "12"), 300, False, False, "Valley"), 200)
        self.assertEqual(self.calls, [])


class TestEvlogArchive(NdbTestCase):
    """The bingo event log's overflow is archived into child entities instead
    of being dropped. The entity keeps the feed tail -- get_json renders it on
    every update, so it must stay small."""

    class _RecordingChunk(object):
        made = []

        def __init__(self, key=None, events=None):
            self.key, self.events, self.put_count = key, events, 0
            TestEvlogArchive._RecordingChunk.made.append(self)

        def put(self):
            self.put_count += 1

        @staticmethod
        def key_for(bingo_key, gid, n):
            return ("chunk", gid, n)

    def setUp(self):
        super(TestEvlogArchive, self).setUp()
        self._chunk_cls = models.BingoEventChunk
        TestEvlogArchive._RecordingChunk.made = []
        models.BingoEventChunk = TestEvlogArchive._RecordingChunk

    def tearDown(self):
        models.BingoEventChunk = self._chunk_cls
        super(TestEvlogArchive, self).tearDown()

    def _game(self, squares, markers=2):
        from models import BingoEvent, BingoGameData
        bgd = BingoGameData(id="60")
        bgd.event_log = ([BingoEvent(event_type="miscBingo Game 60 created!")] * markers +
                         [BingoEvent(event_type="square", square=i) for i in range(squares)])
        bgd.put = lambda *a, **k: None
        return bgd

    def test_under_threshold_is_a_noop(self):
        bgd = self._game(models.EVLOG_KEEP + models.EVLOG_ARCHIVE - 5)
        before = len(bgd.event_log)
        self.assertEqual(bgd.archive_evlog(60), 0)
        self.assertEqual(len(bgd.event_log), before)
        self.assertEqual(bgd.ev_chunk, 0)
        self.assertEqual(TestEvlogArchive._RecordingChunk.made, [])

    def test_overflow_archives_and_keeps_feed_tail(self):
        bgd = self._game(300)
        archived = bgd.archive_evlog(60)
        self.assertEqual(archived, 300 - models.EVLOG_KEEP)
        # the entity keeps exactly the feed tail plus the framing markers
        self.assertEqual(len(bgd.event_log), models.EVLOG_KEEP + 2)
        self.assertTrue(all(e.event_type.startswith("misc") for e in bgd.event_log[:2]))
        chunk = TestEvlogArchive._RecordingChunk.made[0]
        self.assertEqual(len(chunk.events), 300 - models.EVLOG_KEEP)
        self.assertEqual(chunk.put_count, 1)
        self.assertEqual(bgd.ev_chunk, 1)  # advanced, so the next archive can't clobber

    def test_nothing_is_lost_across_repeated_archives(self):
        from models import BingoEvent
        bgd = self._game(0, markers=0)
        seen = 0
        for batch in range(6):
            bgd.event_log += [BingoEvent(event_type="square", square=seen + i) for i in range(60)]
            seen += 60
            bgd.archive_evlog(60)
        archived = [e for c in TestEvlogArchive._RecordingChunk.made for e in c.events]
        self.assertEqual(len(archived) + len(bgd.event_log), seen)
        self.assertEqual([e.square for e in archived + list(bgd.event_log)], list(range(seen)))
        self.assertLessEqual(len(bgd.event_log), models.EVLOG_KEEP + models.EVLOG_ARCHIVE)

    def test_update_archives_overflow(self):
        bgd = self._game(600)
        bgd._update_inner = lambda *a, **k: None
        bgd.update({}, 1, 60)
        self.assertEqual(len(bgd.event_log), models.EVLOG_KEEP + 2)
        self.assertTrue(TestEvlogArchive._RecordingChunk.made)


class TestVersionTracking(NdbTestCase):
    """The client sends its dll version on every tick (>= 4.1.10). Recording it
    is the capability-negotiation hook for the websocket migration."""

    def test_first_report_records_and_asks_for_a_put(self):
        p = Player(id="90.1")
        self.assertTrue(p.note_version("4.1.10", 90))
        self.assertEqual(p.dll_version, "4.1.10")

    def test_unchanged_version_is_free(self):
        p = Player(id="91.1", dll_version="4.1.10")
        self.assertFalse(p.note_version("4.1.10", 91))

    def test_missing_version_is_ignored(self):
        p = Player(id="92.1", dll_version="4.1.10")
        self.assertFalse(p.note_version(None, 92))
        self.assertFalse(p.note_version("", 92))
        self.assertEqual(p.dll_version, "4.1.10")

    def test_upgrade_is_recorded(self):
        p = Player(id="93.1", dll_version="4.1.9")
        self.assertTrue(p.note_version("4.1.10", 93))
        self.assertEqual(p.dll_version, "4.1.10")


class TestUpgradeStacks(NdbTestCase):
    """A stacking upgrade at its cap is left alone; a singleton stays one."""

    def test_a_capped_stack_stays_capped(self):
        p = Player(id="95.1", bonuses={"17": 3})
        p.give_pickup(Pickup.n("RB", 17), delay_put=True)
        self.assertEqual(p.bonuses["17"], 3)

    def test_below_the_cap_it_grows(self):
        p = Player(id="96.1", bonuses={"17": 2})
        p.give_pickup(Pickup.n("RB", 17), delay_put=True)
        self.assertEqual(p.bonuses["17"], 3)

    def test_a_singleton_stays_one(self):
        p = Player(id="97.1", bonuses={"10": 1})
        p.give_pickup(Pickup.n("RB", 10), delay_put=True)
        self.assertEqual(p.bonuses["10"], 1)


if __name__ == "__main__":
    unittest.main()
