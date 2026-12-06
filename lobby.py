"""MPWait: holds players at New Game until every seat is ready, then starts them together.

Seats are the board's players on a bingo game, else worlds 1..players. A seat is ready while
its socket says so, or for good once it has ticked (an older dll, or a save already begun).

  ready:<1|0>  -> wait:<go>|<pid>:<1|0>:<name>;...

<go> is empty while waiting, else milliseconds until the start (0 or less: already started).
Every ready socket is sent the frame again whenever it changes.

Ready state lives here and dies with the socket; only the start time is stored (a board's
start_time, else Game.go_time). Never call in with bingo_lock held: a start takes it.
"""
import logging as log
import re
from datetime import timedelta
from threading import Lock

from cache import Cache
from models import BingoEvent, BingoGameData, Game, bingo_lock
from util import utcnow

GO_DELAY = timedelta(seconds=3)
START_EVENT = "miscBingo Game %s started!"

_lock = Lock()
# game id -> {"ready": pids on the waiting screen, "ticked": pids already playing, "forced": bool}
_lobbies = {}
_sender = None


def set_sender(sender):
    """sender((game_id, pid), frame) delivers one frame; ws registers its own."""
    global _sender
    _sender = sender


class _State:
    def __init__(self, game, bingo, seats, names, go):
        self.game, self.bingo, self.seats, self.names, self.go = game, bingo, seats, names, go


def _clean(name):
    return re.sub(r"[^A-Za-z0-9 _.'-]", "", name or "").strip()[:20]


def _load(game_id):
    """The game as stored, or None when it holds nobody at New Game."""
    game = Game.get_by_id(int(game_id), use_cache=False)
    if not game:
        return None
    bingo = game.bingo_data.get(use_cache=False) if game.bingo_data else None
    if bingo:
        if not bingo.mp_wait:
            return None
        players = [p for p in bingo.get_players() if p]
        return _State(game, bingo, sorted(p.pid() for p in players),
                      {p.pid(): p.wire_name() for p in players}, bingo.start_time)
    params = game.fetch_params() if game.params else None
    if not params or not params.sync.mp_wait:
        return None
    names = {pid: _clean(name) for pid, name in game.mw_names().items()}
    return _State(game, None, list(range(1, int(params.players or 1) + 1)), names, game.go_time)


def _store_go(game_id, state, when):
    """Write the start time (None takes a canceled one back). Returns what is stored after."""
    if not state.bingo:
        Game.set_go_txn(state.game.key, when)
        return when
    with bingo_lock(game_id):
        bingo = BingoGameData.get_by_id(int(game_id), use_cache=False)
        event = START_EVENT % game_id
        if when:
            if bingo.start_time:
                return bingo.start_time
            bingo.start_time = when
            bingo.event_log.append(BingoEvent(event_type=event, timestamp=when))
        else:
            bingo.start_time = None
            bingo.event_log = [e for e in bingo.event_log if e.event_type != event]
        bingo.put()
        Cache.set_board(game_id, bingo.get_json())
        return when


def _frame(state, lobby, now):
    go = "" if state.go is None else str(int((state.go - now).total_seconds() * 1000))
    here = (lobby["ready"] | lobby["ticked"]) if lobby else set()
    started = state.go is not None and state.go <= now
    roster = ";".join("%s:%s:%s" % (pid, 1 if started or pid in here else 0,
                                    state.names.get(pid) or "Player %s" % pid)
                      for pid in state.seats)
    return "wait:%s|%s" % (go, roster)


def _settle(game_id, force=False):
    """Start or cancel as the roster now says. Caller holds _lock.
    Returns (frame, pids to send it to); the frame is None when nobody is held here."""
    state = _load(game_id)
    if state is None:
        _lobbies.pop(game_id, None)
        return None, []
    now = utcnow()
    lobby = _lobbies.get(game_id)
    if state.go is not None and state.go <= now:
        _lobbies.pop(game_id, None)
        return _frame(state, None, now), sorted(lobby["ready"]) if lobby else []
    if lobby is None:
        return _frame(state, None, now), []
    here = lobby["ready"] | lobby["ticked"]
    everyone = bool(state.seats) and all(pid in here for pid in state.seats)
    if state.go is None and (everyone or force):
        lobby["forced"] = force
        state.go = _store_go(game_id, state, now + GO_DELAY)
    elif state.go is not None and not everyone and not lobby["forced"]:
        state.go = _store_go(game_id, state, None)
    if not lobby["ready"] and state.go is None:
        _lobbies.pop(game_id, None)
    return _frame(state, lobby, now), sorted(lobby["ready"])


def _send(game_id, frame, pids, skip=None):
    if frame is None or _sender is None:
        return
    for pid in pids:
        if pid != skip:
            _sender((game_id, pid), frame)


def ready(game_id, player_id, want):
    """A ready: frame. Returns the wait: frame to answer with."""
    game_id, player_id = int(game_id), int(player_id)
    with _lock:
        lobby = _lobbies.get(game_id)
        if want and lobby is None:
            lobby = _lobbies[game_id] = {"ready": set(), "ticked": set(), "forced": False}
        if lobby is not None:
            if want:
                lobby["ready"].add(player_id)
            else:
                lobby["ready"].discard(player_id)
        frame, pids = _settle(game_id)
    _send(game_id, frame, pids, skip=player_id)
    # a game that holds nobody (or no longer exists) lets its asker straight through
    return frame or "wait:0|"


def drop(game_id, player_id):
    """A socket closed: its player is no longer on the waiting screen."""
    game_id, player_id = int(game_id), int(player_id)
    lobby = _lobbies.get(game_id)
    if lobby is None or player_id not in lobby["ready"]:
        return
    with _lock:
        lobby = _lobbies.get(game_id)
        if lobby is None:
            return
        lobby["ready"].discard(player_id)
        frame, pids = _settle(game_id)
    _send(game_id, frame, pids)


def note_tick(game_id, player_id):
    """Every tick lands here, so the common case is one dict miss."""
    lobby = _lobbies.get(game_id)
    if lobby is None or player_id in lobby["ticked"]:
        return
    try:
        with _lock:
            lobby = _lobbies.get(game_id)
            if lobby is None:
                return
            lobby["ticked"].add(player_id)
            frame, pids = _settle(game_id)
        _send(game_id, frame, pids)
    except Exception:
        log.exception("lobby: tick for %s.%s failed", game_id, player_id)


def changed(game_id):
    """The seats changed (a join or a removal)."""
    game_id = int(game_id)
    if game_id not in _lobbies:
        return
    with _lock:
        frame, pids = _settle(game_id)
    _send(game_id, frame, pids)


def force(game_id):
    """The owner's Start now: whoever is ready goes, and nothing cancels it."""
    game_id = int(game_id)
    with _lock:
        if game_id not in _lobbies:
            _lobbies[game_id] = {"ready": set(), "ticked": set(), "forced": False}
        frame, pids = _settle(game_id, force=True)
    _send(game_id, frame, pids)
    return frame is not None


def ready_pids(game_id):
    """The seats a board page shows as ready."""
    lobby = _lobbies.get(int(game_id))
    return sorted(lobby["ready"] | lobby["ticked"]) if lobby else []
