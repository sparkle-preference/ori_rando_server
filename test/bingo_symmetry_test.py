"""Symmetry squares: settled in order on a report, and never before one.

Run from the repo root:  python3 -m unittest test.bingo_symmetry_test -v
"""
import logging
import unittest
from datetime import datetime

from google.cloud import ndb

from models import BingoCard, BingoCardProgress, BingoGameData, BingoTeam, Player
from test.bingo_reroll_test import GID
from test.bingo_seat_test import _SeatHarness
from test.ndb_base import NdbTestCase


def sym(name, square):
    return BingoCard(name=name, goal_type="bool", square=square, meta=True)


def held(board):
    return {c.name for c in board if c.completed_by}


def quiet_logs(tc):
    tc.addCleanup(logging.disable, logging.root.manager.disable)
    logging.disable(logging.CRITICAL)


def stub_player_txns(tc):
    for name in ("signal_send_txn", "save_bingo_txn"):
        tc.addCleanup(setattr, Player, name, Player.__dict__[name])
    Player.signal_send_txn = staticmethod(lambda pkey, signal: True)
    Player.save_bingo_txn = staticmethod(lambda pkey, prog, tp: True)


class SymmetryUpdateTestCase(NdbTestCase):
    def setUp(self):
        super(SymmetryUpdateTestCase, self).setUp()
        quiet_logs(self)
        stub_player_txns(self)

    def game(self, **squares):
        player = Player(id="%s.1" % GID, bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
        player.put = lambda *a, **k: None
        bgd = BingoGameData(id=GID, game=ndb.Key("Game", GID), bingo_count=5, lockout=False,
                            start_time=datetime(2026, 7, 20, 12, 0, 0))
        bgd.board = [BingoCard(name="S%d" % i, goal_type="bool", square=i) for i in range(25)]
        for name, square in squares.items():
            bgd.board[square] = sym(name, square)
        bgd.teams = [BingoTeam(captain=player.key, teammates=[])]
        bgd.players = [player.key]
        bgd.get_players = lambda: [player]
        bgd.put = lambda *a, **k: None
        bgd.archive_evlog = lambda gid: 0
        bgd.get_json = lambda initial=False, players=None: {}
        return bgd

    def report(self, bgd, done):
        bgd.update({"S%d" % i: {"value": i in done} for i in range(25)}, 1, GID)

    def test_the_off_center_square_breaks_the_center_ones_symmetry(self):
        bgd = self.game(VertSym=12, HorizSym=11)
        self.report(bgd, set())
        self.assertEqual(held(bgd.board), {"HorizSym"})
        self.assertFalse([e for e in bgd.event_log if e.square == 12], "the center square flickered")

    def test_either_one_can_take_the_center(self):
        bgd = self.game(HorizSym=12, VertSym=7)
        self.report(bgd, set())
        self.assertEqual(held(bgd.board), {"VertSym"})

    def test_a_board_symmetric_both_ways_holds_both(self):
        bgd = self.game(VertSym=12, HorizSym=11)
        self.report(bgd, {13})
        self.assertEqual(held(bgd.board), {"S13", "HorizSym", "VertSym"})
        self.assertEqual(bgd.teams[0].score, 3)


class JoinTestCase(_SeatHarness):
    def test_joining_completes_nothing(self):
        quiet_logs(self)
        stub_player_txns(self)
        board = [BingoCard(name="S%d" % i, goal_type="bool", square=i) for i in range(25)]
        board[12], board[11] = sym("VertSym", 12), sym("HorizSym", 11)
        bingo = BingoGameData(id=GID, board=board, meta=True, game=ndb.Key("Game", GID), difficulty="normal")
        joined = []

        def init_player(pid):
            p = Player(id="%s.%s" % (GID, pid), bingo_prog=[BingoCardProgress(square=i) for i in range(25)])
            p.put = lambda *a, **k: None
            joined.append(p)
            return p
        bingo.init_player = init_player
        bingo.get_players = lambda: joined
        bingo.get_seed = lambda pid: "seed"
        bingo.get_json = lambda initial=False, players=None: {}
        bingo.put = lambda *a, **k: None
        self.bingo = bingo
        self.assertEqual(self.add(1).status_code, 200)
        self.assertEqual(held(bingo.board), set())


if __name__ == "__main__":
    unittest.main()
