"""Golden tests for the netcode wire protocol (2026-07).

These freeze the contract that the shipped C# client (4.1.7) depends on, so
that the session-layer extraction, websocket work, and multiworld changes can
be checked against it. The client's reader is RandomizerSyncManager.CheckPickups
in OriDERandomizer; it splits the tick response body on "," and indexes:

    [0] skills bitfield   (int)
    [1] events bitfield   (int)
    [2] teleporters bitfield (int)
    [3] upgrades: ";"-joined "{id}x{count}" (warps encoded "{x}_{y}x1")
    [4] hints: ";"-joined "{loc}:{finder}"  (client currently ignores)
    [5] signals: "|"-joined, PRESENT ONLY IF NONEMPTY (client gates on
        array.Length > 5, then confirms each via GET /callback/<signal>)

Contract rules these tests pin down:
  * Field order and indices are load-bearing. New fields may only be APPENDED
    (index 6+), and only in game modes that require a new client anyway
    (e.g. multiworld slot bitfields) -- old clients never see them.
  * No field content may contain "," -- it would shift/truncate later fields
    in every deployed client. The warp-upgrade encoding exists precisely to
    strip the commas out of warp ids. This also constrains signal text.
  * The tick fast path serves Cache.get_output verbatim when the posted seen
    checksum matches; output() and the checksum must therefore stay in sync,
    and anything that changes a player's pending output (signal_send/conf)
    must bust the checksum. (The July 2026 dropped-win-signal bug.)

Self-contained like netcode_test: in-memory ndb context, dev PythonCache,
no Flask. Route-level golden tests (status codes, content types) should be
added when the handlers are extracted into the transport-neutral session
layer, which unhooks them from main.py's import-time OIDC/logging setup.

Run from the repo root:  python3 -m unittest test.golden_wire_test -v
"""
import unittest

import cache as cache_mod
import util
from cache import Cache
from models import BingoCardProgress, Player
from test.ndb_base import NdbTestCase


class _KeyStub(object):
    """Stands in for a Player key so the *_txn statics can be driven without a
    datastore: get() hands back the entity the test already built."""
    def __init__(self, player):
        self._p = player

    def get(self):
        return self._p


def make_player(gid, pid, **kw):
    fields = dict(skills=0, events=0, teleporters=0, bonuses={}, hints={})
    fields.update(kw)
    p = Player(id="%s.%s" % (gid, pid), **fields)
    p.put_count = 0

    def fake_put(*a, **k):
        p.put_count += 1
    p.put = fake_put
    return p


class TestPlayerOutputFormat(NdbTestCase):
    def test_empty_player_is_five_empty_tailed_fields(self):
        p = make_player(901, 1)
        out = p.output()
        self.assertEqual(out, "0,0,0,,")
        self.assertEqual(len(out.split(",")), 5)  # no signals -> exactly 5

    def test_field_order_and_indices(self):
        p = make_player(902, 1, skills=1793, events=21, teleporters=515,
                        bonuses={"9": 1, "17": 2}, hints={"5480952": 2})
        fields = p.output().split(",")
        self.assertEqual(fields[0], "1793")
        self.assertEqual(fields[1], "21")
        self.assertEqual(fields[2], "515")
        self.assertEqual(fields[3], "9x1;17x2")
        self.assertEqual(fields[4], "5480952:2")

    def test_warp_bonus_encoding_strips_commas(self):
        # server-side warp bonus ids look like "Warp to Swamp Swim,790,-195";
        # the wire form must be "790_-195x1" (matches client WarpDatas keys)
        p = make_player(903, 1, bonuses={"Warp to Swamp Swim,790,-195": 1})
        fields = p.output().split(",")
        self.assertEqual(fields[3], "790_-195x1")
        self.assertNotIn(",", fields[3])

    def test_signals_are_sixth_field_only_when_present(self):
        p = make_player(904, 1, signals=["msg:hi there", "win:Finished in 1st place!"])
        fields = p.output().split(",")
        self.assertEqual(len(fields), 6)  # client gate: array.Length > 5
        self.assertEqual(fields[5], "msg:hi there|win:Finished in 1st place!")

    def test_signal_text_must_not_contain_commas(self):
        # a comma inside signal text would be split by every deployed client,
        # truncating the signal and orphaning the remainder. Nothing enforces
        # this server-side today; this test documents the constraint for the
        # signal *producers* (win/msg/pickup senders).
        p = make_player(905, 1, signals=["msg:no, really"])
        fields = p.output().split(",")
        self.assertNotEqual(fields[5], "msg:no, really")  # the hazard, frozen

    def test_output_leaves_the_fast_path_cache_to_the_tick(self):
        # anything may render a player; only a tick or a push speaks for the cache
        p = make_player(906, 1, skills=3)
        p.output()
        self.assertIsNone(Cache.get_output((906, 1)))


class TestSignalFlow(NdbTestCase):
    """signal_send/signal_conf must keep the tick fast path honest: any change
    to pending signals busts the seen checksum, or an idle player (unchanged
    bitfields) is served stale cached output forever and never sees the signal
    -- the July 2026 dropped-win-signal bug, frozen here."""

    def _armed_player(self, gid):
        p = make_player(gid, 1)
        Cache.set_seen_checksum((gid, 1), 12345)
        Cache.set_output((gid, 1), "0,0,0,,")
        return p

    def test_send_appends_dedups_and_busts_checksum(self):
        p = self._armed_player(911)
        p.signal_send("win:gg")
        self.assertEqual(p.signals, ["win:gg"])
        self.assertIsNone(Cache.get_seen_checksum((911, 1)))
        p.signal_send("win:gg")  # exact duplicate: no-op
        self.assertEqual(p.signals, ["win:gg"])

    def test_send_busts_checksum_even_when_none_armed(self):
        # regression guard: dev PythonCache.clear_seen_checksum used a bare
        # del and raised KeyError when no checksum existed (prod memcached
        # delete tolerates missing keys; dev must match)
        p = make_player(912, 1)
        p.signal_send("win:gg")  # must not raise
        self.assertEqual(p.signals, ["win:gg"])

    def test_conf_exact_match_removes_and_busts_checksum(self):
        p = self._armed_player(913)
        p.signals = ["win:gg", "msg:hi"]
        p.signal_conf("win:gg")
        self.assertEqual(p.signals, ["msg:hi"])
        self.assertIsNone(Cache.get_seen_checksum((913, 1)))

    def test_conf_unmatched_msg_removes_nothing(self):
        p = self._armed_player(914)
        p.signals = ["msg:one", "msg:two"]
        p.signal_conf("msg:zzz")
        self.assertEqual(p.signals, ["msg:one", "msg:two"])

    def test_conf_unmatched_msg_spares_other_signals(self):
        p = self._armed_player(915)
        p.signals = ["win:gg", "msg:one"]
        p.signal_conf("msg:zzz")
        self.assertEqual(p.signals, ["win:gg", "msg:one"])

    def test_a_repeated_conf_spares_the_next_unseen_msg(self):
        # clients re-send confirms for signals still riding the tick, so a confirm can arrive
        # again after its signal is gone; it must not take a newer message with it
        p = self._armed_player(921)
        p.signals = ["msg:Board rerolled!"]
        p.signal_conf("msg:Board rerolled!")
        p.signal_send("msg:Seed mismatch")
        p.signal_conf("msg:Board rerolled!")
        self.assertEqual(p.signals, ["msg:Seed mismatch"])

    def test_conf_txn_applies_the_same_edits_on_a_fresh_read(self):
        # the durable path is signal_conf_txn: a put of the handler's stale copy would erase grants' slot bits
        for queued, conf, expected in [
            (["win:gg", "msg:hi"], "win:gg", ["msg:hi"]),
            (["msg:one", "msg:two"], "msg:zzz", ["msg:one", "msg:two"]),
            (["win:gg", "msg:one"], "msg:zzz", ["win:gg", "msg:one"]),
            (["win:gg"], "pickup:SK|0", ["win:gg"]),
        ]:
            fresh = make_player(917, 1, signals=list(queued))
            Player.signal_conf_txn.__wrapped__(_KeyStub(fresh), conf)
            self.assertEqual(fresh.signals, expected, "conf %s on %s" % (conf, queued))

    def test_conf_txn_leaves_slot_bitfields_alone(self):
        # the bug: a grant that lands between the handler's read and its write
        fresh = make_player(918, 1, signals=["msg:hi"], slot_bflds=[0] * 8)
        fresh.slot_bflds[0] = 0b1010          # granted after the handler read
        Player.signal_conf_txn.__wrapped__(_KeyStub(fresh), "msg:hi")
        self.assertEqual(fresh.signals, [])
        self.assertEqual(fresh.slot_bflds[0], 0b1010, "the confirm ate a grant")

    def test_conf_txn_skips_the_write_when_nothing_changed(self):
        fresh = make_player(919, 1, signals=["win:gg"])
        self.assertFalse(Player.signal_conf_txn.__wrapped__(_KeyStub(fresh), "pickup:SK|0"))
        self.assertEqual(fresh.put_count, 0, "unconditional put is the whole bug")

    def test_conf_unmatched_nonmsg_removes_nothing(self):
        p = self._armed_player(916)
        p.signals = ["win:gg"]
        p.signal_conf("pickup:SK|0")
        self.assertEqual(p.signals, ["win:gg"])


class TestBingoTeleporterWrite(NdbTestCase):
    """The bingo update's only Player write. It runs under bingo_lock, which
    no grant transaction takes, so it may not put a whole stale entity."""

    def test_the_write_leaves_slot_bitfields_alone(self):
        fresh = make_player(920, 1, slot_bflds=[0] * 8, bingo_last_tp="sunkenGlades",
                            bingo_prog=[])
        fresh.slot_bflds[0] = 0b1010          # granted after the update read
        Player.save_bingo_txn.__wrapped__(_KeyStub(fresh), [], "forlornRuins")
        self.assertEqual(fresh.bingo_last_tp, "forlornRuins")
        self.assertEqual(fresh.slot_bflds[0], 0b1010, "the bingo update ate a grant")

    def test_the_write_carries_card_progress(self):
        """Progress is mutated in place on bingo_prog, so nothing assigns it to the
        player -- if this write drops it, a board is only as durable as its cache."""
        fresh = make_player(921, 1, bingo_prog=[], bingo_last_tp="")
        prog = [BingoCardProgress(square=i, count=i) for i in range(3)]
        Player.save_bingo_txn.__wrapped__(_KeyStub(fresh), prog, "forlornRuins")
        self.assertEqual([p.count for p in fresh.bingo_prog], [0, 1, 2])
        self.assertEqual(fresh.put_count, 1)


class TestMultiworldSlotsField(NdbTestCase):
    """The multiworld tick extension (2026-07-22, names added 2026-07-23):
    in MW games only, the signals field is ALWAYS present (possibly empty),
    the owner's slot bitfields ride at fixed index 6 as 8 ";"-joined 32-bit
    ints, and player names at index 7 as ";"-joined "{pid}.{name}" pairs.
    Legacy games keep the conditional-signals 5/6-field format bit for bit."""

    def test_empty_player_eight_fields(self):
        p = make_player(931, 1)
        out = p.output(include_slots=True)
        fields = out.split(",")
        self.assertEqual(len(fields), 8)
        self.assertEqual(fields[5], "")  # signals: present but empty
        self.assertEqual(fields[6], "0;0;0;0;0;0;0;0")
        self.assertEqual(fields[7], "")  # names: no parent game here

    def test_signals_and_slots_coexist(self):
        p = make_player(932, 1, signals=["win:gg"])
        p.slot_bflds = [5, 0, 0, 0, 0, 0, 0, 1 << 31]
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(fields[5], "win:gg")
        self.assertEqual(fields[6], "5;0;0;0;0;0;0;%s" % (1 << 31))

    def test_legacy_output_ignores_slot_bits(self):
        # a non-MW game must never grow the extra fields, even if slot bits
        # somehow exist on the entity
        p = make_player(933, 1)
        p.slot_bflds = [1] * 8
        self.assertEqual(p.output(), "0,0,0,,")

    def test_slots_field_has_no_commas(self):
        p = make_player(934, 1)
        p.slot_bflds = [2**32 - 1] * 8
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(len(fields), 8)  # big values must not add fields

    def test_names_field_serves_from_cache(self):
        p = make_player(935, 1)
        Cache.set_names(935, "1.Eiko;2.Player 2")
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(fields[7], "1.Eiko;2.Player 2")

    def test_wire_name_strips_format_chars(self):
        # ,|; would break the tick/signal formats; $#*@ are message color chars
        p = make_player(936, 3)
        p.name = lambda: "E,v|i;l$N#a*m@e  \n"
        self.assertEqual(p.wire_name(), "EvilName")
        p.name = lambda: ",,|$"
        self.assertEqual(p.wire_name(), "Player 3")  # nothing left: fall back

    def test_nickname_overrides_name_on_the_wire(self):
        # AP shadow players (pid K+w) carry a fixed nickname so the names
        # field renders '<K+w>.Archipelago'; unset nickname changes nothing
        p = make_player(937, 3)
        self.assertEqual(p.name(), "Player 3")
        p.nickname = "Archipelago"
        self.assertEqual(p.name(), "Archipelago")
        self.assertEqual(p.wire_name(), "Archipelago")


class TestArchipelagoHintsField(NdbTestCase):
    """Tick field 8 (2026-08-05): answers to the client's own progressive
    hint requests, ";"-joined "{slot}={text}". It is APPENDED ONLY WHEN
    NONEMPTY -- it is the last field, so absence shifts nothing, and every
    multiworld body that predates it stays byte for byte the same."""

    def test_absent_when_the_player_has_no_hints(self):
        p = make_player(940, 1)
        self.assertEqual(len(p.output(include_slots=True).split(",")), 8)
        p.ap_hints = {}
        self.assertEqual(len(p.output(include_slots=True).split(",")), 8)

    def test_present_and_slot_ordered_when_answered(self):
        p = make_player(941, 1)
        p.ap_hints = {"12": "P2 Valley", "3": "Questy Chest 4"}
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(len(fields), 9)
        self.assertEqual(fields[8], "3=Questy Chest 4;12=P2 Valley")
        # the fields the shipped client indexes are untouched
        self.assertEqual(fields[:8], make_player(941, 2).output(include_slots=True).split(","))

    def test_never_rides_a_legacy_game(self):
        # non-multiworld clients index 0-5 and would read a 6th field as
        # signals; AP is multiworld-only, so this can only be belt and braces
        p = make_player(942, 1)
        p.ap_hints = {"3": "P2 Valley"}
        self.assertEqual(p.output(), "0,0,0,,")

    def test_a_blank_answer_is_dropped_rather_than_shown(self):
        p = make_player(943, 1)
        p.ap_hints = {"3": ""}
        self.assertEqual(len(p.output(include_slots=True).split(",")), 8)

    def test_merging_answers_is_idempotent_and_capped(self):
        p = make_player(944, 1)
        key = type("K", (object,), {"get": staticmethod(lambda: p)})()
        merge = Player.set_ap_hints_txn.__wrapped__
        self.assertTrue(merge(key, {3: "P2 Valley"}))
        self.assertFalse(merge(key, {3: "P2 Valley"}))   # no put, no cache bust
        self.assertTrue(merge(key, {3: "P3 Grotto"}))    # a correction lands
        self.assertEqual(p.ap_hints, {"3": "P3 Grotto"})
        for slot in range(100, 130):
            merge(key, {slot: "P2 Valley"})
        self.assertEqual(len(p.ap_hints), 16)

    def test_an_answer_leaves_the_row_only_to_make_room(self):
        # the client merges field 8 and never asks again, so an answer must outlive the next publish
        p = make_player(946, 1)
        key = type("K", (object,), {"get": staticmethod(lambda: p)})()
        merge = Player.set_ap_hints_txn.__wrapped__
        merge(key, {7: "P2 Valley"}, keep={7})
        merge(key, {9: "Chest 11"}, keep={9})
        self.assertEqual(p.ap_hints, {"7": "P2 Valley", "9": "Chest 11"})
        merge(key, {7: "Chest 12"}, keep={7})     # a corrected answer is the newest
        for slot in range(100, 114):
            merge(key, {slot: "P2 Valley"}, keep={slot, 9})
        self.assertEqual(len(p.ap_hints), 16)
        merge(key, {200: "Grotto"}, keep={200, 9})
        self.assertEqual(len(p.ap_hints), 16)
        self.assertNotIn("7", p.ap_hints)          # the oldest not asked for went first
        self.assertEqual(p.ap_hints["9"], "Chest 11")

    def test_answers_carry_no_field_separator(self):
        from ap_models import wire_safe_name
        p = make_player(945, 1)
        p.ap_hints = {"3": wire_safe_name("Ev,il Chest; x=1|2", 60)}
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(len(fields), 9)
        self.assertEqual(fields[8], "3=Ev il Chest x 1 2")


class TestArchipelagoExtraItemsField(NdbTestCase):
    """Tick field 10 (AP): slotless items, ";"-joined "code|id" with % , ; escaped.
    Only when nonempty, dragging 8 (maybe empty) and 9 ("1"/"0") along."""

    WARP = "Warp to Swamp Swim,790,-195,SwampWaterWarp"

    def test_bodies_without_extras_are_unchanged(self):
        p = make_player(950, 1)
        self.assertEqual(p.output(include_slots=True), "0,0,0,,,,0;0;0;0;0;0;0;0,")
        p.ap_hints = {"3": "P2 Valley"}
        self.assertEqual(p.output(include_slots=True), "0,0,0,,,,0;0;0;0;0;0;0;0,,3=P2 Valley")
        p.released = True
        self.assertEqual(p.output(include_slots=True), "0,0,0,,,,0;0;0;0;0;0;0;0,,3=P2 Valley,1")
        p.ap_hints, p.extra_items = {}, []
        self.assertEqual(p.output(include_slots=True), "0,0,0,,,,0;0;0;0;0;0;0;0,,,1")

    def test_field_10_rides_behind_an_empty_8_and_a_zero_9(self):
        p = make_player(951, 1, extra_items=[[0, "EX", "37"], [4, "TW", self.WARP]])
        fields = p.output(include_slots=True).split(",")
        self.assertEqual(len(fields), 11)
        self.assertEqual(fields[8:], [
            "", "0", "EX|37;TW|Warp to Swamp Swim%2C790%2C-195%2CSwampWaterWarp"])

    def test_released_and_hints_keep_their_values(self):
        p = make_player(952, 1, released=True, ap_hints={"3": "P2 Valley"},
                        extra_items=[[0, "SK", "3"]])
        self.assertEqual(p.output(include_slots=True).split(",")[8:],
                         ["3=P2 Valley", "1", "SK|3"])

    def test_escaping_is_reversible_and_percent_goes_first(self):
        p = make_player(953, 1, extra_items=[[0, "SH", "100%;a,b%2C"]])
        field = p.output(include_slots=True).split(",")[10]
        self.assertEqual(field, "SH|100%25%3Ba%2Cb%252C")
        self.assertNotIn(";", field)

    def test_never_rides_a_legacy_game(self):
        p = make_player(954, 1, extra_items=[[0, "EX", "37"]])
        self.assertEqual(p.output(), "0,0,0,,")

    def test_append_adds_only_the_copies_it_lacks(self):
        p = make_player(955, 1)
        self.assertEqual(p.add_extra_items([[2, "EX", "50"], [5, "SK", "0"]]), (2, []))
        self.assertEqual(p.add_extra_items([[2, "EX", "50"], [5, "SK", "0"], [7, "KS", "1"],
                                            [7, "KS", "1"]]), (1, []))
        self.assertEqual([e[0] for e in p.extra_items], [2, 5, 7])
        # the same item at another stream index is the same copy, until there are more of them
        self.assertEqual(p.add_extra_items([[1, "EX", "50"], [8, "KS", "1"]]), (0, []))
        self.assertEqual(p.add_extra_items([[1, "EX", "50"], [9, "EX", "50"]]), (1, []))
        self.assertEqual([e[0] for e in p.extra_items], [2, 5, 7, 9])

    def test_append_refuses_past_the_cap(self):
        p = make_player(956, 1, extra_items=[[0, "EX", "50"]])
        self.assertEqual(p.add_extra_items([[1, "EX", "50"], [2, "SK", "0"], [0, "EX", "50"]], cap=2),
                         (1, [[2, "SK", "0"]]))
        self.assertEqual(len(p.extra_items), 2)

    def test_the_txn_puts_only_when_something_landed(self):
        p = make_player(957, 1)
        txn = Player.add_extra_items_txn.__wrapped__
        self.assertEqual(txn(_KeyStub(p), [[1, "EX", "50"]]), (1, []))
        self.assertEqual(txn(_KeyStub(p), [[1, "EX", "50"]]), (0, []))
        self.assertEqual(p.put_count, 1)


class TestSlotMarking(NdbTestCase):
    def test_mark_check_idempotent(self):
        p = make_player(941, 1)
        self.assertFalse(p.slot_check(17))
        self.assertTrue(p.mark_slot(17))
        self.assertTrue(p.slot_check(17))
        self.assertFalse(p.mark_slot(17))  # already set: caller skips cache bust
        self.assertEqual(p.put_count, 1)
        self.assertTrue(p.mark_slot(255))
        self.assertFalse(p.slot_check(254))

    def test_out_of_range_rejected(self):
        p = make_player(942, 1)
        self.assertFalse(p.mark_slot(256))
        self.assertFalse(p.mark_slot(-1))
        self.assertEqual(p.put_count, 0)


class TestSeedSyncId(unittest.TestCase):
    """The setSeed upload parse: line 1's commas become pipes client-side and
    lines are joined with commas, so segment 0 is the whole first line. The
    caller (netcode_connect) warns on game mismatch in every mode, and on
    player mismatch only in multiworld (teammates sharing one seed file in cloned
    games is normal and harmless)."""

    def _upload(self, first_line, rest=("2|EC|1|Glades", "919772|EX|15|Glades")):
        return ",".join([first_line.replace(",", "|")] + list(rest))

    def test_extracts_sync_id(self):
        up = self._upload("Sync133.2,Standard,Clues|somename")
        self.assertEqual(util.seed_sync_id(up), "133.2")

    def test_untracked_and_empty_seeds_skip(self):
        self.assertIsNone(util.seed_sync_id(self._upload("Standard,Clues|x")))
        self.assertIsNone(util.seed_sync_id(""))
        self.assertIsNone(util.seed_sync_id(None))


class TestMultiworldSeedServing(NdbTestCase):
    """Regression: game 133746 (first live MW game) served every player
    player 1's seed. Web-created params carried cloned=True and
    teams={1: everyone} -- SHARED-mode concepts -- and team_pid collapsed
    every pid to 1. The CLI tests never caught it because CLIMultiOptions
    defaults cloned=False; this test goes through the web json path."""

    def _mw_json(self, players=3):
        return {"players": players, "coopGameMode": "Multiworld",
                "coopGenMode": "cloned", "dedupShared": False, "syncShared": []}

    def test_web_created_mw_params_are_not_cloned(self):
        from seedbuilder.seedparams import MultiplayerOptions
        opts = MultiplayerOptions.from_json(self._mw_json())
        self.assertFalse(opts.cloned)
        self.assertFalse(opts.teams)

    def test_team_pid_guard_survives_bogus_teams(self):
        # params stored before the from_json fix still carry the bad teams
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
        opts = MultiplayerOptions()
        opts.enabled = True
        opts.mode = __import__("enums").MultiplayerGameType.MULTIWORLD
        opts.cloned = True
        opts.teams = {1: [1, 2, 3]}
        params = SeedGenParams(seed="test", players=3, sync=opts)
        for pid in (1, 2, 3):
            self.assertEqual(params.team_pid(pid), pid)

    def test_generate_stores_manifest_zones_per_player(self):
        """Regression (game 133746): placements merge by location across
        players, but manifest pseudo-locs mean different slots per player --
        merging stored player 1's zone for everyone's manifests, so grant
        messages and clues showed the wrong zone ~2/3 of the time."""
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
        from enums import MultiplayerGameType, presets
        from util import is_mw_manifest_loc
        from enums import Variation
        opts = MultiplayerOptions()
        opts.enabled = True
        opts.mode = MultiplayerGameType.MULTIWORLD
        params = SeedGenParams(seed="zonetest", players=2, sync=opts)
        params.logic_paths = presets["Standard"]
        params.variations = [Variation.OPEN_WORLD, Variation.FORCE_TREES]
        # the standard web pool: the UI always sends one (the legacy pool=None
        # default has no cells and cannot complete a multiworld -- noted edge)
        params.item_pool = {"TP|Grove": [1], "TP|Swamp": [1], "TP|Grotto": [1], "TP|Valley": [1],
                            "TP|Sorrow": [1], "TP|Ginso": [1], "TP|Horu": [1], "TP|Forlorn": [1],
                            "HC|1": [12], "EC|1": [15], "AC|1": [33], "RB|0": [3], "RB|1": [3],
                            "RB|6": [3], "RB|9": [1], "RB|10": [1], "RB|11": [1], "RB|12": [1],
                            "RB|13": [3], "RB|15": [3]}
        params.put = lambda *a, **k: None
        self.assertTrue(params.generate())

        # manifest placements must be single-player
        for pl in params.placements:
            if is_mw_manifest_loc(pl.location):
                self.assertEqual(len(set(s.player for s in pl.stuff)), 1,
                                 "manifest loc %s merged across players" % pl.location)

        # and every manifest zone must match the finder-world line's zone
        truth = {}
        for p in (1, 2):
            for (loc, code, id, zone) in params.get_seed_data(p):
                if code == "MW" and not is_mw_manifest_loc(loc):
                    owner, slot, name = id.split(",", 2)
                    truth[(int(owner), int(slot))] = (zone, p)
        checked = 0
        for p in (1, 2):
            for (loc, code, id, zone) in params.get_seed_data(p):
                if code == "MW" and is_mw_manifest_loc(loc):
                    slot = -int(loc) - 2
                    finder = int(id.split(",", 1)[0])
                    self.assertEqual(truth.get((p, slot)), (zone, finder),
                                     "manifest zone mismatch for player %s slot %s" % (p, slot))
                    checked += 1
        self.assertGreater(checked, 0, "no manifests generated; test is vacuous")

    def test_generate_honors_mw_preplacement(self):
        """The web fass path: placements carry world (Stuff.player) and owner
        (Stuff.owner); cross-world ones become MW pickups + manifest entries."""
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams, Placement, Stuff
        from enums import MultiplayerGameType, presets, Variation
        opts = MultiplayerOptions()
        opts.enabled = True
        opts.mode = MultiplayerGameType.MULTIWORLD
        params = SeedGenParams(seed="fasstest", players=2, sync=opts)
        params.logic_paths = presets["Standard"]
        params.variations = [Variation.OPEN_WORLD, Variation.FORCE_TREES]
        params.item_pool = {"TP|Grove": [1], "TP|Swamp": [1], "TP|Grotto": [1], "TP|Valley": [1],
                            "TP|Sorrow": [1], "TP|Ginso": [1], "TP|Horu": [1], "TP|Forlorn": [1],
                            "HC|1": [12], "EC|1": [15], "AC|1": [33], "RB|0": [3], "RB|1": [3],
                            "RB|6": [3], "RB|9": [1], "RB|10": [1], "RB|11": [1], "RB|12": [1],
                            "RB|13": [3], "RB|15": [3]}
        params.placements = [
            # P1's Bash hidden in P2's world; an own-world Ability Cell for P1
            Placement(location="919772", zone="", stuff=[Stuff(code="SK", id="0", player="2", owner="1")]),
            Placement(location="-280256", zone="", stuff=[Stuff(code="AC", id="1", player="1", owner="1")]),
        ]
        params.put = lambda *a, **k: None
        self.assertTrue(params.generate())

        p1 = {loc: (code, id) for (loc, code, id, zone) in params.get_seed_data(1)}
        p2 = {loc: (code, id) for (loc, code, id, zone) in params.get_seed_data(2)}
        self.assertEqual(p1["-280256"], ("AC", "1"))
        code, id = p2["919772"]
        self.assertEqual(code, "MW")
        owner, slot, fcode, fid = id.split(",", 3)
        self.assertEqual((int(owner), fcode, fid), (1, "SK", "0"))
        mcode, mid = p1[str(-(int(slot) + 2))]
        self.assertEqual(mcode, "MW")
        finder, holder, icode, iid = mid.split(",", 3)
        self.assertEqual((int(finder), holder, icode, iid), (2, "", "SK", "0"))

    def test_get_seed_data_serves_each_player_their_world(self):
        from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams, Placement, Stuff
        opts = MultiplayerOptions()
        opts.enabled = True
        opts.mode = __import__("enums").MultiplayerGameType.MULTIWORLD
        opts.cloned = True  # worst case: pre-fix stored params
        opts.teams = {1: [1, 2]}
        params = SeedGenParams(seed="test", players=2, sync=opts, placements=[
            Placement(location="100", zone="Glades", stuff=[
                Stuff(code="SK", id="0", player="1"),
                Stuff(code="EC", id="1", player="2"),
            ]),
            Placement(location="-2", zone="Glades", stuff=[
                Stuff(code="MW", id="2,,SK,50", player="1"),
            ]),
        ])
        p1 = params.get_seed_data(1)
        p2 = params.get_seed_data(2)
        self.assertEqual([(l, c, i) for (l, c, i, z) in p1], [("100", "SK", "0"), ("-2", "MW", "2,,SK,50")])
        self.assertEqual([(l, c, i) for (l, c, i, z) in p2], [("100", "EC", "1")])


class TestDevCacheParity(unittest.TestCase):
    def test_clear_seen_checksum_tolerates_missing_key(self):
        pc = cache_mod.PythonCache()
        pc.clear_seen_checksum((999, 1))  # must not raise (memcached parity)
        pc.set_seen_checksum((999, 1), 1)
        pc.clear_seen_checksum((999, 1))
        self.assertIsNone(pc.get_seen_checksum((999, 1)))

    def test_remove_game_tolerates_missing_keys(self):
        pc = cache_mod.PythonCache()
        pc.set_pos(998, 1, 10, 20)
        pc.remove_game(998)  # only some keys exist: must not raise
        self.assertFalse(pc.get_pos(998))

    def test_remove_game_clears_per_player_keys_too(self):
        """The dev cache keeps have/pos/reach as whole-game maps but items,
        output and seenhash are per-player. A reset has to take both."""
        pc = cache_mod.PythonCache()
        pc.set_have(998, {1: [100]})
        pc.set_items(998, 1, {"HC": 3})
        pc.set_output((998, 1), "tick")
        pc.set_pos(998, 1, 10, 20)
        pc.remove_game(998)
        self.assertFalse(pc.get_have(998))
        self.assertEqual(pc.get_items(998, 1), ({}, {}), "get_items has an empty default")
        self.assertIsNone(pc.get_output((998, 1)))
        self.assertFalse(pc.get_pos(998))
        self.assertFalse([k for k in list(pc.cache) if str(k).startswith("998.")])

    def test_remove_game_leaves_other_games_alone(self):
        """A prefix scan must not let game 99 take game 998's keys with it."""
        pc = cache_mod.PythonCache()
        pc.set_have(99, {1: ["drop me"]})
        pc.set_have(998, {1: ["keep me"]})
        pc.remove_game(99)
        self.assertFalse(pc.get_have(99))
        self.assertEqual(pc.get_have(998), {1: ["keep me"]})


if __name__ == "__main__":
    unittest.main()
