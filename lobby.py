"""MPWait: holds players at New Game until every seat is ready, then starts them together.

  ready:<1|0>  -> wait:<go>|<pid>:<1|0>:<name>;...

<go> is empty while waiting, else milliseconds until the start (0 or less: already started).
Never call in with bingo_lock held: a start takes it.
"""
import logging as log
import re
from datetime import timedelta
from threading import Lock
from time import monotonic

from cache import Cache
from models import BingoEvent, BingoGameData, Game, bingo_lock
from util import utcnow

GO_DELAY = timedelta(seconds=3)
START_EVENT = "miscBingo Game %s started!"
# seconds a game that holds nobody goes unread by its ticks
QUIET_TTL = 60.0

_lock = Lock()
# game id -> {"ready": pids on the waiting screen, "ticked": pids already playing, "forced": bool,
#             "go": the start as last settled}
_lobbies = {}
# game id -> monotonic time until which its ticks open no lobby
_quiet = {}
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


def _waits(game_id):
    """Whether the game holds New Game; cached reads, as the slow tick reads the same game."""
    game = Game.with_id(game_id)
    if not game:
        return False
    if game.bingo_data:
        bingo = game.bingo_data.get()
        return bool(bingo and bingo.mp_wait and not bingo.start_time)
    params = game.fetch_params() if game.params else None
    return bool(params and params.sync.mp_wait and not game.go_time)


def _open(game_id):
    """The game's lobby, made if missing. Caller holds _lock."""
    return _lobbies.setdefault(game_id, {"ready": set(), "ticked": set(), "forced": False,
                                         "go": None})


def _over(lobby):
    return lobby["go"] is not None and lobby["go"] <= utcnow()


def _live(game_id):
    """The game's lobby, which ends at its start: a reset after it begins a fresh one.
    Caller holds _lock."""
    lobby = _lobbies.get(game_id)
    if lobby is not None and _over(lobby):
        del _lobbies[game_id]
        return None
    return lobby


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
    lobby["go"] = state.go
    if not here and state.go is None:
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
        lobby = _live(game_id)
        if want:
            _open(game_id)["ready"].add(player_id)
        elif lobby is not None:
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
        lobby = _live(game_id)
        if lobby is None:
            return
        lobby["ready"].discard(player_id)
        frame, pids = _settle(game_id)
    _send(game_id, frame, pids)


def note_tick(game_id, player_id, cached=False):
    """Every tick lands here. A cached one (the fast path) reads nothing, so it only counts
    into an open lobby; a slow one opens the lobby of a game that holds New Game."""
    lobby = _lobbies.get(game_id)
    if lobby is not None and player_id in lobby["ticked"] and not _over(lobby):
        return
    if lobby is None and (cached or _quiet.get(game_id, 0) > monotonic()):
        return
    try:
        if lobby is None and not _waits(game_id):
            _quiet[game_id] = monotonic() + QUIET_TTL
            return
        with _lock:
            if _live(game_id) is None and cached:
                return
            ticked = _open(game_id)["ticked"]
            ticked.add(player_id)
            try:
                frame, pids = _settle(game_id)
            except Exception:
                # the next tick tries again
                ticked.discard(player_id)
                raise
        _send(game_id, frame, pids)
    except Exception:
        log.exception("lobby: tick for %s.%s failed", game_id, player_id)


def changed(game_id):
    """The seats changed (a join or a removal). Never raises: the change has already landed."""
    game_id = int(game_id)
    if game_id not in _lobbies:
        return
    try:
        with _lock:
            if _live(game_id) is None:
                return
            frame, pids = _settle(game_id)
        _send(game_id, frame, pids)
    except Exception:
        log.exception("lobby: seat change in %s failed", game_id)


def force(game_id):
    """The owner's Start now: whoever is ready goes, and nothing cancels it."""
    game_id = int(game_id)
    with _lock:
        if _live(game_id) is None:
            _open(game_id)
        frame, pids = _settle(game_id, force=True)
    _send(game_id, frame, pids)
    return frame is not None


def ready_pids(game_id):
    """The seats a board page shows as ready."""
    lobby = _lobbies.get(int(game_id))
    return sorted(lobby["ready"] | lobby["ticked"]) if lobby and not _over(lobby) else []
