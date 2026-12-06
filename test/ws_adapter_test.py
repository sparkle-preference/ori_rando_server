"""Tests for the websocket transport adapter (ws.py); session_golden_test pins the layer below.

Frame parsing, request.form-style payloads, the reply/close protocol and the connection
gauge/limit. netcode.tick is stubbed: no datastore, no sockets.

Run from the repo root:  python -m unittest test.ws_adapter_test -v
"""
import os
import unittest
from contextlib import contextmanager
from threading import Event, Thread

import google.auth.credentials
from google.cloud import ndb

import netcode
import ws
from models import Game
from simple_websocket import ConnectionClosed


class StubTick(object):
    """save/restore stub for netcode.tick recording the payload it got."""

    def __init__(self, status=200, body="0,0,0,,,"):
        self.status = status
        self.body = body
        self.calls = []

    def __call__(self, game_id, player_id, payload):
        self.calls.append((game_id, player_id, dict(payload)))
        return self.status, self.body


class HandleFrameTests(unittest.TestCase):
    def setUp(self):
        self._real_tick = netcode.tick

    def tearDown(self):
        netcode.tick = self._real_tick

    def test_tick_frame_replies_with_prefixed_body_verbatim(self):
        # commas, pipes and colons in the body must pass through untouched
        body = "1027,3,512,17x2;100_-70x1,,msg:@hi@|win:done,4|8,1.name;2.other"
        netcode.tick = StubTick(200, body)
        reply, close = ws.handle_frame(1, 2, "tick:x=1&y=2")
        self.assertEqual(reply, "tick:" + body)
        self.assertFalse(close)

    def test_tick_payload_parses_like_request_form(self):
        stub = netcode.tick = StubTick()
        frame = "tick:x=189.5&y=-210.2&version=4.2.2&seen_0=4294967295&have_0=0&have_1="
        ws.handle_frame(3, 4, frame)
        (gid, pid, payload), = stub.calls
        self.assertEqual((gid, pid), (3, 4))
        self.assertEqual(payload, {
            "x": "189.5", "y": "-210.2", "version": "4.2.2",
            "seen_0": "4294967295", "have_0": "0", "have_1": "",  # blanks kept
        })

    def test_failing_tick_errs_and_closes(self):
        netcode.tick = StubTick(412, "412")
        reply, close = ws.handle_frame(1, 2, "tick:x=1&y=2")
        self.assertEqual(reply, "err:tick:412")
        self.assertTrue(close)

    def test_unknown_kind_errs_without_closing(self):
        netcode.tick = StubTick()
        for frame in ("bogus:stuff", "tick", ""):  # prefix-less "tick" is not a tick
            reply, close = ws.handle_frame(1, 2, frame)
            self.assertTrue(reply.startswith("err:"), frame)
            self.assertFalse(close, frame)
        self.assertEqual(netcode.tick.calls, [])

    def test_empty_tick_body_still_dispatches(self):
        stub = netcode.tick = StubTick()
        reply, close = ws.handle_frame(1, 2, "tick:")
        self.assertEqual(stub.calls[0][2], {})
        self.assertFalse(close)


class GoalsFrameTests(unittest.TestCase):
    """goals: asks what this player's board tracks; the 4.3 seed file stopped
    carrying the Goals line, so this channel is the only source."""

    def setUp(self):
        self._goals = netcode.goals
        self.answer = (200, "Goals:DrownFrog,CoreSkip/Journey:COUNT")
        netcode.goals = lambda gid, pid: self.answer

    def tearDown(self):
        netcode.goals = self._goals

    def test_a_board_answers_with_its_line(self):
        reply, close = ws.handle_frame(1, 2, "goals:")
        self.assertEqual(reply, "goals:Goals:DrownFrog,CoreSkip/Journey:COUNT")
        self.assertFalse(close)

    def test_no_board_is_an_err_frame_and_the_socket_lives(self):
        self.answer = (404, "Bingo game 1 not found")
        reply, close = ws.handle_frame(1, 2, "goals:")
        self.assertEqual(reply, "err:goals:404")
        self.assertFalse(close)


class AreasFrameTests(unittest.TestCase):
    """areas:<sha256> asks whether the client's logic file is current: "ok"
    on a match, the whole file otherwise (clients ignore small bodies, so
    the stub serves at production size)."""

    AREAS = "sl: SunkenGladesRunaway\n" * 500

    def setUp(self):
        self._cache = ws.Cache
        test = self

        class _Cache(object):
            def get_areas(self):
                return test.AREAS
        ws.Cache = _Cache()

    def tearDown(self):
        ws.Cache = self._cache

    def _hash(self):
        import hashlib
        return hashlib.sha256(self.AREAS.encode()).hexdigest()

    def test_matching_hash_gets_ok(self):
        reply, close = ws.handle_frame(1, 2, "areas:" + self._hash())
        self.assertEqual(reply, "areas:ok")
        self.assertFalse(close)

    def test_stale_hash_gets_the_whole_file(self):
        reply, close = ws.handle_frame(1, 2, "areas:none")
        self.assertEqual(reply, "areas:" + self.AREAS)
        self.assertFalse(close)

    def test_uppercase_hash_still_matches(self):
        reply, _ = ws.handle_frame(1, 2, "areas:" + self._hash().upper())
        self.assertEqual(reply, "areas:ok")


class RecordingStub(object):
    """save/restore stub for any netcode handler; returns (status, body)."""

    def __init__(self, status=200, body="ok"):
        self.status = status
        self.body = body
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.status, self.body


class ChannelFrameTests(unittest.TestCase):
    """The v2 frame vocabulary (found/bingo/conf/seed/complete). Server-side
    only until the next dll crack; old clients never send these."""

    def setUp(self):
        self._saved = {name: getattr(netcode, name) for name in
                       ("found_pickup", "bingo_update", "signal_callback", "connect", "game_complete")}

    def tearDown(self):
        for name, fn in self._saved.items():
            setattr(netcode, name, fn)

    def test_found_frame_parses_and_acks_with_token(self):
        stub = netcode.found_pickup = RecordingStub(200, "200")
        frame = "found:17|zone=sunkenGlades&remove|919772|RB|12"
        reply, close = ws.handle_frame(3, 4, frame)
        self.assertEqual(reply, "foundack:17|200")
        self.assertFalse(close)
        (gid, pid, coords, kind, id_, payload), = stub.calls
        self.assertEqual((gid, pid, coords, kind, id_), (3, 4, "919772", "RB", "12"))
        self.assertEqual(payload["zone"], "sunkenGlades")
        self.assertIn("remove", payload)  # flag-by-presence survives

    def test_found_id_parses_greedily(self):
        # TW ids carry commas and can carry pipes-adjacent chars; id is last
        stub = netcode.found_pickup = RecordingStub(200, "200")
        ws.handle_frame(3, 4, "found:1||919772|TW|Warp to Stomp Tree Roof,917,-70")
        self.assertEqual(stub.calls[0][4], "Warp to Stomp Tree Roof,917,-70")
        self.assertEqual(stub.calls[0][5], {})

    def test_found_status_rides_the_ack(self):
        netcode.found_pickup = RecordingStub(410, "410")
        reply, close = ws.handle_frame(3, 4, "found:9||1|TP|Glades")
        self.assertEqual(reply, "foundack:9|410")
        self.assertFalse(close)  # per-pickup problems never kill the transport

    def test_found_malformed_errs_without_dispatch(self):
        stub = netcode.found_pickup = RecordingStub()
        reply, close = ws.handle_frame(3, 4, "found:no-pipes-here")
        self.assertEqual(reply, "err:found:malformed")
        self.assertFalse(close)
        self.assertEqual(stub.calls, [])

    def test_bingo_frame_always_acks(self):
        stub = netcode.bingo_update = RecordingStub(200, "200")
        reply, close = ws.handle_frame(3, 4, "bingo:bingoData=%7B%22a%22%3A1%7D&version=4.2.4")
        self.assertEqual(reply, "bingoack:200")
        self.assertEqual(stub.calls[0][2]["bingoData"], '{"a":1}')

    def test_bingo_failure_acks_status(self):
        netcode.bingo_update = RecordingStub(503, "503")
        reply, close = ws.handle_frame(3, 4, "bingo:bingoData=x")
        self.assertEqual(reply, "bingoack:503")
        self.assertFalse(close)

    def test_conf_dispatches_silently(self):
        stub = netcode.signal_callback = RecordingStub(200, "cleared")
        reply, close = ws.handle_frame(3, 4, "conf:win:$Finished in 1st place!")
        self.assertIsNone(reply)
        # the signal keeps its own colons intact
        self.assertEqual(stub.calls[0][2], "win:$Finished in 1st place!")

    def test_seed_dispatches_silently(self):
        stub = netcode.connect = RecordingStub(200, "ok")
        reply, close = ws.handle_frame(3, 4, "seed:seed=Sync3.4%2CStandard%7C123&version=4.2.4")
        self.assertIsNone(reply)
        self.assertEqual(stub.calls[0][2]["seed"], "Sync3.4,Standard|123")

    def test_complete_acks_with_status(self):
        # acked so clients can resend until heard (134478's stranded release)
        stub = netcode.game_complete = RecordingStub(200, "ok")
        reply, close = ws.handle_frame(3, 4, "complete:")
        self.assertEqual(reply, "completeack:200")
        self.assertFalse(close)
        self.assertEqual(stub.calls, [(3, 4)])

    def test_complete_ack_carries_dead_game_status(self):
        netcode.game_complete = RecordingStub(412, "412")
        reply, close = ws.handle_frame(3, 4, "complete:")
        self.assertEqual(reply, "completeack:412")
        self.assertFalse(close)  # any ack stops the client's retries


class FakeConn(object):
    """Scripted socket: receive() pops frames, then simulates a client close."""

    def __init__(self, frames):
        self.frames = list(frames)
        self.sent = []
        self.closed = None

    def receive(self, timeout=None):
        if not self.frames:
            raise ConnectionClosed(1000, "client gone")
        return self.frames.pop(0)

    def send(self, data):
        self.sent.append(data)

    def close(self, reason=None, message=None):
        self.closed = (reason, message)


class RunConnectionTests(unittest.TestCase):
    """Runs inside a real ndb context, like prod: the connection loop clears
    the ambient context's cache per frame (contexts can't nest per thread)."""

    @classmethod
    def setUpClass(cls):
        creds = google.auth.credentials.AnonymousCredentials()
        cls.ndb_client = ndb.Client(project="unit-test", credentials=creds)

    def setUp(self):
        self._ctx = self.ndb_client.context()
        self._ctx.__enter__()
        self._real_tick = netcode.tick
        self._real_limit = ws.WS_CONN_LIMIT
        self.assertEqual(ws._conns, 0)  # tests must leave the gauge clean

    def tearDown(self):
        netcode.tick = self._real_tick
        ws.WS_CONN_LIMIT = self._real_limit
        self._ctx.__exit__(None, None, None)

    def test_frames_replied_and_gauge_restored(self):
        netcode.tick = StubTick(200, "ok")
        conn = FakeConn(["tick:x=1&y=2", "tick:x=3&y=4"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.sent, ["tick:ok", "tick:ok"])
        self.assertEqual(ws._conns, 0)

    def test_bytes_frames_are_decoded(self):
        netcode.tick = StubTick(200, "ok")
        conn = FakeConn([b"tick:x=1&y=2"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.sent, ["tick:ok"])

    def test_dead_game_sends_err_and_stops(self):
        netcode.tick = StubTick(412, "412")
        conn = FakeConn(["tick:x=1&y=2", "tick:never=processed"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.sent, ["err:tick:412"])
        self.assertEqual(len(netcode.tick.calls), 1)
        self.assertEqual(ws._conns, 0)

    def test_at_limit_rejects_with_1013_and_leaves_gauge(self):
        ws.WS_CONN_LIMIT = 0
        conn = FakeConn(["tick:x=1&y=2"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.closed[0], 1013)
        self.assertEqual(conn.sent, [])
        self.assertEqual(ws._conns, 0)

    def test_handler_exception_drops_frame_but_keeps_connection(self):
        # parity with http: a failed tick is one 500, not transport death
        calls = []

        def flaky(gid, pid, payload):
            calls.append(payload)
            if len(calls) == 1:
                raise RuntimeError("kaboom")
            return 200, "recovered"
        netcode.tick = flaky
        conn = FakeConn(["tick:x=1&y=2", "tick:x=3&y=4"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.sent, ["tick:recovered"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(ws._conns, 0)

    def test_a_failed_handler_still_acks(self):
        def boom(*a, **k):
            raise RuntimeError("kaboom")
        for name in ("found_pickup", "bingo_update", "game_complete"):
            self.addCleanup(setattr, netcode, name, getattr(netcode, name))
            setattr(netcode, name, boom)
        conn = FakeConn(["found:7|zone=x|123|SK|0", "bingo:bingoData=%7B%7D", "complete:"])
        ws.run_connection(conn, 1, 2)
        self.assertEqual(conn.sent, ["foundack:7|500", "bingoack:500", "completeack:500"])
        self.assertEqual(ws._conns, 0)


if __name__ == "__main__":
    unittest.main()


class _FakeResponse(object):
    """Enough of urlopen's return value for _ice_config."""

    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@contextmanager
def _relay_configured(urlopen):
    """A configured relay whose fetches go to `urlopen` instead of the network."""
    real = ws.urlopen
    ws.urlopen = urlopen
    os.environ["TURN_CREDENTIALS_URL"] = "https://relay.invalid/turn/credentials"
    os.environ["TURN_CREDENTIALS_TOKEN"] = "token"
    try:
        yield
    finally:
        ws.urlopen = real
        del os.environ["TURN_CREDENTIALS_URL"]
        del os.environ["TURN_CREDENTIALS_TOKEN"]


class _SeatKey(object):
    def __init__(self, pid):
        self._id = pid

    def id(self):
        return self._id


class _SeatGame(object):
    def __init__(self, gid, pids):
        self.players = [_SeatKey("%s.%s" % (gid, pid)) for pid in pids]


class GhostSignallingTests(unittest.TestCase):
    """The relay half: opting in, the roster, and passing one blob to one peer.
    No datastore: signaling lives in the live socket registry, so it is single-instance only."""
    SEATED = {7: (1, 2, 3)}

    def setUp(self):
        self._clear()
        real = Game.__dict__["with_id"]
        Game.with_id = staticmethod(lambda gid: _SeatGame(gid, self.SEATED[gid]) if gid in self.SEATED else None)
        self.addCleanup(setattr, Game, "with_id", real)
        self.addCleanup(self._clear)

    def _clear(self):
        ws._socks.clear()
        ws._ghosts.clear()
        ws._ghost_relayed.clear()
        ws._ice_cache.clear()
        ws._ice_fetching.clear()

    def _join(self, game_id, player_id):
        """Register a fake socket and opt it in, returning the socket."""
        conn = FakeConn([])
        ws._register((game_id, player_id), conn)
        ws.handle_frame(game_id, player_id, "ghosts:1")
        return conn

    def test_joining_reports_yourself_as_host(self):
        self._join(7, 3)
        reply, close = ws.handle_frame(7, 3, "ghosts:1")
        self.assertEqual(reply, "ghosts:3:3")
        self.assertFalse(close)

    def test_lowest_player_id_hosts(self):
        self._join(7, 9)
        self._join(7, 2)
        reply, _ = ws.handle_frame(7, 5, "ghosts:1")
        self.assertEqual(reply, "ghosts:2:2,5,9")

    def test_other_games_do_not_share_a_roster(self):
        self._join(7, 1)
        conn = FakeConn([])
        ws._register((8, 4), conn)
        reply, _ = ws.handle_frame(8, 4, "ghosts:1")
        self.assertEqual(reply, "ghosts:4:4")

    def test_leaving_updates_the_others(self):
        stayer = self._join(7, 1)
        self._join(7, 2)
        stayer.sent = []
        ws.handle_frame(7, 2, "ghosts:0")
        self.assertIn("ghosts:1:1", stayer.sent)

    def test_disconnect_updates_the_others(self):
        stayer = self._join(7, 1)
        leaver_conn = FakeConn([])
        ws._register((7, 2), leaver_conn)
        ws.handle_frame(7, 2, "ghosts:1")
        stayer.sent = []
        ws._unregister((7, 2), leaver_conn)
        self.assertIn("ghosts:1:1", stayer.sent)

    def test_description_reaches_the_named_peer_only(self):
        self._join(7, 1)
        target = self._join(7, 2)
        bystander = self._join(7, 3)
        target.sent = []
        bystander.sent = []
        reply, _ = ws.handle_frame(7, 1, "ghost:2:offer|BLOB")
        self.assertIsNone(reply)
        self.assertEqual(target.sent, ["ghost:1:offer|BLOB"])
        self.assertEqual(bystander.sent, [])

    def test_payload_is_relayed_verbatim_including_colons(self):
        self._join(7, 1)
        target = self._join(7, 2)
        target.sent = []
        ws.handle_frame(7, 1, "ghost:2:answer|a=b:c:d")
        self.assertEqual(target.sent, ["ghost:1:answer|a=b:c:d"])

    def test_cannot_relay_without_joining(self):
        conn = FakeConn([])
        ws._register((7, 1), conn)
        self._join(7, 2)
        reply, _ = ws.handle_frame(7, 1, "ghost:2:offer|BLOB")
        self.assertEqual(reply, "err:ghost:notjoined")

    def test_relay_to_someone_who_has_not_joined_errs(self):
        self._join(7, 1)
        conn = FakeConn([])
        ws._register((7, 2), conn)
        reply, _ = ws.handle_frame(7, 1, "ghost:2:offer|BLOB")
        self.assertEqual(reply, "err:ghost:away")

    def test_relay_to_an_absent_peer_errs(self):
        self._join(7, 1)
        reply, _ = ws.handle_frame(7, 1, "ghost:99:offer|BLOB")
        self.assertEqual(reply, "err:ghost:away")

    def test_malformed_relay_errs(self):
        self._join(7, 1)
        self.assertEqual(ws.handle_frame(7, 1, "ghost:nonsense")[0], "err:ghost:malformed")
        self.assertEqual(ws.handle_frame(7, 1, "ghost:abc:BLOB")[0], "err:ghost:malformed")

    def test_the_unreachable_peer_is_marked_not_the_reporter(self):
        self._join(7, 1)
        self._join(7, 2)
        ws.handle_frame(7, 1, "ghostice:2")
        self.assertIn((7, 2), ws._ghost_relayed)
        self.assertNotIn((7, 1), ws._ghost_relayed)

    def test_a_host_reporting_every_peer_keeps_hosting(self):
        self._join(7, 1)
        self._join(7, 2)
        self._join(7, 3)
        ws.handle_frame(7, 1, "ghostice:2")
        ws.handle_frame(7, 1, "ghostice:3")
        self.assertEqual(ws._ghost_roster(7)[0], 1)

    def test_a_host_everyone_reports_stops_hosting(self):
        self._join(7, 1)
        self._join(7, 2)
        self._join(7, 3)
        ws.handle_frame(7, 2, "ghostice:1")
        ws.handle_frame(7, 3, "ghostice:1")
        self.assertEqual(ws._ghost_roster(7)[0], 2)

    def test_the_lowest_id_still_hosts_when_everyone_is_relayed(self):
        self._join(7, 1)
        self._join(7, 2)
        ws.handle_frame(7, 1, "ghostice:2")
        ws.handle_frame(7, 2, "ghostice:1")
        self.assertEqual(ws._ghost_roster(7)[0], 1)

    def test_the_new_host_is_told(self):
        successor = self._join(7, 2)
        self._join(7, 1)
        successor.sent = []
        ws.handle_frame(7, 2, "ghostice:1")
        self.assertIn("ghosts:2:1,2", successor.sent)

    def test_marking_a_peer_who_is_not_here_does_nothing(self):
        self._join(7, 1)
        ws.handle_frame(7, 1, "ghostice:99")
        self.assertNotIn((7, 99), ws._ghost_relayed)

    def test_relay_config_needs_joining(self):
        conn = FakeConn([])
        ws._register((7, 1), conn)
        self.assertEqual(ws.handle_frame(7, 1, "ghostice:2")[0], "err:ghostice:notjoined")

    def test_malformed_relay_request_errs(self):
        self._join(7, 1)
        self.assertEqual(ws.handle_frame(7, 1, "ghostice:")[0], "err:ghostice:malformed")
        self.assertEqual(ws.handle_frame(7, 1, "ghostice:abc")[0], "err:ghostice:malformed")

    def test_no_configured_relay_errs(self):
        self._join(7, 1)
        self._join(7, 2)
        self.assertEqual(ws.handle_frame(7, 1, "ghostice:2")[0], "err:ghostice:unavailable")

    def test_leaving_clears_the_relay_mark(self):
        self._join(7, 1)
        self._join(7, 2)
        ws.handle_frame(7, 1, "ghostice:2")
        ws.handle_frame(7, 2, "ghosts:0")
        self.assertNotIn((7, 2), ws._ghost_relayed)

    def test_disconnect_clears_the_relay_mark(self):
        self._join(7, 1)
        conn = FakeConn([])
        ws._register((7, 2), conn)
        ws.handle_frame(7, 2, "ghosts:1")
        ws.handle_frame(7, 1, "ghostice:2")
        ws._unregister((7, 2), conn)
        self.assertNotIn((7, 2), ws._ghost_relayed)

    def test_relay_config_is_fetched_once_and_cached(self):
        self._join(7, 1)
        self._join(7, 2)
        calls = []

        def fake_urlopen(request, timeout=None):
            calls.append(request.full_url)
            return _FakeResponse(b'{"urls": ["turn:198.51.100.7:3478?transport=udp"]}')

        with _relay_configured(fake_urlopen):
            first, _ = ws.handle_frame(7, 1, "ghostice:2")
            second, _ = ws.handle_frame(7, 2, "ghostice:1")

        self.assertEqual(first, 'ice:{"urls": ["turn:198.51.100.7:3478?transport=udp"]}')
        self.assertEqual(second, first)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith("?name=g7"))

    def test_players_asking_together_share_one_fetch(self):
        self._join(7, 1)
        self._join(7, 2)
        calls = []
        started, release = Event(), Event()

        def slow_urlopen(request, timeout=None):
            calls.append(request.full_url)
            started.set()
            release.wait(5)
            return _FakeResponse(b'{"urls": ["turn:198.51.100.7:3478?transport=udp"]}')

        replies = {}

        def ask(pid, peer):
            replies[pid] = ws.handle_frame(7, pid, "ghostice:%s" % peer)[0]

        with _relay_configured(slow_urlopen):
            first = Thread(target=ask, args=(1, 2))
            first.start()
            started.wait(5)
            second = Thread(target=ask, args=(2, 1))
            second.start()
            release.set()
            first.join(5)
            second.join(5)

        self.assertEqual(len(calls), 1)
        self.assertEqual(replies[1], 'ice:{"urls": ["turn:198.51.100.7:3478?transport=udp"]}')
        self.assertEqual(replies[2], replies[1])

    def test_a_failed_fetch_errs_rather_than_raising(self):
        self._join(7, 1)
        self._join(7, 2)

        def boom(request, timeout=None):
            raise IOError("relay is down")

        with _relay_configured(boom):
            reply, close = ws.handle_frame(7, 1, "ghostice:2")

        self.assertEqual(reply, "err:ghostice:unavailable")
        self.assertFalse(close)

    def test_relay_config_is_only_for_a_player_of_a_real_game(self):
        self._join(7, 1)
        self._join(7, 4)
        self._join(8, 1)
        self._join(8, 2)
        calls = []

        def fake_urlopen(request, timeout=None):
            calls.append(request.full_url)
            return _FakeResponse(b'{"urls": []}')

        with _relay_configured(fake_urlopen):
            self.assertEqual(ws.handle_frame(8, 1, "ghostice:2")[0], "err:ghostice:notingame")
            self.assertEqual(ws.handle_frame(7, 4, "ghostice:1")[0], "err:ghostice:notingame")
        self.assertEqual(calls, [])
        self.assertEqual(ws._ghost_relayed, set())
