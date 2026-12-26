"""Emits the paired Archipelago yaml for a rolled Ori seed (prototype).

The K placed SK/TP/EV items move to the AP pool and their locations become
AP slots; every other progression placement (KS/MS/HC/EC/AC, shards, frags,
keysanity keys) is pinned local so AP reachability mirrors the seed exactly.
EX and bonus RBs never leave the seed and are invisible to AP.

Run from repo root:
  python -m archipelago.yaml_emit <randomizer.bfr> <out.yaml> [slot_name]
"""
import json
import os
import re
import sys
from collections import Counter

from seedbuilder.oriparse import get_path_tags_from_pathsets

DATA_DIR = os.path.join(os.path.dirname(__file__), "oride_apworld", "oride", "data")

# newest contract version a yaml can need, checked by the apworld; bump with oride/version.py (its docstring has the rule)
DATA_VERSION = 9
# what a yaml without graph_overrides or entrances needs
BASE_DATA_VERSION = 8

EXPORT_CODES = {"SK", "TP", "EV"}
LOCAL_CODES = {"KS", "MS", "HC", "EC", "AC"}
LOCAL_RB_IDS = {"17", "19", "21", "28"} | {str(n) for n in range(300, 312)}
SKIP_CODES = {"EX", "NO"}

SPAWN_COORD = 2  # spawn pickup stays fully local

GOAL_REGION = "HoruEscapeInnerDoor"
# fillable locations areas.ori doesn't model as graph nodes
EXTRA_LOCATIONS = {
    # the escape itself is free once the door region is reached
    "FinalEscape": {"region": "HoruEscapeInnerDoor", "paths": []},
}


def _load(name):
    with open(os.path.join(DATA_DIR, name)) as f:
        return json.load(f)


ITEM_NAMES = {(i["code"], i["id"]): i["name"] for i in _load("items.json")}
LOC_NAMES = {l["coord"]: l["name"] for l in _load("locations.json")}

def local_item_name(code, pid):
    """AP item name for a locally pinned placement, or None."""
    return ITEM_NAMES.get((code, pid))


def parse_seed(seed_lines):
    """-> (flagline, [(coord, code, id, zone)])."""
    placements = []
    for line in seed_lines[1:]:
        if not line or line.startswith("//"):
            continue
        coord, code, pid, zone = line.split("|", 3)
        if code == "EN":  # x|y, the way a stored placement holds it
            pid, zone = "%s|%s" % (pid, zone), ""
        if "|" in zone:
            raise ValueError(
                "seed line has more than 4 fields, so this is download-time "
                "annotated text, not generator output: %r" % line)
        placements.append((int(coord), code, pid, zone))
    return seed_lines[0], placements


def keymode_to_ap(key_mode):
    """Engine key mode (enum value or string) -> apworld key_mode."""
    km = str(key_mode or "").lower()
    if km == "shards":
        return "shards"
    if km == "free":
        return "free"
    return "events"  # Default/Clues/LimitKeys all place keys as EV items


def arena_killers(enemy_rolls):
    """[{home, target, kills: [[skill...] per kind]}]: the miniboss rooms an enemy rando roll
    filled with something spirit flame can't kill, and the skills a path past each may use."""
    from seedbuilder import enemyroll
    threats = enemyroll.arena_threats(enemy_rolls)
    return [{"home": home, "target": target, "kills": [list(enemyroll.KILLERS[k]) for k in kinds]}
            for (home, target), kinds in sorted(enemyroll.gated_edges(threats).items())]


def enemy_overrides(enemy_rolls, floors=False, tags=()):
    """[{home, target, paths} or {home, target, remove}]: the edges whose enemy tags this roll leaves unmet, or whose lure
    paths it lets count at these path tags."""
    from seedbuilder import enemytags
    return enemytags.graph_overrides(enemy_rolls, floors=floors, tags=tags)


def make_config(exported, reserved, local, logic_paths, key_mode="events",
                spawn="SunkenGladesRunaway", variations=None,
                params_id=0, world=1, death_link=False, key_tiers=None, enemy_rolls=None, enemy_floors=False, kit=(),
                entrances=None):
    """Classified placements -> orirando yaml blob. exported: {item: count};
    reserved: [location]; local: {location: item}; enemy_floors: the world plays the enemy minimums;
    kit: [item] in hand at the start; entrances: {door: the door it leads to}, for shuffled doors."""
    variations = dict(variations or {})
    pathsets = get_path_tags_from_pathsets(list(logic_paths))
    overrides = enemy_overrides(enemy_rolls, enemy_floors, pathsets) if variations.get("enemy_rando") and enemy_rolls else None
    if variations.get("enemy_rando"):
        # a lure path counts only where the roll has its enemy, and graph_overrides brings those
        pathsets = [t for t in pathsets if not t.endswith("Lure")]
    # the room only knows items at locations, so each one of the kit is locked at a free spot in the spawn region
    start = {"Start %s" % n: item for n, item in enumerate(sorted(kit), 1)}
    return {
        "data_version": DATA_VERSION if overrides or entrances else BASE_DATA_VERSION,
        "params_id": params_id,
        "world": world,
        "spawn": spawn,
        # sorted: logic_paths arrives in hash order, and the tags are a set
        # to the apworld -- identical params must yield identical yaml
        "pathsets": sorted(pathsets),
        "variations": variations,
        "key_mode": keymode_to_ap(key_mode),
        "death_link": bool(death_link),
        "exported_items": dict(sorted(exported.items())),
        "reserved_locations": sorted(reserved),
        "local_progression": dict(sorted({**local, **start}.items())),
        # positional over shared.KEYSTONE_DOORS; present only when generic
        # keystones export (doors then charge these instead of face costs)
        **({"key_tiers": list(key_tiers)} if key_tiers else {}),
        **({"arena_killers": arena_killers(enemy_rolls)} if variations.get("enemy_rando") and enemy_rolls else {}),
        **({"graph_overrides": overrides} if overrides else {}),
        **({"entrances": dict(sorted(entrances.items()))} if entrances else {}),
        "extra_locations": {**EXTRA_LOCATIONS, **{spot: {"region": spawn, "paths": []} for spot in start}},
        "goal": {"region": GOAL_REGION},
    }


def build_config(seed_lines, logic_paths, key_mode="events",
                 spawn="SunkenGladesRunaway", variations=None,
                 params_id=0, world=1, key_tiers=None):
    """Unconverted solo seed text -> yaml blob, as if SK/TP/EV were exported.
    For the CLI and difftest; AP-mode seeds use convert.build_ap_config."""
    _, placements = parse_seed(seed_lines)
    exported = Counter()
    reserved = []
    local = {}
    for coord, code, pid, zone in placements:
        if coord == SPAWN_COORD:
            continue
        name = LOC_NAMES.get(coord)
        if name is None:
            raise ValueError("coord %s is not in the datapackage" % coord)
        if code in EXPORT_CODES:
            exported[ITEM_NAMES[(code, pid)]] += 1
            reserved.append(name)
        elif code in LOCAL_CODES or (code == "RB" and pid in LOCAL_RB_IDS):
            item = local_item_name(code, pid)
            if item is not None:
                local[name] = item
        elif code == "RB" or code in SKIP_CODES:
            continue
        else:
            raise ValueError("unhandled pickup %s|%s at %s" % (code, pid, name))
    return make_config(exported, reserved, local, logic_paths,
                       key_mode=key_mode, spawn=spawn, variations=variations,
                       params_id=params_id, world=world, key_tiers=key_tiers)


_PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_\- ]*[A-Za-z0-9_\-]$")
_AMBIGUOUS = {"true", "false", "yes", "no", "on", "off", "null", "none", "~"}


def _scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    s = str(value)
    if _PLAIN.match(s) and s.lower() not in _AMBIGUOUS:
        return s
    return "'%s'" % s.replace("'", "''")


def _emit(value, indent):
    """dict/list/scalar -> yaml lines at the given indent depth."""
    pad = "  " * indent
    lines = []
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, dict) and v:
                lines.append("%s%s:" % (pad, _scalar(k)))
                lines += _emit(v, indent + 1)
            elif isinstance(v, list) and v:
                lines.append("%s%s:" % (pad, _scalar(k)))
                lines += _emit(v, indent + 1)
            elif isinstance(v, dict):
                lines.append("%s%s: {}" % (pad, _scalar(k)))
            elif isinstance(v, list):
                lines.append("%s%s: []" % (pad, _scalar(k)))
            else:
                lines.append("%s%s: %s" % (pad, _scalar(k), _scalar(v)))
    elif isinstance(value, list):
        for v in value:
            if isinstance(v, dict):
                sub = _emit(v, indent + 1)
                lines.append("%s- %s" % (pad, sub[0].strip()))
                lines += sub[1:]
            elif isinstance(v, list):
                lines.append("%s- [%s]" % (pad, ", ".join(_scalar(x) for x in v)))
            else:
                lines.append("%s- %s" % (pad, _scalar(v)))
    else:
        lines.append("%s%s" % (pad, _scalar(value)))
    return lines


def emit_yaml(config, slot_name):
    doc = {
        "name": slot_name,
        "description": "orirando seed pairing (generated by archipelago/yaml_emit.py)",
        "game": "Ori DE Rando",
        "Ori DE Rando": {
            "progression_balancing": 50,
            "accessibility": "full",
            # AP's own option name, mirrored from the blob so the room, the
            # spoiler and every tracker read death link where they expect to
            "death_link": 1 if config.get("death_link") else 0,
            "orirando": config,
        },
    }
    return "\n".join(_emit(doc, 0)) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("usage: python -m archipelago.yaml_emit <randomizer.bfr> <out.yaml> [slot_name]")
    seed_path, out_path = sys.argv[1], sys.argv[2]
    slot = sys.argv[3] if len(sys.argv) > 3 else "TestOriReal"
    with open(seed_path) as f:
        seed_lines = f.read().splitlines()
    from enums import presets
    config = build_config(
        seed_lines,
        logic_paths=[lp.value for lp in presets["Casual"]],
        key_mode="events",
        variations={"open": True},  # default seeds run with open dungeons
    )
    text = emit_yaml(config, slot)
    with open(out_path, "w", newline="\n") as f:
        f.write(text)
    print("wrote %s (%d exported / %d reserved / %d local)" % (
        out_path, sum(config["exported_items"].values()),
        len(config["reserved_locations"]), len(config["local_progression"])))
