"""Alerts for one world of an archipelago.gg room: which items from other slots put
new room checks in logic. Reads the room's public tracker, so it needs no bridge."""
import json
import logging as log
import os
import re
import threading

import requests
from cachetools import TTLCache

from archipelago.convert import DATA_DIR, keystone_tier_map
from archipelago.yaml_emit import SPAWN_COORD
from enums import KeyMode, Variation
from reachable import Map, PlayerState
from seedbuilder.entrances import known_edges, parse_entrances

ROOM_HOST = "archipelago.gg"
ROOM_LINK = re.compile(r"^(?:https?://)?(?:www\.)?archipelago\.gg/room/([A-Za-z0-9_-]{22})/?(?:[?#].*)?$")
API = "https://archipelago.gg/api/"
GOAL_DONE = 30  # ClientStatus.CLIENT_GOAL
# without a logic walk, the items worth an alert
BY_KIND = re.compile(r"^(skills|teleporters|events)/|^stones/.*Keystone")
# past this many new items in one poll, they share one alert
BURST = 40

with open(os.path.join(DATA_DIR, "items.json")) as _f:
    ITEMS = {i["ap_id"]: i for i in json.load(_f)}
with open(os.path.join(DATA_DIR, "locations.json")) as _f:
    LOCS = {l["ap_id"]: l for l in json.load(_f)}
ZONE = {l["name"]: l["zone"] for l in LOCS.values()}

_lock = threading.Lock()
_rooms = TTLCache(maxsize=64, ttl=600)
_trackers = TTLCache(maxsize=64, ttl=50)  # the site memoizes its tracker for 60 s
_logic = TTLCache(maxsize=32, ttl=1800)


class RoomError(Exception):
    pass


def room_from_link(text):
    m = ROOM_LINK.match((text or "").strip())
    return m.group(1) if m else None


def _get(path):
    try:
        r = requests.get(API + path, headers={"User-Agent": "orirando"}, timeout=10)
    except requests.RequestException:
        raise RoomError("archipelago.gg did not answer")
    if r.status_code == 404:
        raise RoomError("archipelago.gg has no such room")
    if r.status_code != 200:
        raise RoomError("archipelago.gg answered %s" % r.status_code)
    try:
        return r.json()
    except ValueError:
        raise RoomError("archipelago.gg sent something that isn't JSON")


def _cached(cache, key, path, fresh=False):
    with _lock:
        hit = None if fresh else cache.get(key)
    if hit is None:
        hit = _get(path)
        with _lock:
            cache[key] = hit
    return hit


def room_status(room, fresh=False):
    """{tracker, players: [[name, game]] in slot order, last_port, ...}"""
    return _cached(_rooms, room, "room_status/" + room, fresh)


def _of_slot(rows, slot, key):
    for r in rows or []:
        if r.get("player") == slot and r.get("team", 0) == 0:
            return r.get(key)
    return None


def world_logic(params, world):
    """What the walk needs for one world; None when it can't be walked (keysanity, an unknown start)."""
    key = (params.key.id() if params.key else 0, world)
    with _lock:
        hit = _logic.get(key)
    if hit is not None:
        return hit or None
    view = params.world_params(world)
    out = False
    spawn = params.spawn_for(world) or "Glades"  # "Random" on a seed too old to say which
    if Variation.KEYSANITY not in view.variations and spawn != "Random":
        enemy = Variation.ENEMY_RANDO in view.variations
        modes = [lp.value for lp in view.logic_paths if not (enemy and lp.value.endswith("-lure"))]
        modes += ["CLOSED_DUNGEON"] if Variation.CLOSED_DUNGEONS in view.variations else []
        modes += ["OPEN_WORLD"] if Variation.OPEN_WORLD in view.variations else []
        rolls = params.enemy_rolls_for(world) if enemy else None
        rows = params.get_seed_data(world)
        entrance = Variation.ENTRANCE_SHUFFLE in view.variations
        if entrance and view.key_mode == KeyMode.SHARDS:
            modes.append("SHARDS")
        config = params.ap_config(world)
        out = {"spawn": spawn, "modes": modes,
               "tiers": keystone_tier_map(params, world),
               "checks": frozenset(config["reserved_locations"]) | frozenset(config["local_progression"]),
               "start": [(code, pid) for loc, code, pid, *_ in rows if str(loc) == str(SPAWN_COORD)],
               "entrances": parse_entrances(rows) if entrance else None,
               "rolls": rolls, "floors": bool(rolls) and params.enemy_floors_for(world)}
    with _lock:
        _logic[key] = out
    return out or None


def _reach(logic, held, door_edges):
    """The world's checks in logic with these AP item ids plus what the spawn hands over."""
    pickinfos = [(code, pid, 1, False) for code, pid in logic["start"]]
    pickinfos += [(ITEMS[i]["code"], ITEMS[i]["id"], 1, False) for i in held if i in ITEMS]
    state = PlayerState(pickinfos)
    tiers = logic["tiers"]
    if tiers is None and state.has["KS"] > 8 and "standard-core" in logic["modes"]:
        state.has["KS"] += 2 * (state.has["KS"] - 8)
    areas = Map.get_reachable_areas(state, logic["modes"], logic["spawn"], False,
                                    ks_tiers=tiers, door_edges=door_edges,
                                    enemy_rolls=logic["rolls"], enemy_floors=logic["floors"])
    # the final escape is a check with no area of its own
    return logic["checks"].intersection(areas + ["FinalEscape"] if "HoruEscapeInnerDoor" in areas else areas)


def by_zone(names):
    """[[zone, [names]]], biggest zone first."""
    zones = {}
    for n in sorted(names):
        zones.setdefault(ZONE.get(n, "?"), []).append(n)
    return sorted(([z, ns] for z, ns in zones.items()), key=lambda r: (-len(r[1]), r[0]))


def report(game, params, link, world, seen=None):
    """New items for world since the first `seen` of the room's list, and what each put in logic.
    seen=None: no alerts, just where things stand."""
    info = room_status(link.room)
    names = [p[0] for p in info.get("players") or []]
    me = link.slot_names[world - 1]
    if me not in names:
        raise RoomError("%s is not a slot in this room" % me)
    slot = names.index(me) + 1
    doc = _cached(_trackers, info["tracker"], "tracker/" + info["tracker"])
    raw = _of_slot(doc.get("player_items_received"), slot, "items") or []
    items = [(i[0], i[2]) for i in raw]
    done = {LOCS[l]["name"] for l in _of_slot(doc.get("player_checks_done"), slot, "locations") or [] if l in LOCS}
    out = {"name": me, "received": len(items), "goal": _of_slot(doc.get("player_status"), slot, "status") == GOAL_DONE,
           "logic": True, "in_logic": None, "alerts": []}
    first = seen is None
    if first or seen > len(items):
        seen = len(items)
    new = items[seen:]
    others = [i for i in new if i[1] != slot]
    if not (first or others):
        return out

    def sender(finder):
        return names[finder - 1] if 0 < finder <= len(names) else "the server"

    logic = None
    try:
        logic = world_logic(params, world)
    except Exception:
        log.exception("room_watch: no logic for game %s world %s", game.key.id(), world)
    if logic is None:
        out["logic"] = False
        out["alerts"] = [{"items": [[ITEMS[i]["name"], sender(f)]], "opens": None} for i, f in others
                         if i in ITEMS and BY_KIND.search("%s/%s" % (ITEMS[i]["category"], ITEMS[i]["name"]))]
        return out
    door_edges = None
    if logic["entrances"] is not None:
        seat = next((p for p in game.visible_players() if p.pid() == world), None)
        door_edges = known_edges(logic["entrances"], seat.entrance_doors if seat else None)
    base = [i for i, _ in items[:seen]] + [i for i, f in new if f == slot]
    groups = [[o] for o in others] if len(others) <= BURST else [others]
    held, before = list(base), _reach(logic, base, door_edges) - done
    for group in groups:
        held += [i for i, _ in group]
        after = _reach(logic, held, door_edges) - done
        if after - before:
            out["alerts"].append({"items": [[ITEMS[i]["name"] if i in ITEMS else "item %d" % i, sender(f)]
                                            for i, f in group],
                                  "opens": by_zone(after - before)})
        before = after
    out["in_logic"] = by_zone(before)
    return out
