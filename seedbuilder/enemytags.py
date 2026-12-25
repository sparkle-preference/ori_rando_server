"""Enemy tags: enemies roll freely, a slot narrows only where its roll would cut a place off, and the
logic follows the roll; every logic reader asks EnemyLogic.paths, which applies arena kills too. The game's own map
reads EnemyLogic.shut_line instead."""
import base64
import itertools
import math
import random
import re
import zlib

from seedbuilder import enemyroll
from seedbuilder.oriparse import get_areas, get_path_tags_from_pathsets, tag_text

# what a word in a tag's set means beyond a kind, a prefab or `vanilla`; bash is the kinds' own flag.
# shot: fires something that breaks a projectile barrier and takes a bash (not a laser: its shot is untried on barriers)
CAPABILITIES = {
    "shot": ("Frogs", "Worms", "Spiders", "Sharks", "floatTurretEnemyFire", "floatTurretEnemyWood"),
    "blast": ("Banelings", "DropSlugs"),
    "land": ("Fronkeys",),
}
START = "SunkenGladesRunaway"
# filters: (Ndbash), N or more double bashes there (Standard options, Normal); (Nchase), (Nsight), (Nrange),
# (Nhop): birds chasing, frogs seeing, worms and elementals shooting from, fronkeys hopping N or more
FILTER = re.compile(r"^\(([1-9][0-9]*)(dbash|chase|sight|range|hop)\)$")
# a distance filter -> the enemies.json variant column it reads and the minimums' fields that raise it
MEASURES = {"chase": ("chase", ("MaxDistanceFromStartPosition",)), "sight": ("sight", ("SeePlayerDistance",)),
            "range": ("range", ("Range", "TriggerDistance")), "hop": ("hop", ("JumpDistance",))}
# a frog acts only while its SeeSeinTrigger holds: from 20, and 4 more once engaged; floors raise a rolled one's 20
SIGHT_TRIGGER, SIGHT_HOLD = 20, 4
# a double bash is one hit, its second press throws Ori alone; off most bodies he then flies on through it, one more
BASH_DAMAGE = 5
ONE_HIT = ("Fronkeys", "Frogs")
# bash deals these nothing, so no count of double bashes kills one
UNHURT = ("Rhinos", "Banelings")
SHUT_PREFIX = "//EnemyShut="


class UnknownWord(KeyError):
    """A set word that is no kind, prefab or capability, or a filter FILTER doesn't know."""


_vocab = None
_slots = None
_variants_of = None
# (words, slot, floors) -> the rolls meeting them there, which depend on enemies.json alone
_expanded = {}
# floors -> (meta, what compiled() made of it)
_compiled = {}


def vocabulary():
    """Every set word but `vanilla` -> the prefabs it stands for."""
    global _vocab
    if _vocab is None:
        t = enemyroll.table()
        kinds = {k["name"]: frozenset(k["prefabs"]) for k in t["kinds"]}
        prefabs = {p: frozenset([p]) for k in t["kinds"] for p in k["prefabs"]}
        vocab = dict(prefabs)
        vocab.update(kinds)
        vocab["bash"] = frozenset(p for k in t["kinds"] if "bash" in k["flags"] for p in k["prefabs"])
        for word, members in CAPABILITIES.items():
            vocab[word] = frozenset(p for m in members for p in (kinds.get(m) or prefabs[m]))
        _vocab = vocab
    return _vocab


def slot_of(guid):
    """A placement's index in enemies.json by its guid, or None."""
    global _slots
    if _slots is None:
        _slots = {p["guid"]: i for i, p in enumerate(enemyroll.table()["placements"])}
    return _slots.get(guid)


def vanilla(slot):
    return enemyroll.table()["placements"][slot]["prefab"]


def rolls_of(prefabs, slot):
    """The rolls a slot holds one of these prefabs under: each such variant, and None (its own enemy) if it is one."""
    global _variants_of
    if _variants_of is None:
        by_prefab = {}
        for i, v in enumerate(enemyroll.table()["variants"]):
            by_prefab.setdefault(v["prefab"], []).append(i)
        _variants_of = by_prefab
    out = frozenset(i for p in prefabs for i in _variants_of.get(p, ()))
    return out | {None} if vanilla(slot) in prefabs else out


def health(slot, roll):
    """An enemy's health at a slot as the client sets it: a roll's scaled to the slot's zone, its own enemy's as it is,
    and in a purple door room (arena=hp) whatever rolls takes its own enemy's."""
    t = enemyroll.table()
    p = t["placements"][slot]
    v = t["variants"][p["variant"] if roll is None or p["arena"] else roll]
    zone = t["zones"].get(p["zone"])
    if roll is None or p["arena"] or not v["health"] or zone is None:
        return v["health"]
    return max(1, round(v["health"] * min(4.0, max(0.25, zone / v["home"]))))


def double_bashes(slot, roll):
    """How many double bashes an enemy's body takes at a slot: none without a body to bash, no end for one bash
    can't hurt."""
    t = enemyroll.table()
    kind = t["placements"][slot]["kind"] if roll is None else t["variants"][roll]["kind"]
    if kind in UNHURT:
        return math.inf
    if not any(k["name"] == kind and "bash" in k["flags"] for k in t["kinds"]):
        return 0
    return math.ceil((health(slot, roll) or 0) / (BASH_DAMAGE if kind in ONE_HIT else 2 * BASH_DAMAGE))


def measure(name, slot, roll, floors=False):
    """A distance filter's value (MEASURES) for an enemy at a slot: the slot's own enemy's as placed, a roll's its
    variant's, raised to the table's minimum in a world that plays the minimums (floors); 0 for an enemy without one.
    Sight is as far as the frog acts, so no farther than its trigger holds."""
    t = enemyroll.table()
    column, fields = MEASURES[name]
    v = t["variants"][t["placements"][slot]["variant"] if roll is None else roll]
    least = t["floors"].get(v["prefab"], {}) if v[column] and roll is not None and floors else {}
    value = max([v[column] or 0] + [least[f] for f in fields if f in least])
    if name == "sight" and value:
        return min(value, max([SIGHT_TRIGGER] + [least[f] for f in fields if f in least]) + SIGHT_HOLD)
    return value


def chase(slot, roll, floors=False):
    """A bird's chase range (MaxDistanceFromStartPosition), as measure() reads it."""
    return measure("chase", slot, roll, floors)


def expand(words, slot, floors=False):
    """A set's words -> the rolls that meet it at this slot, in a world that plays the enemy minimums or not: variant
    indices, and None for the slot's own enemy. Raises UnknownWord on a word nobody knows."""
    key = (tuple(words), slot, floors)
    if key in _expanded:
        return _expanded[key]
    vocab, t = vocabulary(), enemyroll.table()
    out = frozenset()
    for word in words:
        name, paren, filtered = word.partition("(")
        if name != "vanilla" and name not in vocab:
            raise UnknownWord(word)
        rolls = rolls_of(frozenset([vanilla(slot)]) if name == "vanilla" else vocab[name], slot)
        if filtered:
            m = FILTER.match(paren + filtered)
            if not m:
                raise UnknownWord(word)
            if m.group(2) == "dbash":
                rolls = frozenset(r for r in rolls if double_bashes(slot, r) >= int(m.group(1)))
            else:
                rolls = frozenset(r for r in rolls if measure(m.group(2), slot, r, floors) >= int(m.group(1)))
        out |= rolls
    # a drop slime hanging over the spot is out of reach of whatever a tag asks of it
    p = t["placements"][slot]
    _expanded[key] = out - frozenset(i for k in t["kinds"] if enemyroll.hanging(p, k) for i in k["variants"])
    return _expanded[key]


def _compile(tag, names, floors=False):
    """A parsed tag -> branches of (slot, rolls), one atom per slot. Raises ValueError."""
    out = []
    for branch in tag:
        atoms = {}
        for name, words in branch:
            slot = slot_of(names.get(name))
            if slot is None:
                raise ValueError("%s's guid is not in enemies.json" % name)
            try:
                rolls = expand(words, slot, floors)
            except UnknownWord as e:
                raise ValueError("%s:%s: %s is not a kind, prefab or capability" % (name, "+".join(words), e.args[0]))
            atoms[slot] = atoms[slot] & rolls if slot in atoms else rolls
        out.append(tuple(sorted(atoms.items())))
    return tuple(out)


def compiled(meta, floors=False):
    """{(home, target): (each path's tag or None, the pathless conn's tag or None)} for every tagged edge in a world that
    plays the enemy minimums or not, and the problems met on the way; a tag that won't compile is left off."""
    if _compiled.get(floors, (None,))[0] is meta:
        return _compiled[floors][1]
    names = meta.get("enemy", {}).get("names", {})
    edges, problems = {}, []

    def one(tag, where):
        if tag is None:
            return None
        try:
            return _compile(tag, names, floors)
        except ValueError as e:
            problems.append("%s: %s" % (where, e))
            return None

    for home, info in meta["homes"].items():
        for target, conn in info["conns"].items():
            if "enemy" not in conn and "enemy_free" not in conn:
                continue
            where = "%s -> %s" % (home, target)
            tags = [one(tag, where) for tag in conn.get("enemy", [])] or None
            edges[(home, target)] = (tags, one(conn.get("enemy_free"), where))
    _compiled[floors] = (meta, (edges, problems))
    return edges, problems


def _plain(branch):
    return all(None in rolls for _, rolls in branch)


def vanilla_meets(tag):
    return any(_plain(branch) for branch in tag)


def path_tags(logic_paths):
    """A world's path tags."""
    return get_path_tags_from_pathsets(list(logic_paths))


def is_lure(path):
    """Whether a path needs an enemy brought along: under enemy rando it counts only where its tag names that enemy."""
    return any(t.endswith("Lure") for t in path[0])


def off_tokens(variations):
    """The requirement tokens these variations never grant: a path naming one never counts."""
    on = {getattr(v, "value", v) for v in variations or ()}
    off = {"OpenWorld", "Keysanity"} - on
    if "ClosedDungeons" in on:
        off |= {"Open", "TPGinso", "TPHoru"}
    return frozenset(off)


def tokens(meta):
    """Every requirement token in areas.ori."""
    return {tok for info in meta["homes"].values() for conn in info["conns"].values() for path in conn["paths"] for tok in path[1:]}


def _usable(path_tags, off):
    """Whether a path counts at these path tags, for a player holding everything."""
    enabled = set(path_tags)
    return lambda path: set(path[0]) <= enabled and not any(tok in off for tok in path[1:])


def uses(meta, path_tags, off=(), floors=False):
    """slot -> the sets a repair may narrow it to at these path tags and off tokens: its atoms in the vanilla-met
    branches of the tags that gate an edge, in file order."""
    out = {}
    for edges in _graph(meta, _usable(path_tags, off), floors).values():
        for _, tags in edges:
            for branch in [b for tag in tags or () for b in tag if _plain(b)]:
                for slot, rolls in branch:
                    sets = out.setdefault(slot, [])
                    if rolls not in sets:
                        sets.append(rolls)
    return out


def role_prefabs(placement):
    """The prefabs a placement's enemies.json role lets it roll, or None for no role."""
    role = (placement["role"] or "").rstrip("!")
    t = enemyroll.table()
    if not role:
        return None
    if role == "keep":
        return frozenset(p for k in t["kinds"] if enemyroll.same_family(k["name"], placement["kind"]) for p in k["prefabs"])
    if role.startswith("kinds:"):
        return frozenset(p for k in t["kinds"] if k["name"] in role[6:].split("+") for p in k["prefabs"])
    return frozenset([role[7:]])


def bound(slot):
    """Every roll a slot may take under any options when a pin, its role or the Wilhelm rule holds it, else None."""
    t = enemyroll.table()
    p = t["placements"][slot]
    if p["pinned"]:
        return frozenset([None])
    if p["role"]:
        return rolls_of(role_prefabs(p) | {p["prefab"]}, slot)
    if p["guid"] == enemyroll.WILHELM:
        thrown = frozenset(q for k in t["kinds"] if k["name"] in enemyroll.THROWN for q in k["prefabs"])
        return rolls_of(thrown | {p["prefab"]}, slot)
    return None


def _sure(branch):
    """Whether a pin, a role or the Wilhelm rule makes every roll meet this branch."""
    return all(bound(slot) is not None and bound(slot) <= rolls for slot, rolls in branch)


def rolled(rolls):
    """Each placement's roll as a tag's set holds it: a variant index, or None for its own enemy; a bonus-read entry
    (b<N>) counts as its own enemy, as arena_threats reads it."""
    n = len(enemyroll.table()["variants"])
    return [r if isinstance(r, int) and 0 <= r < n else None for r in rolls]


def prefab_of(roll, slot):
    return vanilla(slot) if roll is None else enemyroll.table()["variants"][roll]["prefab"]


def path_key(home, target, words=""):
    """A path's 24-bit name on the //EnemyShut= line, as the client works it out (OriParse.PathKey); a free way has no words."""
    return zlib.crc32(("%s %s %s" % (home, target, words)).encode("utf-8")) & 0xffffff


class EnemyLogic(object):
    """One world's roll read against the tags and the arena kill rule. floors: the world plays the enemy minimums; None for
    a roll older than the tags, which kept the enemies every tagged path counts on, so the tags go unread and no lure path counts."""

    def __init__(self, rolls, meta=None, floors=False):
        t = enemyroll.table()
        self.meta = meta if meta is not None else get_areas()
        self.edges = {} if floors is None else compiled(self.meta, floors)[0]
        # a roll stored against an older table reads as vanilla past its end
        rolls = list(rolls)[:len(t["placements"])] + [None] * (len(t["placements"]) - len(rolls))
        self.rolled = rolled(rolls)
        self.kills = enemyroll.gated_edges(enemyroll.arena_threats(rolls))
        self.lures = {(home, target) for home, info in self.meta["homes"].items() for target, conn in info["conns"].items()
                      if any(map(is_lure, conn["paths"]))}

    def met(self, tag):
        return any(all(self.rolled[slot] in rolls for slot, rolls in branch) for branch in tag)

    def touched(self):
        """The edges whose paths can differ from the file's under some roll."""
        return set(self.edges) | set(self.kills) | self.lures

    def paths(self, home, target, conn, kills=True):
        """The edge's paths under this roll: [] is free, None is closed."""
        base = conn["paths"]
        tags, free = self.edges.get((home, target), (None, None))
        if not base:
            return [] if free is None or self.met(free) else None
        grow = self.kills.get((home, target)) if kills else None
        if tags is None and not grow and (home, target) not in self.lures:
            return base
        out = []
        for path, tag in zip(base, tags or itertools.repeat(None)):
            if self.counts(path, tag):
                out += enemyroll.kill_paths(path, grow) if grow else [path]
        return out or None

    def counts(self, path, tag):
        """Whether a path with this tag, or None, is in logic under this roll."""
        return not is_lure(path) if tag is None else self.met(tag)

    def shut_line(self):
        """The //EnemyShut= line for the game's own logic map: the key of each path this roll leaves out, three bytes apiece
        in base64. Written even when there are none: without the line the game leaves out every lure path."""
        shut, counted = set(), set()
        for home, info in self.meta["homes"].items():
            for target, conn in info["conns"].items():
                tags, free = self.edges.get((home, target), (None, None))
                ways = zip(conn["paths"], conn["words"], tags or itertools.repeat(None)) if conn["paths"] else [([[]], "", free)]
                for path, words, tag in ways:
                    (counted if self.counts(path, tag) else shut).add(path_key(home, target, words))
        # a key that a counted path shares would shut that path too
        keys = sorted(shut - counted)
        return SHUT_PREFIX + base64.b64encode(b"".join(k.to_bytes(3, "big") for k in keys)).decode()


def _graph(meta, usable, floors=False):
    """home -> [(target, tags)] for each edge a player holding everything may take; tags None, or any one opens it."""
    edges, _ = compiled(meta, floors)
    graph = {}
    for home, info in meta["homes"].items():
        out = graph[home] = []
        for target, conn in info["conns"].items():
            tags, free = edges.get((home, target), (None, None))
            if not conn["paths"]:
                out.append((target, None if free is None else (free,)))
                continue
            counted = [tag for path, tag in zip(conn["paths"], tags or itertools.repeat(None))
                       if usable(path) and not (tag is None and is_lure(path))]
            if counted:
                out.append((target, None if None in counted else tuple(dict.fromkeys(counted))))
    return graph


def _met(now):
    return lambda tag: any(all(now[slot] in s for slot, s in branch) for branch in tag)


def _reach(graph, start, met=None):
    """Every home and pickup reached from the start; met None opens every edge."""
    seen, todo = {start}, [start]
    while todo:
        for target, tags in graph.get(todo.pop(), ()):
            if target not in seen and (tags is None or met is None or any(map(met, tags))):
                seen.add(target)
                todo.append(target)
    return seen


def _cut(graph, reached):
    """place -> the tags on its edges from reached places, for each place the walk missed beside one, in file order."""
    out = {}
    for home, edges in graph.items():
        if home in reached:
            for target, tags in edges:
                if target not in reached:
                    out.setdefault(target, {}).update(dict.fromkeys(tags))
    return out


def past_vanilla(meta, path_tags, off=(), start=START):
    """Every home and pickup a player holding everything reaches while each enemy is vanilla."""
    return _reach(_graph(meta, _usable(path_tags, off)), start)


def _frontier(graphs, start, met):
    """place -> its tags with a vanilla-met branch, for each place cut off under met in a graph that one of them reopens."""
    out = {}
    for graph in graphs:
        for place, tags in _cut(graph, _reach(graph, start, met)).items():
            plain = [tag for tag in tags if vanilla_meets(tag)]
            if plain:
                out.setdefault(place, plain)
    return out


def _pick(tags, now, allowed, key):
    """The vanilla-met (tag, branch) that moves the fewest slots off their roll, then takes the fewest prefabs."""
    every = frozenset(range(len(enemyroll.table()["variants"]))) | {None}
    scored = []
    for tag in tags:
        for branch in filter(_plain, tag):
            moved = sum(now[slot] not in s for slot, s in branch)
            taken = sum(len({prefab_of(r, slot) for r in allowed.get(slot, every) - s}) for slot, s in branch)
            scored.append(((moved, taken), tag, branch))
    low = min(score for score, _, _ in scored)
    tied = [(tag, branch) for score, tag, branch in scored if score == low]
    return tied[random.Random(key).randrange(len(tied))] if len(tied) > 1 else tied[0]


def _narrow(graphs, start, rolls, allowed, key):
    """One pass: a branch per place the roll cuts off, in file order, as if earlier picks held; each pick the rest
    make needless is dropped, latest first, and allowed narrows by the others. Returns the slots narrowed."""
    now = rolled(rolls)
    met = _met(now)

    def cut(picks):
        held = {tag for tag, _ in picks}
        return _frontier(graphs, start, lambda tag: tag in held or met(tag))

    picks, work = [], dict(allowed)
    while True:
        places = cut(picks)
        if not places:
            break
        place, tags = next(iter(places.items()))
        picks.append(_pick(tags, now, work, "%s|%s" % (key, place)))
        for slot, s in picks[-1][1]:
            work[slot] = work[slot] & s if slot in work else s
    for k in reversed(range(len(picks))):
        if not cut(picks[:k] + picks[k + 1:]):
            del picks[k]
    narrowed = set()
    for _, branch in picks:
        for slot, s in branch:
            allowed[slot] = allowed[slot] & s if slot in allowed else s
            narrowed.add(slot)
    return narrowed


def roll_world(seed, world, opts, path_tags, off=(), meta=None, floors=False, start=START, earlier=()):
    """A world's roll: free, then repaired. While it cuts off a place the all-vanilla roll reaches, the slots of
    one vanilla-met branch of a tag reopening each such place narrow to the rolls meeting it, and it rolls again.
    floors: the world plays the enemy minimums. earlier: the off tokens of leaner hands it plays through first, whose
    places are kept the same way."""
    meta = meta if meta is not None else get_areas()
    rolls = enemyroll.roll(seed, world, opts)
    graphs = [_graph(meta, _usable(path_tags, hand), floors) for hand in dict.fromkeys((*earlier, frozenset(off)))]
    gates = {tag for graph in graphs for edges in graph.values() for _, tags in edges for tag in tags or ()}
    allowed = {}
    # a narrowed set keeps the vanilla roll() falls back to, so its tag stays met: each pass narrows a new tag
    for _ in range(len(gates) + 1):
        narrowed = _narrow(graphs, start, rolls, allowed, "%s|%s" % (seed, world))
        if not narrowed:
            return rolls
        scenes = {enemyroll.table()["placements"][slot]["scene"] for slot in narrowed}
        rolls = enemyroll.roll(seed, world, opts, allowed, (rolls, scenes))
    # reached only if roll() strays outside its allowed sets; the slot's own enemy meets every vanilla-met branch
    own = frozenset([None])
    while True:
        cut = _frontier(graphs, start, _met(rolled(rolls)))
        pins = {slot for tags in cut.values() for tag in tags for branch in filter(_plain, tag) for slot, _ in branch
                if allowed.get(slot) != own}
        if not pins:
            return rolls
        for slot in pins:
            allowed[slot] = own
        rolls = enemyroll.roll(seed, world, opts, allowed)


def graph_overrides(rolls, meta=None, floors=False, tags=()):
    """The AP yaml's graph_overrides: each tagged edge whose paths this roll changes, in graph.json's shape. The yaml's
    pathsets hold no lures, so a lure path that counts at the world's path tags goes in without any."""
    logic = EnemyLogic(rolls, meta, floors)
    out = []
    for home, target in logic.edges:
        conn = logic.meta["homes"][home]["conns"][target]
        paths = logic.paths(home, target, conn, kills=False)
        plain = [p for p in conn["paths"] if not is_lure(p)]
        counted = [p for p in paths or () if not is_lure(p)]
        counted += [((), *p[1:]) for p in paths or () if is_lure(p) and set(p[0]) <= set(tags)]
        if not counted and (plain or paths is None and not conn["paths"]):
            out.append({"home": home, "target": target, "remove": True})
        elif counted != plain:
            out.append({"home": home, "target": target,
                        "paths": [{"tags": list(p[0]), "reqs": list(p[1:])} for p in counted]})
    return out


def lint(meta):
    """What is wrong with the file's enemy tags, one line each; empty when nothing is."""
    t = enemyroll.table()
    enemy = meta.get("enemy", {})
    names = enemy.get("names", {})
    problems = []
    seen = {}
    for name, guid in names.items():
        if slot_of(guid) is None:
            problems.append("--@name %s: guid %s is not in enemies.json" % (name, guid))
        elif guid in seen:
            problems.append("--@name %s: %s already names that placement" % (name, seen[guid]))
        seen.setdefault(guid, name)
    for word, members in CAPABILITIES.items():
        known = {k["name"] for k in t["kinds"]} | {p for k in t["kinds"] for p in k["prefabs"]}
        problems += ["capability %s names %s, which enemies.json lacks" % (word, m) for m in members if m not in known]
    for name, words in enemy.get("sets", {}).items():
        if name == "vanilla" or name in vocabulary():
            problems.append("--@set %s: that word already means something in a set" % name)
        problems += ["--@set %s: %s is not a kind, prefab or capability" % (name, w) for w in words
                     if w.partition("(")[0] != "vanilla" and w.partition("(")[0] not in vocabulary()]
    named = {}
    for name, guid in names.items():
        named.setdefault(slot_of(guid), name)

    def unbound(pair):
        """A branch every roll meets with the minimums and without, beside others that then never bind, as text."""
        sure = [[branch for branch in tag if _sure(branch)] for tag in pair]
        if all(0 < len(s) < len(tag) for s, tag in zip(sure, pair)):
            return " ".join(named.get(slot, "#%d" % slot) for slot, _ in sure[0][0])
        return None

    never = "every roll meets %s, so the other branches never bind"
    for name, tag in enemy.get("conds", {}).items():
        try:
            pair = [_compile(tag, names, floors) for floors in (False, True)]
        except ValueError as e:
            problems.append("--@cond %s: %s" % (name, e))
            continue
        if not vanilla_meets(pair[0]):
            problems.append("--@cond %s: no branch is met by the vanilla enemies (%s)" % (name, tag_text(tag)))
        elif unbound(pair):
            problems.append("--@cond %s: %s" % (name, never % unbound(pair)))
    edges, compile_problems = compiled(meta)
    floored, _ = compiled(meta, True)
    problems += compile_problems
    tags = list(enemy.get("conds", {}).values())
    for info in meta["homes"].values():
        for conn in info["conns"].values():
            tags += [tag for tag in conn.get("enemy") or () if tag] + ([conn["enemy_free"]] if "enemy_free" in conn else [])
    for name, word in dict.fromkeys((name, w) for tag in tags for branch in tag for name, words in branch for w in words):
        slot = slot_of(names.get(name))
        if slot is None:
            continue
        bare = word.partition("(")[0]
        try:
            pair = [(expand((word,), slot, floors), expand((bare,), slot, floors)) for floors in (False, True)]
        except UnknownWord:
            continue
        if not any(got for got, _ in pair):
            problems.append("%s:%s: no enemy there meets it" % (name, word))
        elif bare != word and all(got == every for got, every in pair):
            problems.append("%s:%s: every %s roll there meets the filter" % (name, word, bare))
    for (home, target), (tags, free) in edges.items():
        conn = meta["homes"][home]["conns"][target]
        tags_on, free_on = floored[(home, target)]
        pairs = [(", " + " ".join(path[1:]), pair) for path, pair in zip(conn["paths"], zip(tags or (), tags_on or ()))]
        for where, pair in pairs + [("", (free, free_on))]:
            if pair[0] is not None and not vanilla_meets(pair[0]):
                problems.append("%s -> %s%s: no branch is met by the vanilla enemies" % (home, target, where))
            elif pair[0] is not None and unbound(pair):
                problems.append("%s -> %s%s: %s" % (home, target, where, never % unbound(pair)))
    return problems


def report(meta, presets, floors=False):
    """Lines for a person: the lint, then per preset each slot a repair may narrow under some variations, the sets
    it may narrow to, and what its role leaves of each."""
    t = enemyroll.table()
    lines = ["lint: %s" % (problem) for problem in lint(meta)] or ["lint: clean"]
    offs = list(dict.fromkeys(off_tokens(on) for n in range(4)
                              for on in itertools.combinations(("OpenWorld", "Keysanity", "ClosedDungeons"), n)))
    for name, logic_paths in presets.items():
        sets = {}
        for off in offs:
            for slot, found in uses(meta, path_tags(lp.value for lp in logic_paths), off, floors).items():
                have = sets.setdefault(slot, [])
                have += [s for s in found if s not in have]
        lines.append("%s: %d tagged slots" % (name, len(sets)))
        for slot in sorted(sets):
            p = t["placements"][slot]
            role = role_prefabs(p)
            role = None if role is None else rolls_of(role, slot)
            lines.append("  #%d %s (%s, role %s): %s%s" % (
                slot, p["guid"], p["prefab"], p["role"], " | ".join(set_text(slot, s) for s in sets[slot]),
                "" if role is None else "; role leaves %s" % " | ".join(set_text(slot, s & role) for s in sets[slot])))
    return lines


def set_text(slot, rolls):
    """A set of rolls for a person: its prefabs, each a share of its variants where the set holds only some."""
    out = []
    for prefab in sorted({prefab_of(r, slot) for r in rolls}):
        every = rolls_of(frozenset([prefab]), slot) - {None}
        held = every & rolls
        out.append(prefab if held == every else "%s(%d of %d)" % (prefab, len(held), len(every)))
    return "+".join(out)


if __name__ == "__main__":
    import sys
    from enums import presets
    print("\n".join(report(get_areas(sys.argv[1] if len(sys.argv) > 1 else ""), presets)))
