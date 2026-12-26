from seedbuilder.oriparse import get_areas, hardest_pathset_from_tags
from seedbuilder.enemytags import EnemyLogic
from seedbuilder.entrances import SHARD_TELEPORTERS, is_door_edge, keys_only_for_doors
from collections import defaultdict, Counter
from pickups import Pickup

initial_area_by_spawn = {
    "Glades": "SunkenGladesRunaway",
    "Grove": "SpiritTreeRefined",
    "Swamp": "SwampTeleporter",
    "Grotto": "MoonGrotto",
    "Forlorn": "ForlornTeleporter",
    "Valley": "ValleyTeleporter",
    "Horu": "HoruTeleporter",
    "Ginso": "GinsoTeleporter",
    "Sorrow": "SorrowTeleporter",
    "Blackroot": "BlackrootGrottoConnection",
}

class PlayerState(object):
    name_from_id = {
        ("SK", 0): 'Bash', ("SK", 2): 'ChargeFlame', ("SK", 3): 'WallJump', ("SK", 4): 'Stomp', ("SK", 5): 'DoubleJump',
        ("SK", 8): 'ChargeJump', ("SK", 12): 'Climb', ("SK", 14): 'Glide', ("SK", 50): 'Dash', ("SK", 51): 'Grenade',
        ("EV", 0): 'GinsoKey', ("EV", 1): 'Water', ("EV", 2): 'ForlornKey', ("EV", 3): 'Wind', ("EV", 4): 'HoruKey',
        ("TP", "Swamp"): 'TPSwamp', ("TP", "Grove"): 'TPGrove', ("TP", "Valley"): 'TPValley', ("TP", "Horu"): 'TPHoru',
        ("TP", "Ginso"): 'TPGinso', ("TP", "Grotto"): 'TPGrotto', ("TP", "Forlorn"): 'TPForlorn',
        ("TP", "Sorrow"): 'TPSorrow', ("TP", "Blackroot"): 'TPBlackroot', ("TP", "Glades"): 'TPGlades', 
    }

    def add_to_inventory(self, pickup, removed, count):
        if not pickup:
            return
        if (pickup.code, pickup.id) in PlayerState.name_from_id:
            self.has[PlayerState.name_from_id[(pickup.code, pickup.id)]] = (0 if removed else count)
        elif pickup.code == "RB":
            if pickup.id in [17, 19, 21]:
                self.has["RB%s" % pickup.id] += (-count if removed else count)
        elif pickup.code in ["HC", "EC", "KS", "MS", "AC"]:
            self.has[pickup.code] += (-count if removed else count)

    def __init__(self, pickinfos):
        self.has = Counter()
        self.has["HC"] = 3
        self.wv = self.ss = self.gs = 0
        pickinfos = [x for x in pickinfos if len(x) == 4]
        for code, id, count, removed in pickinfos:
            if code in ["EX", "HN", "SH"]:
                continue
            pickup = Pickup.n(code, id)
            if code in ["MU", "RP"]:
                for child in pickup.children:
                    self.add_to_inventory(child, removed, count)
            else:
                self.add_to_inventory(pickup, removed, count)
        if self.has["RB17"] == 5:
            self.has['GinsoKey'] = 1
        if self.has["RB19"] == 5:
            self.has['ForlornKey'] = 1
        if self.has["RB21"] == 5:
            self.has['HoruKey'] = 1

# the whole standard pool in hand
FULL_INVENTORY = dict.fromkeys(PlayerState.name_from_id.values(), 1)
FULL_INVENTORY.update({"HC": 15, "EC": 15, "AC": 33, "KS": 40, "MS": 11})

def full_state(without=()):
    """A player holding everything but the named items."""
    state = PlayerState([])
    for item, count in FULL_INVENTORY.items():
        state.has[item] = count
    for item in without:
        state.has[item] = 0
    return state

class Area(object):
    def __init__(self, name):
        self.name = name
        self.conns = []
    def get_reachable(self, state, modes, spendKS=False, tiers=None, enemy=None):
        """enemy: Map.enemy's edges, standing in for this area's own."""
        reachable = {}
        for conn in self.conns:
            if enemy and (self.name, conn.target) in enemy:
                conn = enemy[(self.name, conn.target)]
                if conn is None:
                    continue
            tier = tiers.get((self.name, conn.target)) if tiers else None
            active, conns, ksSpent = conn.is_active(state, modes, tier)
            if not spendKS and ksSpent > 0:
                continue
            if active:
                state.has['KS'] -= ksSpent
                reachable[conn.target] = conns
        return reachable


longform_to_code = {"Health": ["HC"], "Energy": ["EC"], "Ability": ["AC"], "Keystone": ["KS"], "Mapstone": ["MS"], "Free": []}

class Connection(object):
    def __init__(self, target):
        self.target = target
        self.reqs = defaultdict(list)
    def is_active(self, state, modes, tier=None):
        if tier is not None:
            return self.tier_active(state, modes, tier)
        res = [reqs for mode in modes for reqs in self.reqs[mode] if not reqs.cnt - state.has]
        if not res:
            return (False, [], 0)
        least_ks = min([r.cnt["KS"] for r in res])
        cheapest = [req for req in res if req.cnt["KS"] <= least_ks]
        return (True, cheapest, least_ks)

    def tier_active(self, state, modes, tier):
        # a tiered door charges lifetime keystones against its threshold and spends none
        res = []
        for mode in modes:
            for reqs in self.reqs[mode]:
                need = Counter(reqs.cnt)
                ks = need.pop("KS", 0)
                if not (need - state.has) and (not ks or state.has["KS"] >= tier):
                    res.append(reqs)
        return (bool(res), res, 0)
    def __str__(self):
        return "Connection to %s: %s" % (self.target, "\n".join(["%s: %s" % (mode, "|".join([str(x) for x in req])) for mode, req in self.reqs.items()]))

    def add_requirements(self, req, mode):
        def translate(req_part):
            """An areas.ori requirement as the list of items it stands for."""
            if req_part in longform_to_code:
                return longform_to_code[req_part]
            if '=' not in req_part:
                return [req_part]
            item, _, count = req_part.partition("=")
            count = int(count)
            if item in longform_to_code:
                return count * longform_to_code[item]
            return count * [item]
        self.reqs[mode].append(Req([t_part for part in req for t_part in translate(part)]))

class Req(object):
    def __init__(self, req):
        self.cnt = Counter(req)
    def __str__(self):
        return str(self.cnt)
    def __eq__(self, other):
        return other and not ((self.cnt - other.cnt) or (other.cnt - self.cnt))
    def __hash__(self):
        return hash(tuple(self.cnt.items()))

FREE = Req([])

def connection(name, target, paths, entrance):
    """An edge's paths as a Connection; no paths is free."""
    conn = Connection(target)
    if not paths:
        conn.add_requirements([], "casual-core")
    for path in paths:
        if entrance:
            path = keys_only_for_doors(name, target, path)
            if name == "TeleporterNetwork" and target in SHARD_TELEPORTERS:
                path = list(path) + [SHARD_TELEPORTERS[target][0]]
        conn.add_requirements(path[1:], hardest_pathset_from_tags(path[0]))
    return conn

class Map(object):
    areas = {}
    # an Entrance world's map: keys as keys_only_for_doors leaves them, no door-to-door wiring
    entrance_areas = {}
    meta = None
    # (entrance, rolls, floors) -> Map.enemy's answer; cleared whole when full
    enemy_edges = {}
    ENEMY_EDGES_KEPT = 64

    @staticmethod
    def build(entrance=False):
        areas = {}
        meta = Map.meta = get_areas()
        for name, area_data in meta["homes"].items():
            area = Area(name)
            for target, conn_data in area_data["conns"].items():
                if entrance and is_door_edge(name, target):
                    continue
                if conn_data["type"] == "pickup" and target not in areas:
                    areas[target] = Area(target)
                area.conns.append(connection(name, target, conn_data["paths"], entrance))
            areas[area.name] = area
        # published whole, so a concurrent caller never walks a half-built map
        if entrance:
            Map.entrance_areas = areas
        else:
            Map.areas = areas

    @staticmethod
    def enemy(rolls, entrance=False, floors=False):
        """{(home, target): Connection, or None when closed} for each edge an enemy roll changes; floors: the world
        plays the enemy minimums."""
        key = (entrance, tuple(rolls), floors)
        edges = Map.enemy_edges.get(key)
        if edges is None:
            meta = Map.meta or get_areas()
            logic = EnemyLogic(rolls, meta, floors)
            edges = {}
            for home, target in logic.touched():
                conn_data = meta["homes"].get(home, {"conns": {}})["conns"].get(target)
                if conn_data is None or (entrance and is_door_edge(home, target)):
                    continue
                paths = logic.paths(home, target, conn_data)
                edges[(home, target)] = None if paths is None else connection(home, target, paths, entrance)
            kept = Map.enemy_edges if len(Map.enemy_edges) < Map.ENEMY_EDGES_KEPT else {}
            # published whole, like the map
            Map.enemy_edges = {**kept, key: edges}
        return edges

    @staticmethod
    def get_reachable_areas(state, modes, spawn="Glades", need_reached_with=True, ks_tiers=None, door_edges=None, enemy_rolls=None,
                            enemy_floors=False):
        """door_edges ({door: {target door}}) makes this an Entrance world walked through only those doors;
        enemy_rolls, an enemy rando world's roll, makes its paths follow the roll, with the enemy minimums if enemy_floors."""
        if door_edges is None:
            if not Map.areas:
                Map.build()
            areas = Map.areas
        else:
            if not Map.entrance_areas:
                Map.build(entrance=True)
            areas = Map.entrance_areas
            # "SHARDS" in modes: the seed's key mode, whose teleporters want two shards; any other mode, none
            for token, shard in SHARD_TELEPORTERS.values():
                state.has[token] = 1 if "SHARDS" not in modes or state.has[shard] >= 2 else 0
        enemy = Map.enemy(enemy_rolls, door_edges is not None, enemy_floors) if enemy_rolls else None

        def step(curr, spendKS):
            reachable = areas[curr].get_reachable(state, modes, spendKS, ks_tiers, enemy)
            for target in (door_edges or {}).get(curr, ()):
                reachable.setdefault(target, [FREE])
            return reachable

        reached_with = defaultdict(set)
        unchecked_areas = { initial_area_by_spawn[spawn] if spawn in initial_area_by_spawn else "SunkenGladesRunaway" }
        reachable_areas = set()
        if "CLOSED_DUNGEON" not in modes:
            state.has["Open"] = 1
        else:
            state.has["TPGinso"] = 0
            state.has["TPHoru"] = 0
        if "OPEN_WORLD" in modes:
            state.has["OpenWorld"] = 1
        needs_ks_check = set()
        # min(), not set.pop(): keystone spending follows visit order, which must not depend on the hash seed
        while len(unchecked_areas) > 0:
            curr = min(unchecked_areas)
            unchecked_areas.discard(curr)
            reachable_areas.add(curr)
            needs_ks_check.add(curr)
            reachable = step(curr, False)
            for k, v in reachable.items():
                reached_with[k] |= set(v)
            unchecked_areas |= set([r for r in reachable.keys() if r not in reachable_areas])
            while len(unchecked_areas) < len(needs_ks_check):
                curr = min(needs_ks_check)
                needs_ks_check.discard(curr)
                reachable = step(curr, True)
                for k, v in reachable.items():
                    reached_with[k] |= set(v)
                unchecked_areas |= set([r for r in reachable.keys() if r not in reachable_areas])

        mapstone_cnt = min(len([a for a in reachable_areas if a.endswith("Map")]), state.has["MS"])
        if mapstone_cnt == 9 and state.has["MS"] < 11:
            mapstone_cnt -= 1
        if mapstone_cnt == 8 and state.has["MS"] < 9:
            mapstone_cnt -= 1
        ms_areas = ["MS%s" % i for i in range(1, mapstone_cnt + 1)]
        if "FronkeyFight" in reachable_areas:
            reachable_areas.add("SunkenGladesFirstEC") 
        if need_reached_with:
            return {area: list(reached_with[area]) for area in (sorted(reachable_areas) + ms_areas)}
        else:
            return sorted(reachable_areas) + ms_areas
