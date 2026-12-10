"""Bingo test harnesses that need no hypothesis, so the unit tier can use them too."""
import logging
from datetime import datetime

from google.cloud import ndb

from models import CORNERS, BingoCard, BingoCardProgress, BingoGameData, BingoTeam, Player

UPDATE_GID = 9


def quiet_logs(tc):
    """Mutes logging until the test ends: the generator and routes log errors on paths walked on purpose."""
    tc.addCleanup(logging.disable, logging.root.manager.disable)
    logging.disable(logging.CRITICAL)


def stub_player_txns(tc):
    """Points the update's Player transactions at nothing until the test ends."""
    for name in ("signal_send_txn", "save_bingo_txn"):
        tc.addCleanup(setattr, Player, name, Player.__dict__[name])
    Player.signal_send_txn = staticmethod(lambda pkey, signal: True)
    Player.save_bingo_txn = staticmethod(lambda pkey, prog, tp: True)


class UpdateGame(object):
    """A bool board plus meta cards, teams and players, with datastore writes and the render stubbed."""

    def __init__(self, sc):
        roster = sc["roster"]
        self.pids = [p for team in roster for p in team]
        self.team_of = {p: team[0] for team in roster for p in team}
        self.members = {team[0]: list(team) for team in roster}
        self.metas = sc["metas"]
        self.players = {p: Player(id="%s.%s" % (UPDATE_GID, p),
                                  bingo_prog=[BingoCardProgress(square=i) for i in range(25)]) for p in self.pids}
        for p in self.players.values():
            p.put = lambda *a, **k: None
        bgd = BingoGameData(id=UPDATE_GID)
        bgd.board = [BingoCard(name="S%d" % i, goal_type="bool", square=i) for i in range(25)]
        for sq, (method, targets, count) in self.metas.items():
            if method == "count":
                bgd.board[sq] = BingoCard(name="Corners" if targets == list(CORNERS) else "Neighbors", goal_type="multi",
                                          goal_method="count", target=count, square=sq, meta=True)
                continue
            bgd.board[sq] = BingoCard(name="Activate Squares", goal_type="multi", goal_method=method, square=sq,
                                      meta=True, subgoals=[{"name": str(t), "disp_name": str(t)} for t in targets])
        bgd.teams = [BingoTeam(captain=self.players[t[0]].key, teammates=[self.players[p].key for p in t[1:]])
                     for t in roster]
        bgd.players = [self.players[p].key for p in self.pids]
        bgd.lockout = sc["lockout"]
        kind, target = sc["goal"]
        if kind == "squares":
            bgd.square_count = target
        else:
            bgd.bingo_count = target
        bgd.start_time = datetime(2026, 7, 20, 12, 0, 0)
        bgd.game = ndb.Key("Game", UPDATE_GID)
        bgd.get_players = lambda: list(self.players.values())
        bgd.put = lambda *a, **k: None
        bgd.archive_evlog = lambda gid: 0
        bgd.get_json = lambda initial=False, players=None: {}
        self.bgd = bgd

    def report(self, pid, done):
        """pid's game reports exactly these squares done."""
        self.bgd.update({"S%d" % i: {"value": i in done} for i in range(25)}, pid, UPDATE_GID)

    def payload(self):
        """The board json every poll gets, rendered by the real get_json."""
        return BingoGameData.get_json(self.bgd, players=list(self.players.values()))
