"""Enemy rando: the server rolls what each placeholder spawns, the client looks it up by index."""
import json
import os
import random
import re
from collections import Counter, defaultdict
from hashlib import sha256

from seedbuilder.enemyopts import DEFAULTS, normalize

META_PREFIX = "//EnemyRolls="
RANGED = ("Elementals", "Spiders")
# a scene holds this many more ranged fliers than vanilla gave it
RANGED_EXTRA = 2
LASER = "floatingRockLaserEnemy"
# the Valley fast spitter whose scream zones fire the Wilhelm scream; the wilhelm switch keeps it vanilla
WILHELM = "1521995312 1170297741 -1996725075 -1078497357"
# kinds that want level floor under them when they take a floor spot that never held one
GROUNDED = ("Banelings", "Sharks", "Rhinos")
# grounded kinds that are fine on a gentle slope too
SLOPE_OK = ("Banelings", "Rhinos")
# a shark on land jumps up from under Ori: its spot needs this much room overhead
SHARK_ROOM = 8
# kinds that walk the floor under their spot, and the floor one needs at a spot that never held its kind
FLOOR_WALKERS = ("Fronkeys", "Frogs", "Banelings", "Rhinos", "Swarms")
LANDING = 4
# a borrowed rhino's run: its floor less the braking room at each drop or hazard (the table's charge)
RHINO_RUN = 15
# kinds a Bash throws; bashing the others moves only Ori
THROWN = ("Fronkeys", "Frogs", "Banelings")
# kinds that blow themselves up on Ori; a purple door room never borrows one
EXPLODERS = ("Banelings", "DropSlugs")

# a miniboss room holding one of these kinds needs one of the listed skills past its door: spirit flame can't kill them
KILLERS = {
    "Elementals": ("Grenade", "Bash", "ChargeFlame", "ChargeJump", "Stomp"),  # Bash returns a laser's shot too
    "Rhinos": ("Stomp", "ChargeFlame", "Grenade"),
}
# arena scene -> the logic edges its door gates; rooms absent here gate nothing
ARENA_EDGES = {
    "ginsoTreePuzzles": [("LowerGinsoTree", "GinsoMiniBossDoor")],
    "ginsoTreeResurrection": [("GinsoTeleporter", "TopGinsoTree")],
    "mangroveFallsGrenadeEscalation": [("LowerBlackroot", "LowerBlackrootGrenadeThrow")],
    "mangroveFallsGrenadeEscalationR": [("LowerBlackroot", "LostGrove")],
    "mistyWoodsShortPath": [("MistyOrbRoom", "MistyPreKeystone2")],
    "moonGrottoEnemyPuzzle": [("GumoHideout", "GumoHideoutMiniboss")],
    "mountHoruHubBottom": [("HoruInnerEntrance", "HoruBasement")],
    "mountHoruProjectileCorridor": [("R2", "HoruR2")],
}

_table = None


def table():
    global _table
    if _table is None:
        with open(os.path.join(os.path.dirname(__file__), "enemies.json")) as f:
            _table = json.load(f)
        for kind in _table["kinds"]:
            kind["variants"] = [i for i, v in enumerate(_table["variants"]) if v["kind"] == kind["name"]]
    return _table


def same_family(a, b):
    """a kept enemy rerolls within its family: its own kind, or spiders and turret elementals for each other"""
    return a == b or (a in RANGED and b in RANGED)


def hanging(p, kind):
    """Whether this kind at this placement is a drop slime hanging from a ceiling well above the spot."""
    return kind["name"] == "DropSlugs" and p["spot"] not in kind["spots"] and bool(p.get("ceiling"))


def roll(seed, world, opts, allowed=None, redo=None):
    """One variant index (or None, vanilla) per placement, for a world's seed and options.
    allowed: {placement index: variant indices}, the only variants that placement may roll (seedbuilder.enemytags).
    redo: (rolls, scenes), a roll of these args under an allowed differing only in those scenes; the rest is copied."""
    t = table()
    o = dict(DEFAULTS)
    o.update(normalize(opts) or {})
    pool, keep = set(o["pool"]), set(o["keep"])
    pools_on = o["pools"] == "on"
    flying_fish, walkers = o["flyingfish"] == "on", o["walkers"] == "on"
    wilhelm = o["wilhelm"] == "on"
    arena_kind, shooter_cap = o["arena"] == "kind", o["shootercap"] == "on"
    kinds = {k["name"]: k for k in t["kinds"]}
    kind_of_prefab = {p: k["name"] for k in t["kinds"] for p in k["prefabs"]}
    ranged_vanilla = Counter(p["scene"] for p in t["placements"] if p["kind"] in RANGED)
    ranged_rolled = defaultdict(int)
    out = []
    for i, p in enumerate(t["placements"]):
        # a pick reads only its own allowed set, its own rng and the ranged rolls before it in its scene
        if redo and p["scene"] not in redo[1]:
            out.append(redo[0][i])
            continue
        if wilhelm and p["guid"] == WILHELM:
            out.append(None)
            continue
        chosen = pick(p, pool, keep, pools_on, flying_fish, walkers, arena_kind, shooter_cap, kinds, kind_of_prefab,
                      ranged_rolled[p["scene"]] >= ranged_vanilla[p["scene"]] + RANGED_EXTRA,
                      random.Random(int(sha256(("%s|%s|%s" % (seed, world, p["guid"])).encode("utf-8")).hexdigest(), 16)),
                      (allowed or {}).get(i))
        out.append(chosen)
        kind = t["variants"][chosen]["kind"] if chosen is not None else p["kind"]
        if kind in RANGED:
            ranged_rolled[p["scene"]] += 1
    return out


def pick(p, pool, keep, pools_on, flying_fish, walkers, arena_kind, shooter_cap, kinds, kind_of_prefab, ranged_full, rng, only=None):
    own = p["kind"]
    if own is None or p["pinned"] or own in keep or (arena_kind and p["arena"]):
        return None
    # a trailing ! binds the same as the bare role
    role = (p["role"] or "").rstrip("!") or None
    bash_only, keep_kind = role == "bashable", role == "keep"
    only_kinds = role[6:].split("+") if role and role.startswith("kinds:") else None
    only_prefab = role[7:] if role and role.startswith("prefab:") else None
    if only_prefab:
        only_kinds = [kind_of_prefab[only_prefab]] if only_prefab in kind_of_prefab else []
    spot, ranged = p["spot"], own in RANGED
    candidates = []
    for kind in kinds.values():
        name, flags = kind["name"], kind["flags"]
        hangs = hanging(p, kind)
        # swarms don't fly: they take a floor, never another flier's spot
        walks = name == "Swarms" and spot in ("floor", "rhino")
        if spot not in kind["spots"] and not (spot == "rhino" and "floor" in kind["spots"]) and not hangs and not walks:
            continue
        # a drop slime hangs well above its spot, out of reach of the bash or lure a role asks for there
        if hangs and role:
            continue
        if keep_kind and not same_family(name, own):
            continue
        if name != own and (name not in pool or (p["arena"] and name in EXPLODERS)):
            continue
        # no logic edge asks for a killer past an ungated purple door, so its room never borrows a kind that needs one
        if name != own and p["arena"] and name in KILLERS and p["scene"] not in ARENA_EDGES:
            continue
        if ((not pools_on and spot == "water" and name != "Fish")
                or (not flying_fish and name == "Fish" and spot != "water")
                # a walker on a wall or ceiling needs a floor within reach below
                or ("clings" not in flags and spot in ("roof", "wall") and name != own and (not walkers or not p["floor"]))
                or (name == "Swarms" and own != "Swarms" and not walks)):
            continue
        if only_kinds is not None and name not in only_kinds:
            continue
        if only is not None and only.isdisjoint(kind["variants"]):
            continue
        # a ranged flier at a spot that never held one needs room and a seat
        if shooter_cap and name in RANGED and not ranged and ((spot == "air" and not p["clear"]) or ranged_full):
            continue
        if spot == "floor" and name in GROUNDED and own != name and not (p["gentle"] if name in SLOPE_OK else p["flat"]):
            continue
        if name == "Sharks" and own != name and (p.get("up") or 0) < SHARK_ROOM:
            continue
        if name in FLOOR_WALKERS and own != name and spot in ("floor", "rhino", "roof", "wall") and (p.get("landing") or 0) < LANDING:
            continue
        if name == "Rhinos" and own != name and (p.get("charge") or 0) < RHINO_RUN:
            continue
        # Wilhelm screams when thrown off his cliff, so whatever stands there must be throwable
        if p["guid"] == WILHELM and name not in THROWN:
            continue
        if spot == "water" and ((name == "Slimes" and not p["surface"]) or (name == "Frogs" and not p["floor"])):
            continue
        if (not bash_only or "bash" in flags) and not (p["wet"] and "drowns" in flags):
            candidates.append(kind)
    if not candidates:
        return None
    # a kind by its table weight, then a variant
    draw = rng.randrange(sum(k["weight"] for k in candidates))
    chosen = candidates[-1]
    for kind in candidates:
        draw -= kind["weight"]
        if draw < 0:
            chosen = kind
            break
    variants = [dict(table()["variants"][i], index=i) for i in chosen["variants"]]
    if only_prefab:
        variants = [v for v in variants if v["prefab"] == only_prefab]
    elif keep_kind and p["prefab"] != LASER:
        # a laser shoots once a cycle, between beams that track Ori and take no bash
        variants = [v for v in variants if v["prefab"] != LASER]
    if only is not None:
        variants = [v for v in variants if v["index"] in only]
    if not variants:
        return None
    # elementals by vanilla frequency, every other kind's variants evenly
    weights = [v["count"] if chosen["name"] == "Elementals" else 1 for v in variants]
    draw = rng.randrange(sum(weights))
    for v, weight in zip(variants, weights):
        draw -= weight
        if draw < 0:
            return v["index"]
    return None


def arena_threats(rolls):
    """scene -> the KILLERS keys a miniboss room holds after this roll."""
    t = table()
    out = defaultdict(set)
    for p, r in zip(t["placements"], rolls):
        kind = t["variants"][r]["kind"] if isinstance(r, int) else p["kind"]  # a bonus-read entry is unknown
        if p["arena"] and kind in KILLERS:
            out[p["scene"]].add(kind)
    return {scene: sorted(kinds) for scene, kinds in sorted(out.items())}


def gated_edges(threats):
    """(home, target) -> the kinds a path there must be able to kill."""
    edges = defaultdict(set)
    for scene, kinds in threats.items():
        for edge in ARENA_EDGES.get(scene, ()):
            edges[edge].update(kinds)
    return {edge: sorted(kinds) for edge, kinds in edges.items()}


def kill_paths(path, kinds):
    """A path past a miniboss room: per kind there, as it is when it can kill one, else one copy per killer."""
    paths = [(tuple(path[0]),) + tuple(path[1:])]
    for kind in kinds:
        grown = []
        for p in paths:
            grown += [p] if any(token in KILLERS[kind] for token in p[1:]) else [p + (killer,) for killer in KILLERS[kind]]
        paths = list(dict.fromkeys(grown))
    return paths


def meta_line(rolls):
    return META_PREFIX + table()["version"] + ":" + ",".join("" if r is None else str(r) for r in rolls)


def rolls_of(line):
    """The rolls on an //EnemyRolls= line made against this table, else None."""
    if not isinstance(line, str) or not line.startswith(META_PREFIX):
        return None
    version, _, body = line[len(META_PREFIX):].partition(":")
    t = table()
    try:
        # "b<N>" reads bonus N's value in play and takes variant value - 1 (a plando's trick)
        rolls = [None if r == "" else r if re.match(r"^b\d+$", r) else int(r) for r in body.split(",")]
    except ValueError:
        return None
    if version != t["version"] or len(rolls) != len(t["placements"]):
        return None
    if any(isinstance(r, int) and not 0 <= r < len(t["variants"]) for r in rolls):
        return None
    return rolls


