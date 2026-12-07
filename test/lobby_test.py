"""MPWait: the lobby's start/cancel rules, the backdated bingo clock, and the flag.

The lobby cases stub its datastore seams (_load, _waits, _store_go); only GameReset needs the
emulator.

Run from the repo root:  python -m unittest test.lobby_test -v
"""
import json
import unittest
from datetime import datetime, timedelta

import google.auth.credentials
from google.cloud import ndb

import lobby
import main
import models
import ws
from cache import Cache
from models import (BingoCard, BingoCardProgress, BingoEvent, BingoGameData, BingoTeam, Game,
                    Player, User)
from seedbuilder.seedparams import MultiplayerOptions, SeedGenParams
from test.bingo_reroll_test import _FakeNdbClient
from test.ndb_base import EmulatorTestCase, NdbTestCase
from util import utcnow
from web import bingo as bingo_routes
from web.responses import text_resp

GID = 77


class LobbyCase(unittest.TestCase):
    def setUp(self):
        self.seats = [1, 2]
        self.waits = True
        self.broken = False
        self.go = None
        self.stores = []
        self.sent = []
        self.loads = 0
        self.checks = 0
        self._real = (lobby._load, lobby._waits, lobby._store_go, lobby._sender, lobby.GO_DELAY)
        lobby._load = self.load
        lobby._waits = self.check
        lobby._store_go = self.store
        lobby.set_sender(lambda gpid, frame: self.sent.append((gpid[1], frame)))
        lobby._lobbies.clear()
        lobby._quiet.clear()

    def tearDown(self):
        lobby._load, lobby._waits, lobby._store_go, lobby._sender, lobby.GO_DELAY = self._real
        lobby._lobbies.clear()
        lobby._quiet.clear()

    def load(self, game_id):
        self.loads += 1
        if self.broken:
            raise RuntimeError("datastore down")
        if not self.waits:
            return None
        names = {1: "Ana", 2: "Bo", 3: "Cy"}
        return lobby._State(None, None, list(self.seats), names, self.go)

    def check(self, game_id):
        self.checks += 1
        return self.waits and self.go is None

    def store(self, game_id, state, when):
        self.stores.append(when)
        self.go = when
        return when

    def go_ms(self, frame):
        return int(frame[len("wait:"):].split("|")[0])


class LobbyRules(LobbyCase):
    def test_a_game_that_holds_nobody_lets_its_asker_through(self):
        self.waits = False
        self.assertEqual(lobby.ready(GID, 1, True), "wait:0|")
        self.assertEqual(lobby._lobbies, {})

    def test_one_ready_seat_waits(self):
        self.assertEqual(lobby.ready(GID, 1, True), "wait:|1:1:Ana;2:0:Bo")
        self.assertEqual(self.stores, [])

    def test_every_seat_ready_starts_three_seconds_out(self):
        lobby.ready(GID, 1, True)
        reply = lobby.ready(GID, 2, True)
        self.assertEqual(len(self.stores), 1)
        self.assertTrue(2500 < self.go_ms(reply) <= 3000, reply)
        self.assertTrue(reply.endswith("|1:1:Ana;2:1:Bo"))
        # the asker has its reply; everyone else ready is pushed the same frame
        self.assertEqual([pid for pid, _ in self.sent], [1])
        self.assertTrue(2500 < self.go_ms(self.sent[-1][1]) <= 3000)

    def test_backing_out_during_the_countdown_cancels(self):
        lobby.ready(GID, 1, True)
        lobby.ready(GID, 2, True)
        lobby.ready(GID, 2, False)
        self.assertEqual(self.stores[-1], None)
        self.assertEqual(self.sent[-1], (1, "wait:|1:1:Ana;2:0:Bo"))

    def test_a_dropped_socket_cancels_like_backing_out(self):
        lobby.ready(GID, 1, True)
        lobby.ready(GID, 2, True)
        lobby.drop(GID, 2)
        self.assertEqual(self.stores[-1], None)

    def test_a_new_seat_cancels(self):
        lobby.ready(GID, 1, True)
        lobby.ready(GID, 2, True)
        self.seats = [1, 2, 3]
        lobby.changed(GID)
        self.assertEqual(self.stores[-1], None)
        self.assertEqual(self.sent[-1][1], "wait:|1:1:Ana;2:1:Bo;3:0:Cy")

    def test_a_tick_counts_as_ready(self):
        lobby.ready(GID, 1, True)
        lobby.note_tick(GID, 2)
        self.assertEqual(len(self.stores), 1)
        self.assertIsNotNone(self.go)

    def test_older_dlls_alone_start_it_with_their_ticks(self):
        lobby.note_tick(GID, 1)
        self.assertEqual(self.stores, [])
        lobby.note_tick(GID, 2)
        self.assertEqual(len(self.stores), 1)
        self.assertIsNotNone(self.go)

    def test_a_cached_tick_reads_nothing(self):
        lobby.note_tick(GID, 2, cached=True)
        self.assertEqual((self.checks, self.loads, lobby._lobbies), (0, 0, {}))

    def test_a_game_that_holds_nobody_is_checked_once(self):
        self.waits = False
        lobby.note_tick(GID, 1)
        lobby.note_tick(GID, 2)
        self.assertEqual((self.checks, self.loads, lobby._lobbies), (1, 0, {}))

    def test_a_ticked_seat_stays_ready_when_the_waiting_back_out(self):
        lobby.ready(GID, 1, True)
        lobby.note_tick(GID, 2)
        lobby.ready(GID, 1, False)
        self.assertEqual(self.stores[-1], None)
        lobby.ready(GID, 1, True)
        self.assertIsNotNone(self.go)

    def test_a_tick_that_fails_to_settle_is_counted_by_the_next(self):
        lobby.ready(GID, 1, True)
        self.broken = True
        with self.assertLogs(level="ERROR"):
            lobby.note_tick(GID, 2)
        self.broken = False
        lobby.note_tick(GID, 2)
        self.assertIsNotNone(self.go)

    def test_a_lobby_ends_at_its_start(self):
        lobby.GO_DELAY = timedelta(0)
        lobby.note_tick(GID, 1)
        lobby.note_tick(GID, 2)
        self.assertEqual(len(self.stores), 1)
        # a reset clears the stored start
        self.go = None
        lobby.note_tick(GID, 1)
        self.assertEqual(len(self.stores), 1)
        lobby.note_tick(GID, 2)
        self.assertEqual(len(self.stores), 2)

    def test_after_the_start_a_late_player_goes_at_once(self):
        self.go = utcnow() - timedelta(seconds=40)
        reply = lobby.ready(GID, 2, True)
        self.assertTrue(-41000 <= self.go_ms(reply) <= -39000, reply)
        self.assertEqual(self.stores, [])
        self.assertEqual(lobby._lobbies, {})

    def test_start_now_goes_without_the_missing_seat(self):
        lobby.ready(GID, 1, True)
        self.assertTrue(lobby.force(GID))
        self.assertEqual(len(self.stores), 1)
        self.assertTrue(2500 < self.go_ms(self.sent[-1][1]) <= 3000)

    def test_nothing_cancels_start_now(self):
        lobby.ready(GID, 1, True)
        lobby.force(GID)
        lobby.ready(GID, 1, False)
        self.assertEqual(len(self.stores), 1)
        self.assertIsNotNone(self.go)

    def test_the_board_page_sees_who_is_ready(self):
        lobby.ready(GID, 2, True)
        self.assertEqual(lobby.ready_pids(GID), [2])
        self.assertEqual(lobby.ready_pids(GID + 1), [])

    def test_the_last_one_out_leaves_no_lobby_behind(self):
        lobby.ready(GID, 1, True)
        lobby.ready(GID, 1, False)
        self.assertEqual(lobby._lobbies, {})


class ReadyFrame(LobbyCase):
    def test_the_socket_answers_ready_with_the_wait_frame(self):
        self.assertEqual(ws.handle_frame(GID, 1, "ready:1"), ("wait:|1:1:Ana;2:0:Bo", False))
        ws.handle_frame(GID, 1, "ready:0")
        self.assertEqual(lobby.ready_pids(GID), [])


class _WaitingBoard(object):
    def get_json(self, initial=False, players=None):
        return {"cards": [], "teams": {}, "gameId": GID, "mp_wait": True}


class BoardRoutes(LobbyCase):
    """The real bingo routes around the lobby, every read under them stubbed."""

    @classmethod
    def setUpClass(cls):
        creds = google.auth.credentials.AnonymousCredentials()
        cls.ndb_client = ndb.Client(project="unit-test", credentials=creds)

    def setUp(self):
        super().setUp()
        ctx = self.ndb_client.context()
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        for owner, name in [(models, "client"), (bingo_routes, "_bingo_add_player_inner"),
                            (bingo_routes, "_bingo_remove_player_inner")]:
            self.addCleanup(setattr, owner, name, getattr(owner, name))
        for model, name in [(BingoGameData, "with_id"), (User, "get")]:
            self.addCleanup(setattr, model, name, model.__dict__[name])
        self.addCleanup(setattr, main.app, "secret_key", main.app.secret_key)
        main.app.secret_key = main.app.secret_key or "lobby-test"
        models.client = _FakeNdbClient()
        BingoGameData.with_id = staticmethod(lambda gid: _WaitingBoard())
        User.get = staticmethod(lambda: None)
        self.client = main.app.test_client()

    def test_both_board_fetches_say_who_is_ready(self):
        lobby.ready(GID, 1, True)
        Cache.set_latest_bingo_game("lobbywatcher", GID)
        paths = ["/bingo/game/%s/fetch?first=1" % GID, "/bingo/userboard/lobbywatcher/fetch/%s" % GID]
        for path in paths:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertEqual(json.loads(res.get_data(as_text=True)).get("ready"), [1], path)

    def test_a_lobby_failure_never_fails_a_join_or_a_removal(self):
        lobby.ready(GID, 1, True)
        bingo_routes._bingo_add_player_inner = lambda gid, pid: text_resp("seated")
        bingo_routes._bingo_remove_player_inner = lambda gid, pid: text_resp("removed")
        self.broken = True
        answers = [("/bingo/game/%s/add/2" % GID, "seated"), ("/bingo/game/%s/remove/2" % GID, "removed")]
        for path, body in answers:
            with self.assertLogs(level="ERROR"):
                res = self.client.get(path)
            self.assertEqual((res.status_code, res.get_data(as_text=True)), (200, body), path)


class GameReset(EmulatorTestCase):
    GID = 77003

    def setUp(self):
        super().setUp()
        lobby._lobbies.clear()
        self.addCleanup(lobby._lobbies.clear)

    def test_a_reset_game_holds_its_players_again(self):
        params = SeedGenParams(id=77004, seed="reset", players=2,
                               sync=MultiplayerOptions(mp_wait=True))
        Game(id=self.GID, players=[], params=params.put(), has_history=False,
             go_time=utcnow() - timedelta(minutes=5)).put()
        self.assertTrue(lobby.ready(self.GID, 1, True).startswith("wait:-"))
        Game.get_by_id(self.GID, use_cache=False).reset()
        self.assertEqual(lobby.ready(self.GID, 1, True), "wait:|1:1:Player 1;2:0:Player 2")


def board(**fields):
    cards = [BingoCard(name="Goal%s" % i, goal_type="int", target=99, square=i) for i in range(25)]
    p1 = Player(id="58.1", bingo_prog=[BingoCardProgress(square=i) for i in range(25)], signals=[])
    bgd = BingoGameData(id="58", board=cards, bingo_count=3, game=ndb.Key("Game", 58),
                        teams=[BingoTeam(captain=p1.key, teammates=[])], **fields)
    bgd.get_players = lambda: [p1]
    bgd.put = lambda *a, **k: None
    return bgd


class BoardClock(NdbTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, Player, "save_bingo_txn", Player.__dict__["save_bingo_txn"])
        Player.save_bingo_txn = staticmethod(lambda pkey, prog, tp: True)

    def test_the_first_report_backdates_the_clock_by_its_run_time(self):
        bgd = board()
        bgd.update({"Goal0": {"value": 1}}, 1, 58, "90000")
        ago = (utcnow() - bgd.start_time).total_seconds()
        self.assertTrue(89 < ago < 92, ago)

    def test_a_report_without_a_run_time_starts_the_clock_now(self):
        bgd = board()
        bgd.update({"Goal0": {"value": 1}}, 1, 58)
        self.assertTrue((utcnow() - bgd.start_time).total_seconds() < 2)

    def test_the_clock_never_starts_before_the_board_existed(self):
        created = utcnow() - timedelta(seconds=30)
        bgd = board(event_log=[BingoEvent(event_type="misccreated", timestamp=created)])
        bgd.update({"Goal0": {"value": 1}}, 1, 58, str(3600 * 1000))
        self.assertEqual(bgd.start_time, created)

    def test_a_run_time_that_is_not_a_number_starts_the_clock_now(self):
        now = datetime(2026, 7, 20, 12, 0, 0)
        self.assertEqual(board().backdated_start(now, "soon"), now)

    def test_a_waiting_board_ignores_reports_until_its_start(self):
        bgd = board(mp_wait=True)
        bgd.update({"Goal0": {"value": 1}}, 1, 58, "5000")
        self.assertIsNone(bgd.start_time)

    def test_a_waiting_board_says_so_until_it_starts(self):
        bgd = board(mp_wait=True)
        bgd.creator = None
        self.assertTrue(bgd.get_json().get("mp_wait"))
        bgd.start_time = utcnow()
        self.assertNotIn("mp_wait", bgd.get_json())


class Flag(NdbTestCase):
    def test_the_option_needs_more_than_one_player(self):
        self.assertTrue(MultiplayerOptions.from_json({"players": 2, "mpWait": True}).mp_wait)
        self.assertFalse(MultiplayerOptions.from_json({"players": 1, "mpWait": True}).mp_wait)
        self.assertFalse(MultiplayerOptions.from_json({"players": 2}).mp_wait)

    def test_the_flag_line_carries_it(self):
        params = SeedGenParams(is_plando=True, plando_flags=["OpenWorld"], seed="s",
                               sync=MultiplayerOptions(mp_wait=True))
        self.assertEqual(params.flag_line(), "OpenWorld,MPWait|s")
        self.assertEqual(params.plando_flags, ["OpenWorld"])

    def test_no_flag_but_the_sync_id_may_start_with_sync(self):
        # the client reads any such flag as the Sync id
        self.assertFalse("MPWait".lower().startswith("sync"))


if __name__ == "__main__":
    unittest.main()
