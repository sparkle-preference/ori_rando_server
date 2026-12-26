import math
import random
import logging as log
import xml.etree.ElementTree as XML
from collections import OrderedDict, defaultdict, Counter
from enums import KeyMode, PathDifficulty, ShareType, Variation, MultiplayerGameType
from pickups import Pickup
from util import compose_multi_value, spawn_defaults, decompose_multi_value
from hashlib import sha256
from seedbuilder.oriparse import get_areas, get_path_tags_from_pathsets
from seedbuilder.relics import relics
from seedbuilder import enemyopts, enemyroll, enemytags
from seedbuilder.entrances import DOORS, door_key, keys_only_for_doors

def stable_string_hash(s):
    """Process-independent hash (str hash() is salted per process)."""
    return int(sha256(s.encode(encoding='UTF-8')).hexdigest(), 16)

longform_to_code = {"Health": ["HC"], "Energy": ["EC"], "Ability": ["AC"], "Keystone": ["KS"], "Mapstone": ["MS"], "Free": []}
key_to_shards = {"GinsoKey": ["WaterVeinShard"] * 5, "ForlornKey": ["GumonSealShard"] * 5, "HoruKey": ["SunstoneShard"] * 5}
keysanity_map = {
    "GladesPoolKeys": ["Glades Pool Keystone"] * 2, "LowerSpiritCavernsKeys": ["Lower Spirit Caverns Keystone"] * 2, "GrottoKeys": ["Grotto Keystone"] * 2,
    "SwampKeys": ["Swamp Keystone"] * 2, "UpperSpiritCavernsKeys": ["Upper Spirit Caverns Keystone"] * 4, "LowerGinsoKeys": ["Lower Ginso Keystone"] * 4, 
    "UpperGinsoKeys": ["Upper Ginso Keystone"] * 4, "MistyKeys": ["Misty Keystone"] * 4, "ForlornKeys": ["Forlorn Keystone"] * 4, 
    "LowerSorrowKeys": ["Lower Sorrow Keystone"] * 4, "MidSorrowKeys": ["Mid Sorrow Keystone"] * 4, "UpperSorrowKeys": ["Upper Sorrow Keystone"] * 4
}
# At most one warp per subarea; (warpName, x, y, area from TP name, logicLocation, logicCost).
warp_targets2 = [
    [
        # inner swamp
        #("Stomp Miniboss", 915, -115, "Swamp", None, None), Swapped out for the CJ pickup because it is less work.
        ("Stomp Tree Roof", 917, -70, "Swamp", "StompAreaRoofExpWarp", 41),
        ("Swamp Swim", 790, -195, "Swamp", "SwampWaterWarp", 41),
        ("Inner Swamp EC", 720, -95, "Swamp", "InnerSwampSkyArea", 41),
    ],
    [
        # gumo's hideout
        ("Above Grotto Crushers", 580, -345, "Grotto", "AboveGrottoCrushersWarp", 41),
        ("Grotto Energy Vault", 513, -440, "Grotto", "GrottoEnergyVaultWarp", 41),
        ("Water Vein", 506, -246, "Grotto", "WaterVeinArea", 41), 
    ],
    [
        # blackroot
        # ("Lower Blackroot Laser AC", 417, -435)
        ("Dash Plant", 310, -230, "Blackroot", "DashPlantAccess", 41),
        ("Right of Grenade Area", 258, -382, "Blackroot", "GrenadeAreaAccess", 41),
        ("Lost Grove Laser Lever", 499, -505, "Blackroot", "LostGroveLaserLeverWarp", 53),
    ],
    [
        # hollow grove
        ("Above Cflame Tree EX", -13, -96, "Grove", "AboveChargeFlameTreeExpWarp", 41),
        ("Spidersack Energy Door", 70, -110, "Grove", "SpiderSacEnergyDoorWarp", 41),
        ("Death Gauntlet Roof", 328, -176, "Grove", "DeathGauntletRoof", 41),
        #("Spider Lake Roof Spikes", 194, -100), # This is a bad idea.
        
    ],
    [
        # hollow grover
        # ("Horu Fields Plant", 127, 20), Replaced with below
        ("Horu Fields Push Block", 77, 11, "Grove", "HoruFieldsPushBlock", 41),
        #("Horu Fields AC", 170, -35)
        ("Kuro CS AC", 330, -63, "Grove", "HollowGroveTreeAbilityCellWarp", 41),
        ("Butter Cell Floor", 380, -143, "Grove", "GroveWaterStompAbilityCellWarp", 41),
    ],
    [
        # outer swamp
        ("Outer Swamp HC", 585, -68, "Swamp", "OuterSwampHealthCellWarp", 41), 
        ("Outer Swamp AC", 505, -108, "Swamp", "OuterSwampMortarAbilityCellLedge", 41),
        #("Spike loop HC", 546, -190, "Grotto"), # FIXME Just do the logic for this.
        ("Triforce AC", 646, -127, "Swamp", "SwampDrainlessArea", 41),
    ],
    [
        # lower valley / below valley
        ("Valley entry (upper)", -224, -85, "Valley", "ValleyEntryTree", 53),
        ("Forlorn entrance", -605, -255, "Valley" ,"OutsideForlorn", 53),
        ("Three Bird AC", -354, -98, "Valley", "VallleyThreeBirdACWarp", 53)
    ],
    [
        # upper valley
        ("Wilhelm EX", -570, 156, "Valley", "WilhelmExpWarp", 53),
        ("Stompless AC", -358, 65, "Valley", "ValleyRightFastStomplessCellWarp", 53),
        # misty ? // Combined because how many misty ones will we get anyway?
        #("Misty First Keystone", -1050, 32),
        ("Misty Entrance", -578, -25, "Misty", "MistyEntrance", 53)
    ],
    [
        # sorrow
        ("Sunstone Plant", -500, 587, "Sorrow", "SunstoneArea", 59),
        ("Sorrow Mapstone", -432, 322, "Sorrow", "SorrowMapstoneWarp", 59),
        ("Tumbleweed Keystone Door", -595, 385, "Sorrow", "LeftSorrowTumbleweedDoorWarp", 59),
    ],
    [
        # ginso - consider keystone door softlocks.
        ("Ginso Escape", 510, 910, "Ginso", "GinsoEscape", 61),
        ("Upper Ginso EC", 539, 434, "Ginso", "UpperGinsoEnergyCellWarp", 61),
        ("Lower Ginso Keystones", 520, 274, "Ginso", "GinsoMiniBossDoor", 61),
    ],
    [
        # horu
        ("Horu Escape Access", 69, 96, "Horu", "HoruBasement", 71),
        ("Horu R1 Mapstone", 155, 362, "Horu", "HoruR1MapstoneSecret", 71),
        ("Horu R4 Cutscene Rock", 254, 188, "Horu", "HoruR4CutsceneTrigger", 71),
    ],
    [
        # forlorn - consider keystone door softlocks.
        ("Forlorn HC", -610, -312, "Forlorn", "RightForlorn", 67),
        ("Forlorn Orb", -747, -407, "Forlorn", "ForlornOrbPossession", 67),
        ("Forlorn Plant", -820, -265, "Forlorn", "ForlornOrbPossession", 67),
    ],
    [
        # glades
        ("Spirit Cavern AC", -219, -176, "Glades", "SpiritCavernsACWarp", 41),
        ("Above Gladeser", -162, -175, "Glades", "GladesLaserArea", 41),
        ("Glades Loop Keystone", -241, -211, "Glades", "UpperLeftGlades", 41),
    ]
]

doors_inner = DOORS[:11]
doors_outer = DOORS[11:22]


class MultiworldSlotOverflow(Exception):
    """A player needed more than MAX_SLOTS cross-world item slots."""

# One placement pass covers every world: areas, locations, items and requirements
# are tagged with their world ("Bash|2"); a solo seed is everything tagged "|1".

def tag(name, p):
    return "%s|%s" % (name, p)

def untag(name):
    """-> (base, player). Only ever called on tagged strings."""
    base, _, p = name.rpartition("|")
    return base, int(p)

def base_of(name):
    return name.rpartition("|")[0]

def strip_local(item):
    """(item without its LC "stays local" member, whether it had one). A line left with
    nothing to place, or a bare MU/RP/RG, comes back as ""."""
    if item in ("LC*", "RP", "RG", "MU"):
        return "", item == "LC*"
    if item[0:2] not in ("MU", "RP", "RG"):
        return item, False
    members = decompose_multi_value(item[2:])
    kept = [pair for pair in members if pair[0] != "LC"]
    if len(kept) == len(members):
        return item, False
    if not kept:
        return "", True
    # a multipickup of one collapses to that item
    if len(kept) == 1 and item[0:2] == "MU":
        return kept[0][0] + kept[0][1], True
    return item[0:2] + compose_multi_value(kept), True

def display_name(name, solo):
    """Human form of a maybe-tagged name: base when solo, "P2's base" when
    multi. Names without a player tag (e.g. "Spawn") pass through."""
    base, _, p = name.rpartition("|")
    if not base or not p.isdigit():
        return name
    return base if solo else "P%s's %s" % (p, base)


class Area:
    def __init__(self, name, p):
        self.name = tag(name, p)
        self.player = p
        self.connections = []
        self.locations = []
        self.difficulty = 1
        self.has_location = False

    def add_connection(self, connection):
        self.connections.append(connection)

    def get_connections(self):
        return self.connections

    def remove_connection(self, connection):
        self.connections.remove(connection)

    def add_location(self, location):
        self.locations.append(location)
        self.has_location = True

    def get_locations(self):
        return self.locations

    def clear_locations(self):
        self.locations = []

    def remove_location(self, location):
        self.locations.remove(location)


class Connection:

    def __init__(self, home, target, sg, p):
        self.home = tag(home, p)
        self.target = tag(target, p)
        self.player = p
        self.keys = 0
        self.mapstone = False
        self.requirements = []
        self.difficulties = []
        self.sg = sg

    def add_requirements(self, req, difficulty):
        def translate(req_part):
            """An areas.ori requirement as the list of items it stands for."""
            if req_part in longform_to_code:
                return longform_to_code[req_part]
            if self.sg.params_for(self.player).key_mode == KeyMode.SHARDS and req_part in key_to_shards:
                return key_to_shards[req_part]
            if req_part in keysanity_map:
                return keysanity_map[req_part]
            if '=' not in req_part:
                return [req_part]
            item, _, count = req_part.partition("=")
            count = int(count)
            if item in longform_to_code:
                return count * longform_to_code[item]
            return count * [item]
        translated_req = []
        for part in req:
            translated_req += [tag(tp, self.player) for tp in translate(part)]

        self.requirements.append(translated_req)
        self.difficulties.append(difficulty)
        if not self.keys:
            self.keys = translated_req.count(tag("KS", self.player))
        self.mapstone = tag("MS", self.player) in translated_req

    def get_requirements(self):
        return self.requirements

    def cost(self):
        minReqScore = 7777
        minDiff = 7777
        minReq = []
        for i in range(0, len(self.requirements)):
            score = 0
            items = {"EC": 0, "HC": 0, "AC": 0, "SunstoneShard": 0, "WaterVeinShard": 0, "GumonSealShard": 0}
            for req_part in self.requirements[i]:
                base = base_of(req_part)
                if base in items:
                    items[base] += 1
                    if self.sg.inventory[req_part] < items[base]:
                        score += self.sg.costs[req_part]
                elif base == "MS":
                    if self.sg.inventory[req_part] < self.sg.mapstonesSeen[self.player]:
                        score += self.sg.costs[req_part]
                else:
                    score += self.sg.costs.get(req_part, 0)
            if score < minReqScore:
                minReqScore = score
                minReq = self.requirements[i]
                minDiff = self.difficulties[i]
        return (minReqScore, minReq, minDiff)


all_locations = {}
repeatable_locs = set()
forbidden_repeatable_locs = set([-7680144, -9120036, -10440008, -10759968, -1560272])

# A fass at BURIED_LOC_BASE + N keeps its items out of the pool until N locations are reachable.
# Real keys are x*10000+y with |x| < 2000, so 20M+ is free.
BURIED_LOC_BASE = 20000000
# A fass at EARLY_LOC_BASE + N places its items in a round that opens before N locations are filled.
EARLY_LOC_BASE = 30000000
# FinalEscape (-240, 512): filled after the main loop, never reachable in logic
FINALE_LOC = -2399488

# spawn-warp target per zone; archipelago.convert inverts it to recover a Random spawn's zone
SPAWN_SPOTS = {
    "Grove": (-159, -114),
    "Swamp": (491, -73),
    "Grotto": (519, -174),
    "Forlorn": (-914, -298),
    "Valley": (-430, 0),
    "Horu": (88, 142),
    "Ginso": (570, 539),
    "Sorrow": (-594, 496),
    "Blackroot": (381, -297),
}

class Location:
    factor = 4.0

    def __init__(self, x, y, area, orig, difficulty, zone, p):
        self.x = int(math.floor((x) / self.factor) * self.factor)
        self.y = int(math.floor((y) / self.factor) * self.factor)
        self.orig = orig
        self.area = area  # tagged area name (callers pass Area.name or tag explicitly)
        self.player = p
        self.difficulty = difficulty
        self.zone = zone
        key = self.get_key()
        if key not in all_locations:
            all_locations[key] = self
            if orig[0:2] in ["EX", "EC", "HC", "AC", "MS", "KS"]:
                if key not in forbidden_repeatable_locs:
                    repeatable_locs.add(key)

    def get_key(self):
        return self.x * 10000 + self.y

    def __str__(self): return self.to_string()

    def to_string(self, solo=True):
        area = base_of(self.area) if "|" in self.area else self.area
        prefix = "" if solo else "Player %s's " % self.player
        return prefix + area + " " + self.orig + " (" + str(self.x) + " " + str(self.y) + ")"


class Door:
    factor = 4.0

    def __init__(self, name, x, y):
        self.x = x
        self.y = y
        self.name = name

    def get_key(self):
        return int(math.floor(self.x / self.factor) * self.factor) * 10000 + int(
            math.floor(self.y / self.factor) * self.factor)


class SeedGenerator:
    seedDifficultyMap = OrderedDict({"Dash": 2, "Bash": 2, "Glide": 3, "DoubleJump": 2, "ChargeJump": 1})

    difficultyMap = OrderedDict({
        "casual": 1, "standard": 2, "expert": 3, "master": 4, "glitched": 5, "timed-level": 5, "insane": 7
    })

    @staticmethod
    def get_difficulty(path_tags):
        for difficulty in ["insane", "glitched", "timed-level", "master", "expert", "standard"]:
            for path_tag in path_tags:
                if path_tag.startswith(difficulty):
                    return SeedGenerator.difficultyMap[difficulty]
        return SeedGenerator.difficultyMap["casual"]

    def choice(self, things, weights):
        return self.choices(things, weights, 1)[0]

    def choices(self, things, weights, N):
        return self.choices_rec(list(things), list(weights), N)

    def choices_rec(self, things, weights, N):
        if len(things) != len(weights):
            return []
        if N >= len(things):
            return things
        if N == 0:
            return [] 
        stop = self.random.random() * sum(weights)
        curr = 0
        i = -1
        while curr < stop:
            i += 1
            curr += weights[i]
        weights.pop(i)
        choice = things.pop(i)
        return [choice] + self.choices_rec(things, weights, N-1)

    # in order: 10 skills, then WV, Water, GS, Wind, Sunstone    
    skillsOutput = OrderedDict({
        "WallJump": "SK3", "ChargeFlame": "SK2", "Dash": "SK50", "Stomp": "SK4", "DoubleJump": "SK5",
        "Glide": "SK14", "Bash": "SK0", "Climb": "SK12", "Grenade": "SK51", "ChargeJump": "SK8", "SpiritFlame": "SK15"
    })
    eventsOutput = OrderedDict({
        "GinsoKey": "EV0", "Water": "EV1", "ForlornKey": "EV2", "Wind": "EV3", "HoruKey": "EV4", "Warmth": "EV5",
        "WaterVeinShard": "RB17", "GumonSealShard": "RB19", "SunstoneShard": "RB21"
    })
    keysanityOutput = OrderedDict({
        "Glades Pool Keystone": "RB300",
        "Lower Spirit Caverns Keystone": "RB301",
        "Grotto Keystone": "RB302",
        "Swamp Keystone": "RB303",
        "Upper Spirit Caverns Keystone": "RB304",
        "Lower Ginso Keystone": "RB305",
        "Upper Ginso Keystone": "RB306",
        "Misty Keystone": "RB307",
        "Forlorn Keystone": "RB308",
        "Lower Sorrow Keystone": "RB309",
        "Mid Sorrow Keystone": "RB310",
        "Upper Sorrow Keystone": "RB311",
    })

    # Enhanced skill pickup per base skill (ES|* / ES|** rolls)
    enhancedOutput = OrderedDict([
        ("SpiritFlame", "RB410"), ("WallJump", "RB411"), ("ChargeFlame", "RB412"),
        ("DoubleJump", "RB413"), ("Bash", "RB414"), ("Stomp", "RB415"),
        ("Glide", "RB416"), ("Climb", "RB417"), ("ChargeJump", "RB418"),
        ("Dash", "RB419"), ("Grenade", "RB420"), ("Water", "RB422"),
    ])

    # ES|* weights; FLIGHT is one share split over enhancedFlight. Spirit Flame has its own roll.
    enhancedFlight = ["Stomp", "Glide", "DoubleJump", "Bash"]
    enhancedWeighted = [("ChargeJump", 1.0), ("Water", 1.0), ("Climb", 1.0), ("ChargeFlame", 1.0),
                        ("Grenade", 1.0), ("Dash", 0.4), ("FLIGHT", 0.5)]

    def toOutput(self, item, asMultiPart=False):
        item = base_of(item) if "|" in item else item
        if asMultiPart:
            raw = self.toOutput(item)
            return compose_multi_value([(raw[0:2], raw[2:])])
        if item in self.skillsOutput:
            return self.skillsOutput[item]
        if item in self.eventsOutput:
            return self.eventsOutput[item]
        if item in self.keysanityOutput:
            return self.keysanityOutput[item]
        return item

    # per-world views; a world without overrides falls back to self.params
    world_params = {}

    def params_for(self, p):
        return self.world_params.get(p) or self.params

    def var(self, v, p):
        return v in self.params_for(p).variations

    def key_mode(self, p):
        """World p's key mode; one Free world frees shared dungeon keys for every world."""
        if self.is_shared_base("GinsoKey") and any(self.params_for(q).key_mode == KeyMode.FREE for q in self.multi_ps()):
            return KeyMode.FREE
        return self.params_for(p).key_mode

    # --- multiworld helpers ---
    def multi_ps(self):
        return range(1, self.seed_count + 1)

    def logic_path_tags(self, p):
        return get_path_tags_from_pathsets([lp.value for lp in self.params_for(p).logic_paths])

    def random_player(self):
        if self.seed_count == 1:
            return 1  # don't burn pRNG state in single-world games
        return self.random.choice(list(self.multi_ps()))

    def solo(self):
        return self.seed_count == 1

    def total_locs(self):
        """areas.ori's pickup count, per world; set by form_areas."""
        return self.world_locs * self.seed_count

    MAX_SLOTS = 256  # 8x32-bit slot bitfields on the Player entity: wire format

    def place_in_slot(self, owner, pickup, finder, zone):
        """Slot number on owner for an item found in finder's world; reuses freed slots."""
        if self.mw_free_slots[owner]:
            slot = self.mw_free_slots[owner].pop()
            self.mw_slots[owner][slot] = (pickup, finder, zone)
            return slot
        self.mw_slots[owner].append((pickup, finder, zone))
        slot = len(self.mw_slots[owner]) - 1
        if slot >= self.MAX_SLOTS:
            raise MultiworldSlotOverflow("player %s needs > %s multiworld slots" % (owner, self.MAX_SLOTS))
        return slot

    def free_slot(self, owner, slot):
        self.mw_slots[owner][slot] = None
        self.mw_free_slots[owner].append(slot)

    def next_ms_loc(self, p):
        return 20 + 4 * (1 + self.mapstonesAssigned[p])

    def init_fields(self):
        """The params-independent half of reset()."""
        # seed_count is set in setSeedAndPlaceItems; __init__ runs before it
        self.seed_count = getattr(self, "seed_count", 1)
        self.localPool = OrderedDict()
        # {text: level} for the page to toast; reset per attempt, so only the kept roll speaks
        self.gen_warnings = OrderedDict()
        self.limitKeysPool = [-3160308, -560160, 2919744, 719620, 7839588, 5320328, 8599904, -4600020, -6959592, -11880100, 5480952, 4999752, -7320236, -7200024, -5599400]

        self.costs = OrderedDict([(tag(k, p), v) for p in self.multi_ps() for k, v in [
            ("Free",  0), ("MS",  0), ("KS",  2), ("AC",  12), ("EC",  6), ("HC",  12), ("WallJump",  13),
            ("ChargeFlame",  13), ("DoubleJump",  13), ("Bash",  28), ("Stomp",  13),
            ("Glide",  13), ("Climb",  13), ("ChargeJump",  28), ("Dash",  13),
            ("Grenade",  13), ("GinsoKey",  12), ("ForlornKey",  12), ("HoruKey",  12),
            ("Water",  31), ("Wind",  31), ("WaterVeinShard",  5), ("GumonSealShard",  5),
            ("SunstoneShard",  5), ("TPForlorn",  67), ("TPGrotto",  41),
            ("TPSorrow",  59), ("TPGrove",  41), ("TPSwamp",  41), ("TPValley",  53),
            ("TPGinso",  61), ("TPHoru",  71), ("Open",  0), ("OpenWorld",  1), ("Relic",  1),
            ("TPGlades",  90), ("TPBlackroot",  53), ("Keysanity", 1), ("RB28", 0)] +
            [(keysanity_key, 0) for keysanity_key in self.keysanityOutput]])

        self.inventory = OrderedDict([(tag(k, p), v) for p in self.multi_ps() for k, v in [
            ("EX1", 0), ("EX*", 0), ("KS", 0), ("MS", 0), ("AC", 0), ("EC", 0),
            ("HC", 3), ("WallJump", 0), ("ChargeFlame", 0), ("Dash", 0),
            ("Stomp", 0), ("DoubleJump", 0), ("Glide", 0), ("Bash", 0),
            ("Climb", 0), ("Grenade", 0), ("ChargeJump", 0), ("GinsoKey", 0),
            ("ForlornKey", 0), ("HoruKey", 0), ("Water", 0), ("Wind", 0),
            ("Warmth", 0), ("RB0", 0), ("RB1", 0), ("RB6", 0), ("RB8", 0),
            ("RB9", 0), ("RB10", 0), ("RB11", 0), ("RB12", 0), ("RB13", 0),
            ("RB15", 0), ("WaterVeinShard", 0), ("GumonSealShard", 0),
            ("SunstoneShard", 0), ("TPForlorn", 0), ("TPGrotto", 0),
            ("TPSorrow", 0), ("TPGrove", 0), ("TPSwamp", 0), ("TPValley", 0),
            ("TPGinso", 0), ("TPHoru", 0), ("Open", 0), ("OpenWorld", 0), ("Relic", 0),
            ("TPGlades", 0), ("Keysanity", 0)
        ]])

        self.ap_ks_pin = False
        self.ap_doors_counted = set()
        self.enemy_rolls = {}      # world -> a variant per placement, EnemyRando worlds only
        self.enemy_logic = {}      # world -> its roll read against the enemy tags and arena kills
        # per-world first-sighting order of keystone doors; exported keystones tier doors by it
        self.ks_door_order = defaultdict(list)
        self.mapstonesSeen = {p: 1 for p in self.multi_ps()}
        self.mapstonesAssigned = defaultdict(lambda: 0)
        self.locs_by_player = defaultdict(lambda: 0)
        self.shared_pool_bases = set()
        self.balanceLevel = 0
        self.balanceList = []
        self.balanceListLeftovers = []
        self.buried = []           # (depth, tagged item) not yet in the pool
        self.early = []            # (depth, target, tagged item) held until a round reaches the target
        self.early_pins = []       # Early items placed this round; they stay off the balance list
        self.enhancedSpawn = defaultdict(list)  # rolled ES|* Enhanced skills, per world
        self.relicAreas = set()    # where World Tour put its relics
        self.seedDifficulty = 0
        self.seeds_text = defaultdict(str)
        self.event_lists = defaultdict(list)
        self.mw_slots = {p: [] for p in self.multi_ps()}
        self.mw_free_slots = {p: [] for p in self.multi_ps()}

        self.areas = OrderedDict()

        self.areasReached = OrderedDict([])
        self.currentAreas = []
        self.areasRemaining = []
        self.connectionQueue = []
        self.assignQueue = []
        self.spoiler = []
        self.entrance_spoiler = ""
        self.escape_keys = {}      # world -> pool entry of the key to the dungeon door its escape is behind, if any
        self.warps = {}            # warp_id -> warp tuple (ids globally unique)
        self.warp_owner = {}       # warp_id -> player whose world it belongs to
        self.warps_per_world = Counter()
        self.padding = 0
        self.starting_health = 3
        self.starting_energy = 1

    def reset(self, worried=False):
        """Full reset of generation state (the pRNG keeps its position), then params setup."""
        self.init_fields()
        # exp_pool is a per-world budget
        self.expRemaining = {p: self.params_for(p).exp_pool for p in self.multi_ps()}
        # keyed (world, loc); an untagged value belongs to that world, "GinsoKey|3" to world 3
        self.forcedAssignments = dict(self.preplaced)
        self.forceAssignedLocs = set()
        self.itemPool = OrderedDict([(tag(k, p), v) for p in self.multi_ps() for k, v in [
            ("EX1", 1), ("KS", 40), ("MS", 11), ("WallJump", 1), ("ChargeFlame", 1),
            ("Dash", 1), ("Stomp", 1), ("DoubleJump", 1), ("Glide", 1),
            ("Bash", 1), ("Climb", 1), ("Grenade", 1), ("ChargeJump", 1),
            ("GinsoKey", 1), ("ForlornKey", 1), ("HoruKey", 1), ("Water", 1),
            ("Wind", 1), ("Warmth", 1), ("WaterVeinShard", 0), ("EC", 0), ("HC", 0), ("AC", 0),
            ("GumonSealShard", 0), ("SunstoneShard", 0), ("Open", 0), ("OpenWorld", 0), ("Relic", 0)
        ]])

        # item-major keys keep pool order independent of player count; ranges roll per world
        pools = {p: self.params_for(p).item_pool for p in self.multi_ps()}
        # custom rows in page order, and what each put in the pool, for drop_overflow
        self.poolRows = {p: list(pools[p] or {}) for p in self.multi_ps()}
        self.poolContrib = {}
        plain = [p for p in self.multi_ps() if not pools[p]]
        if plain:
            self.itemPool.update(OrderedDict([(tag(k, p), v) for p in plain for k, v in [
                ("RB0", 3), ("RB1", 3), ("RB6", 3), ("RB8", 0), ("RB9", 1), ("RB10", 1),
                ("RB11", 1), ("RB12", 1), ("RB13", 3), ("RB15", 3), ("TPForlorn", 1),
                ("TPGrotto", 1), ("TPSorrow", 1), ("TPGrove", 1), ("TPSwamp", 1),
                ("TPValley", 1), ("TPGinso", 1), ("TPHoru", 1),
            ]]))
        is_mw = self.params.sync.enabled and self.params.sync.mode == MultiplayerGameType.MULTIWORLD
        for raw in sorted({k for pool in pools.values() if pool for k in pool}):
            item = raw.replace("|", "")
            item, local = strip_local(item)
            if not item:
                continue
            if item in ["HC1", "AC1", "EC1", "KS1", "MS1"]:
                item = item[0:2]
            fixed_item = self.codeToName.get(item, item)
            for p in self.multi_ps():
                counts = (pools[p] or {}).get(raw)
                if counts is None:
                    continue
                count = self.random.randint(*counts) if len(counts) == 2 else counts[0]
                # every copy of an RG group draws its own member, per world
                if item[0:2] == "RG":
                    for member in self.pick_group_members(item, count):
                        m = tag(member, p)
                        self.itemPool[m] = self.itemPool.get(m, 0) + 1
                        if local and is_mw:
                            self.localPool[m] = self.localPool.get(m, 0) + 1
                    continue
                i = tag(fixed_item, p)
                self.itemPool[i] = self.itemPool.get(i, 0) + count
                self.poolContrib[(p, raw)] = [i, count]
                # locality belongs to this line's copies, not to every copy of the item
                if local and is_mw:
                    self.localPool[i] = self.localPool.get(i, 0) + count

        for p in self.multi_ps():
            if self.var(Variation.DOUBLE_SKILL, p):
                for doubled in ["DoubleJump", "Bash", "Stomp", "Glide", "ChargeJump", "Dash", "Grenade", "Water", "Wind"]:
                    self.itemPool[tag(doubled, p)] += 1
            if tag("BS*", p) in self.itemPool:
                drain_skills = ["RB102", "RB103", "RB109", "RB110"]
                for bonus_skill in self.random.sample(["RB101", "DrainSkill", "DrainSkill", "DrainSkill", "WarpSkill", "RB106", "RB107"], min(self.itemPool[tag("BS*", p)], 7)):
                    if bonus_skill == "DrainSkill":
                        if len(drain_skills) == 2 and self.random.random() < .5:  # third drain skill, if chosen, has a 50/50 chance to be wither or bash/stomp damage
                            bonus_skill = self.random.choice(["RB111", "RB113"])
                        else:
                            bonus_skill = self.random.choice(drain_skills)
                            if bonus_skill in ["RB110", "RB109"] and self.random.random() < .25:  # reroll timewarp and invincibility once 1/4 times
                                bonus_skill = self.random.choice(drain_skills)
                            drain_skills.remove(bonus_skill)
                    if bonus_skill == "WarpSkill":
                        bonus_skill = self.random.choice(["RB104", "RB105"])
                    self.itemPool[tag(bonus_skill, p)] = 1
                del self.itemPool[tag("BS*", p)]

            self.roll_enhanced(p)

            if not self.var(Variation.STRICT_MAPSTONES, p):
                self.costs[tag("MS", p)] = 11

            if self.var(Variation.OPEN_WORLD, p):
                self.inventory[tag("OpenWorld", p)] = 1
                self.costs[tag("OpenWorld", p)] = 0
                self.itemPool[tag("KS", p)] -= 2

            if self.var(Variation.CLOSED_DUNGEONS, p):
                self.inventory[tag("Open", p)] = 0
                self.costs[tag("Open", p)] = 1
                self.itemPool[tag("TPGinso", p)] = 0
                self.itemPool[tag("TPHoru", p)] = 0

            if self.var(Variation.KEYSANITY, p):
                # :3
                keysanity_counts = Counter(keysanity_keystone for keysanity_keystones in keysanity_map.values() for keysanity_keystone in keysanity_keystones)
                self.itemPool.update(OrderedDict((tag(k, p), v) for k, v in keysanity_counts.items()))
                self.costs.update(OrderedDict((tag(k, p), v) for k, v in keysanity_counts.items()))
                self.itemPool[tag("KS", p)] = 0
                self.costs[tag("Keysanity", p)] = 0
                if self.var(Variation.OPEN_WORLD, p):
                    self.itemPool[tag("Glades Pool Keystone", p)] = 0
                    self.costs[tag("Glades Pool Keystone", p)] = 0

                self.inventory.update(OrderedDict((tag(keysanity_ks_name, p), 0) for keysanity_ks_name in self.keysanityOutput))
                self.inventory[tag("Keysanity", p)] = 1


        self.collapse_shared()

        # FIXME When we don't start in glades, add glades tp and remove other tp if applicable, before we process warps.
        # FIXME If Variation is closed dungeons, umm, check that we don't start in them, maybe? Can't start at the tp anyway.

        # a random spawn's starting kit is sized by that world's logic difficulty
        difficulty_for = {p: self.get_difficulty(get_path_tags_from_pathsets(
                              [lp.value for lp in self.params_for(p).logic_paths]))
                          for p in self.multi_ps()}

        # FIXME On repeats after failed generation this will tend bias towards places that generate easier.
        start_weights = OrderedDict([
            ("Random", 0),
            ("Glades", 1.0),
            ("Grove", 2.0),
            ("Swamp", 2.0),
            ("Grotto", 2.0),
            ("Forlorn", 1.5),
            ("Valley", 2),
            ("Horu", 0.1),
            ("Ginso", 0.1),
            ("Sorrow", 0.25),
            ("Blackroot", 0.5)
        ])
        def weights_for(p):
            # a fresh copy per world: the adjustments below mutate it
            weights = OrderedDict(start_weights)
            wp = self.params_for(p)
            if len(wp.spawn_weights) > 9:
                for i, k in enumerate(list(weights.keys())[1:]):
                    weights[k] = wp.spawn_weights[i]
            if wp.start == "Random":
                if not self.var(Variation.OPEN_WORLD, p):
                    weights["Valley"] /= 10.0
                if self.var(Variation.CLOSED_DUNGEONS, p):
                    weights["Horu"] = 0
                    weights["Ginso"] = 0
            return weights

        spawn_spots = SPAWN_SPOTS
        self.spawn_logic_areas = {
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

        # "Random" rolls per world; self.starts is authoritative, self.start is the solo summary.
        # Rejections must precede the first draw.
        for p in self.multi_ps():
            if self.params_for(p).start in ["Horu", "Ginso"] and self.var(Variation.CLOSED_DUNGEONS, p):
                raise ValueError("can't start in dungeons with closed dungeons")
        self.starts = {}
        for p in self.multi_ps():
            weights = weights_for(p)
            if not self.params_for(p).start or self.params_for(p).start not in weights:
                if p == 1:
                    log.warning("Unknown start location. Switching to Glades")
                self.starts[p] = "Glades"
            elif self.params_for(p).start == "Random":
                self.starts[p] = self.choice(weights.keys(), weights.values())
            else:
                self.starts[p] = self.params_for(p).start
        self.start = self.starts[1] if (self.solo() or self.params_for(1).start != "Random") else "Random"

        possible_skills_base = ["WallJump", "ChargeFlame", "Dash", "Stomp", "DoubleJump", "Glide", "Bash", "Climb", "Grenade", "ChargeJump", "Water"]#, "Wind", "Warmth"]
        try_force = {
            "Glades": ["WallJump", "Bash", "Climb", "ChargeJump", "Water"],
            "Grove": ["ChargeFlame", "Stomp", "Grenade", "ChargeJump"],
            "Swamp": ["WallJump", "ChargeFlame", "Dash", "Bash", "Climb", "Grenade", "ChargeJump", "Water"],
            "Grotto": ["WallJump", "ChargeFlame", "Dash", "DoubleJump", "Glide", "Climb", "Grenade", "ChargeJump", "Water"],
            "Forlorn": ["ChargeFlame", "Bash", "Grenade", "ChargeJump"],
            "Valley": ["WallJump", "ChargeFlame", "DoubleJump", "Glide", "Bash", "Climb", "Grenade", "ChargeJump"],
            "Horu": ["WallJump", "Climb", "Bash"],
            "Ginso": ["Stomp", "DoubleJump", "Bash", "ChargeJump"],
            "Sorrow": ["ChargeJump", "Bash", "Glide", "Climb", "Stomp"],
            "Blackroot": ["WallJump", "ChargeFlame", "Dash", "Stomp", "DoubleJump", "Glide", "Bash", "Climb", "Grenade", "ChargeJump", "Water"],
        }

        self.spawn_things = {}
        self.spawn_shared_things = {}
        self.spawn_keys = defaultdict(set)
        for p in self.multi_ps():
            start = self.starts[p]
            starting_health, starting_energy = self.starting_health, self.starting_energy
            starting_skills = []
            start_skills = 0
            # FIXME Check if starved exists, then just set the defaults to 3/1?
            if self.params_for(p).start == "Random":
                starting_health, starting_energy, start_skills = spawn_defaults[start][difficulty_for[p]]
            elif start != "Glades":
                starting_health = max(self.params_for(p).starting_health, starting_health)
                starting_energy = max(self.params_for(p).starting_energy, starting_energy)
                start_skills = int(self.params_for(p).starting_skills)
            if start_skills > 0:
                possible_skills = list(possible_skills_base)
                if start_skills > 1:
                    possible_skills.append("Wind")
                    possible_skills.append("Warmth")
                # buried skills (depth > 0) stay off the spawn unless too few would remain
                buried = self.buried_skill_names(p)
                if buried:
                    kept = [s for s in possible_skills if s not in buried]
                    if len(kept) >= start_skills:
                        possible_skills = kept
                # Weigh skills. FIXME: it would be good to have weights
                weights = []
                for skill in possible_skills:
                    if skill == "Warmth":
                        cost = 75
                    else:
                        cost = self.costs[tag(skill, 1)]  # same for every player
                    if skill in ["Wind", "Water"]:
                        cost *= 1.5
                    if skill in ["WallJump", "Climb"] and self.var(Variation.FUCK_WALLS, p):
                        cost *= 5
                    if skill == "Grenade" and self.var(Variation.FUCK_GRENADE, p):
                        cost *= 5
                    if worried and start in try_force and skill in try_force[start]:
                        # if we're worried, overweight useful skills
                        cost = 1
                    weight = 1.0 / cost
                    weights.append(weight)

                starting_skills = self.choices(possible_skills, weights, start_skills)

            things = []
            # spawn grants never reach the netcode, so shared singletons go on every world's spawn
            shared_things = []

            def spawn_add(name, out):
                if name in ("GinsoKey", "ForlornKey", "HoruKey"):
                    self.spawn_keys[p].add(name)
                (shared_things if name in self.shared_pool_bases else things).append(out)

            base_hc = self.inventory[tag("HC", p)]
            if starting_health > base_hc:
                for _ in range(starting_health - base_hc):
                    spawn_add("HC", "HC/1")
            for _ in range(starting_energy):
                spawn_add("EC", "EC/1")
            if (start == "Ginso"):
                for _ in range(4):
                    if self.var(Variation.KEYSANITY, p):
                        spawn_add("Upper Ginso Keystone", "RB/306")
                    else:
                        spawn_add("KS", "KS/1")
                if (not self.var(Variation.ENTRANCE_SHUFFLE, p)) and (self.key_mode(p) != KeyMode.FREE):
                    if self.params_for(p).key_mode == KeyMode.SHARDS:
                        for _ in range(5):
                            spawn_add("WaterVeinShard", "RB/17")
                    else:
                        spawn_add("GinsoKey", "EV/0")
            if (start == "Forlorn"):
                if (not self.var(Variation.ENTRANCE_SHUFFLE, p)) and (self.key_mode(p) != KeyMode.FREE):
                    if self.params_for(p).key_mode == KeyMode.SHARDS:
                        for _ in range(5):
                            spawn_add("GumonSealShard", "RB/19")
                    else:
                        spawn_add("ForlornKey", "EV/2")
                things.append("NB/-914,-298")
            if (start == "Horu"):
                if (not self.var(Variation.ENTRANCE_SHUFFLE, p)) and (self.key_mode(p) != KeyMode.FREE):
                    if self.params_for(p).key_mode == KeyMode.SHARDS:
                        for _ in range(5):
                            spawn_add("SunstoneShard", "RB/21")
                    else:
                        spawn_add("HoruKey", "EV/4")
            if (start != "Glades"):
                things.append(self.toOutput("SpiritFlame", True))
            for skill in starting_skills:
                spawn_add(skill, self.toOutput(skill, True))
            if self.key_mode(p) == KeyMode.FREE:
                things.append("EV/0/EV/2/EV/4")

            if start != "Glades":
                self.itemPool[tag("TPGlades", p)] = 1
                spawn_add("TP" + start, "TP/" + start)
                # the warp-save must stay last on the spawn line
                things.append("WS/" + str(spawn_spots[start][0]) + "," + str(spawn_spots[start][1]) + ",force")
            self.spawn_things[p] = things
            self.spawn_shared_things[p] = shared_things

        # a lone shared singleton fass'd onto spawn is shared the same way (multipickups are not)
        for p in self.multi_ps():
            cur = self.forcedAssignments.get((p, 2))
            if cur and cur[0:2] not in ["MU", "RP"] and "|" not in cur and cur in self.shared_pool_bases:
                self.spawn_shared_things[p].append(self.toOutput(cur, True))
                del self.forcedAssignments[(p, 2)]

        # every spawn carries every world's shared draws; spawn_book books each once, on its drawer
        shared_spawn = [t for q in self.multi_ps() for t in self.spawn_shared_things[q]]
        self.spawn_book = {}
        for p in self.multi_ps():
            things = self.spawn_things[p]
            seed_things, book_things = things[:], things[:]
            cut = len(things) - 1 if things and things[-1].startswith("WS/") else len(things)
            seed_things[cut:cut] = shared_spawn + self.enhancedSpawn[p]
            book_things[cut:cut] = self.spawn_shared_things[p] + self.enhancedSpawn[p]
            if len(seed_things) > 0:
                if (p, 2) in self.forcedAssignments:
                    current_assignment = self.forcedAssignments[(p, 2)]
                    if current_assignment[0:2] not in ["MU", "RP"]:
                        current_assignment = "MU" + self.toOutput(current_assignment, True)
                    self.forcedAssignments[(p, 2)] = current_assignment + "/" + "/".join(seed_things)
                    self.spawn_book[p] = current_assignment + (("/" + "/".join(book_things)) if book_things else "")
                else:
                    self.forcedAssignments[(p, 2)] = "MU" + "/".join(seed_things)
                    self.spawn_book[p] = "MU" + "/".join(book_things)


        # FIXME Are we giving the correct number of ECs for non-glades starts?
        # FIXME Test altering preplaced things at spawn, but can't add things at spawn currently anyway.

        # one warp candidate per subarea, drawn per world
        self.unused_warps = {p: [] for p in self.multi_ps()}
        for p in self.multi_ps():
            for warp_group in warp_targets2:
                self.unused_warps[p].append(self.random.choice(warp_group))

        # warp ids ("Warp0", ...) are unique across worlds; self.warp_owner maps them back
        for p in self.multi_ps():
            if self.var(Variation.WARPS_INSTEAD_OF_TPS, p):
                tps = []
                for item in self.itemPool:
                    if item.startswith("TP") and untag(item)[1] == p:
                        tps.append(item)
                possible_warps_to_add = self.params_for(p).warps_instead_of_tps
                if len(tps) < possible_warps_to_add:
                    possible_warps_to_add = len(tps)
                if self.var(Variation.WARP_COUNT, p):
                    if self.params_for(p).warp_count > possible_warps_to_add:
                        possible_warps_to_add = self.params_for(p).warp_count
                for tp in self.random.sample(tps, possible_warps_to_add):
                    #log.debug("Removing tp: " + tp)
                    tp_name = base_of(tp)[2:]
                    warps_in_area = []
                    for warp in self.unused_warps[p]:
                        if warp[3] == tp_name:
                            warps_in_area.append(warp)
                    if len(warps_in_area) > 0:
                        warp = self.random.choice(warps_in_area)
                        self.itemPool[tp] -= 1
                        self.add_warp(warp, p)

        for p in self.multi_ps():
            wp_star = tag("WP*", p)
            if self.var(Variation.WARP_COUNT, p):
                remaining_warps = self.params_for(p).warp_count - self.warps_per_world[p]
                if remaining_warps > 0:
                    self.itemPool[wp_star] = remaining_warps
                else:
                    if wp_star in self.itemPool:
                        del self.itemPool[wp_star]
            if self.itemPool.get(wp_star, 0) > 0:
                for warp in self.random.sample(self.unused_warps[p], min(len(self.unused_warps[p]), self.itemPool.get(wp_star, 0))):
                    #log.debug("Adding warp.")
                    self.add_warp(warp, p)
                self.itemPool.pop(wp_star)

        for item in self.itemPool:
            # shared TPs have collapsed onto world 1, so world 1's NoTPs decides for them
            if item.startswith("TP") and self.var(Variation.NO_TPS, untag(item)[1]):
                self.itemPool[item] = 0

        shard_count = 5
        for p in self.multi_ps():
            if self.params_for(p).key_mode == KeyMode.SHARDS:
                for shard in ["WaterVeinShard", "GumonSealShard", "SunstoneShard"]:
                    self.itemPool[tag(shard, p)] = shard_count
                    self.costs[tag(shard, p)] = shard_count
                for key in ["GinsoKey", "HoruKey", "ForlornKey"]:
                    self.itemPool[tag(key, p)] = 0

        for p in self.multi_ps():
            if self.var(Variation.WARMTH_FRAGMENTS, p):
                self.costs[tag("RB28", p)] = 3 * self.params_for(p).frag_count
                self.inventory[tag("RB28", p)] = 0
                self.itemPool[tag("RB28", p)] = self.params_for(p).frag_count
                self.itemPool[tag("Warmth", p)] = 0

        # shards and fragments are world events: their per-world entries collapse too
        self.collapse_shared()

        # LimitKeys picks whose keys are placed this way, not which worlds host them
        limitkey_ps = [w for w in self.multi_ps() if self.key_mode(w) == KeyMode.LIMITKEYS]
        if limitkey_ps:
            dungeonLocs = {"GinsoKey": {5480952, 5320328}, "ForlornKey": {-7320236}, "HoruKey": set()}
            key_order = self.random.sample(list(dungeonLocs.keys()), 3)
            if self.solo():
                for key in key_order:
                    if key in self.spawn_keys[1]:
                        continue  # a dungeon start already hands out its own key
                    loc = self.random.choice([l for l in self.limitKeysPool if l not in dungeonLocs[key]])
                    self.limitKeysPool.remove(loc)
                    for key_to_update in ["GinsoKey", "ForlornKey"]:
                        if loc in dungeonLocs[key_to_update]:
                            dungeonLocs[key_to_update] |= dungeonLocs[key]
                    self.forcedAssignments[(1, loc)] = key
            else:
                # owners are permuted per key; no dungeon key sits behind any dungeon,
                # so cross-world key finds can never deadlock
                all_dungeon_locked = set().union(*dungeonLocs.values())
                pools = {w: list(self.limitKeysPool) for w in self.multi_ps()}
                for key in key_order:
                    if self.is_shared_base(key):
                        # a shared key is one pool entry for every world: one copy, on any world
                        if any(key in self.spawn_keys[w] for w in self.multi_ps()):
                            continue
                        host = self.random.choice(list(self.multi_ps()))
                        loc = self.random.choice([l for l in pools[host] if l not in all_dungeon_locked])
                        pools[host].remove(loc)
                        self.forcedAssignments[(host, loc)] = key
                        continue
                    owners = [o for o in self.random.sample(limitkey_ps, len(limitkey_ps))
                              if key not in self.spawn_keys[o]]
                    # any world may host; if every world is eligible the shuffled owners already randomize pairing
                    hosts = (list(self.multi_ps()) if len(limitkey_ps) == self.seed_count
                             else self.random.sample(list(self.multi_ps()), len(limitkey_ps)))
                    for host, owner in zip(hosts, owners):
                        loc = self.random.choice([l for l in pools[host] if l not in all_dungeon_locked])
                        pools[host].remove(loc)
                        self.forcedAssignments[(host, loc)] = tag(key, owner)

    def __init__(self):
        self.init_fields()
        self.codeToName = OrderedDict([(v, k) for k, v in list(self.skillsOutput.items()) + list(self.eventsOutput.items()) +
            list(self.keysanityOutput.items()) + [("RB17", "WaterVeinShard"), ("RB19", "GumonSealShard"), ("RB21", "SunstoneShard")]])
        self.codeToName["WT*"] = "Relic"  # random relic preplacement (WT|*): resolved per-zone by adjust_item
        self.overflow = Counter()  # pool item -> how many the last attempt had to drop

    # resolve an RG ("one of these") group; no RG may survive into a seed
    def pick_group_members(self, group, count=1):
        choices = self.get_multi_items(group)
        return [self.random.choice(choices) for _ in range(count)] if choices else []

    # resolve a WP|* (random warp) preplacement into a concrete warp pickup
    def random_warp_id(self, p=1):
        if not getattr(self, "unused_warps", None):
            self.unused_warps = {pp: [self.random.choice(group) for group in warp_targets2] for pp in self.multi_ps()}
        warp = self.random.choice(self.unused_warps[p])
        self.unused_warps[p].remove(warp)
        warp_id = "Warp" + str(len(self.warps))
        self.warps[warp_id] = warp
        self.warp_owner[warp_id] = p
        self.warps_per_world[p] += 1
        return warp_id

    def add_warp(self, warp, p):
        name, x, y, area, logic_location, logic_cost = warp
        self.unused_warps[p].remove(warp)
        warp_id = "Warp" + str(len(self.warps))
        self.warps[warp_id] = warp
        self.warp_owner[warp_id] = p
        self.warps_per_world[p] += 1
        self.itemPool[tag(warp_id, p)] = 1
        self.costs[tag(warp_id, p)] = logic_cost
        self.inventory[tag(warp_id, p)] = 0

    def create_warp_paths(self):
        for warp_id in self.warps:
            # a warp is in logic when its own world says so, and never for a room, which can't see warps
            p = self.warp_owner[warp_id]
            if self.var(Variation.IN_LOGIC_WARPS, p) and not getattr(self.params, "ap_mode", False):
                name, x, y, area, logic_location, logic_cost = self.warps[warp_id]
                connection = Connection("TeleporterNetwork", logic_location, self, p)
                requirements = [warp_id]
                if not self.var(Variation.ENTRANCE_SHUFFLE, p):
                    # only Horu's warps need their dungeon key
                    if area == "Horu":
                        requirements.append("HoruKey")
                connection.add_requirements(requirements, 0)
                self.get_area("TeleporterNetwork", p).add_connection(connection)

    def get_area(self, area_name, p):
        """Fetch an area by base name + player (or by an already-tagged name)."""
        if "|" not in area_name:
            area_name = tag(area_name, p)
        return self.areas[area_name]

    def reach_area(self, target):
        if self.areas[target].has_location:
            self.currentAreas.append(target)
        self.areasReached[target] = True

    def open_free_connections(self):
        found = False
        keystoneCount = defaultdict(lambda: 0)
        mapstoneCount = defaultdict(lambda: 0)
        # a copy: reach_area grows areasReached during the loop
        for area in list(self.areasReached.keys()):
            for connection in self.areas[area].get_connections():
                cost = connection.cost()
                reached = connection.target in self.areasReached
                p = connection.player
                if cost[0] <= 0:
                    if not reached:
                        self.areas[connection.target].difficulty = cost[2]
                        if len(self.areas[connection.target].locations) > 0:
                            self.areas[connection.target].difficulty += self.areas[area].difficulty
                    if connection.keys > 0:
                        if area not in self.doorQueue[p].keys():
                            self.doorQueue[p][area] = connection
                            edge = (base_of(area), base_of(connection.target))
                            if edge not in self.ks_door_order[p]:
                                self.ks_door_order[p].append(edge)
                            if self.ap_ks_pin:
                                # doors can stay shut across rounds here; count each door once
                                door_id = (area, connection.target)
                                if door_id not in self.ap_doors_counted:
                                    self.ap_doors_counted.add(door_id)
                                    keystoneCount[p] += connection.keys
                            else:
                                keystoneCount[p] += connection.keys
                    elif connection.mapstone and self.var(Variation.STRICT_MAPSTONES, p):
                        if not reached:
                            visitMap = True
                            for mp in self.mapQueue[p].keys():
                                if mp == area or self.mapQueue[p][mp].target == connection.target:
                                    visitMap = False
                            if visitMap:
                                self.mapQueue[p][area] = connection
                                mapstoneCount[p] += 1
                    else:
                        if not reached:
                            self.seedDifficulty += cost[2] * cost[2]
                            self.reach_area(connection.target)
                            if connection.mapstone and not self.var(Variation.STRICT_MAPSTONES, p):
                                self.mapstonesSeen[p] += 1
                                if self.mapstonesSeen[p] >= 9:
                                    self.mapstonesSeen[p] = 11
                                if self.mapstonesSeen[p] == 8:
                                    self.mapstonesSeen[p] = 9
                        if connection.target in self.areasRemaining:
                            self.areasRemaining.remove(connection.target)
                        self.connectionQueue.append((area, connection))
                        found = True
        return (found, keystoneCount, mapstoneCount)

    def choose_relic_for_zone(self, zone):
        if zone not in relics:  # e.g. a WT|* preplaced on a mapstone; pick any zone's relic
            zone = self.random.choice(list(relics.keys()))
        # shuffle a copy: relics is shared module state
        zone_relics = list(relics[zone])
        self.random.shuffle(zone_relics)
        return zone_relics[0]

    def get_all_accessible_locations(self):
        locations = []
        forced_placement = False
        for area in self.areasReached.keys():
            currentLocations = self.areas[area].get_locations()
            for location in currentLocations:
                location.difficulty += self.areas[area].difficulty
            if self.forcedAssignments:
                reachable_forced_ass_locs = [l for l in currentLocations if (l.player, l.get_key()) in self.forcedAssignments]
                reachable_forced_ass_locs += [l for l in currentLocations if l.orig == "MapStone"
                                              and (l.player, self.next_ms_loc(l.player)) in self.forcedAssignments
                                              and l not in reachable_forced_ass_locs]
                for loc in reachable_forced_ass_locs:
                    currentLocations.remove(loc)
                    key = (loc.player, loc.get_key() if loc.orig != "MapStone" else self.next_ms_loc(loc.player))
                    if key in self.forceAssignedLocs:
                        continue
                    self.forceAssignedLocs.add(key)
                    self.force_assign(self.forcedAssignments[key], loc)
                    forced_placement = True
            self.locs_by_player[self.areas[area].player] += len(currentLocations)
            locations.extend(currentLocations)
            self.areas[area].clear_locations()
        if self.reservedLocations:
            locations.append(self.reservedLocations.pop(0))
            locations.append(self.reservedLocations.pop(0))
        if self.locations() > 2 and len(locations) >= 2:
            self.reservedLocations.append(locations.pop(self.random.randrange(len(locations))))
            self.reservedLocations.append(locations.pop(self.random.randrange(len(locations))))
        return locations, forced_placement
    
    countable_reqs = set(["HC", "EC", "AC", "WaterVeinShard", "GumonSealShard", "SunstoneShard"] + [keysanity_ks_name for keysanity_ks_name in keysanityOutput])

    def base_share_type(self, base):
        """ShareType of a pool item base; must match pickups.py, which the netcode fans out by.
        Warps and Warmth are never shared."""
        if base.startswith("Warp") or base == "Warmth":
            return None
        code_id = self.skillsOutput.get(base) or self.eventsOutput.get(base)
        if code_id is None:
            if base.startswith("TP"):
                return ShareType.TELEPORTER
            if base.startswith("RB") and base[2:].isdigit():
                code_id = base
            else:
                return None
        pickup = Pickup.n(code_id[:2], code_id[2:])
        return pickup.share_type if pickup else None

    def collapse_shared(self):
        """Shared categories keep one pool entry, tagged world 1, at the largest count any
        world asked for. Idempotent."""
        if not (getattr(self, "is_multi", False) and self.params.sync.shared):
            return
        shared_types = set(self.params.sync.shared)
        most = OrderedDict()
        for tagged in list(self.itemPool.keys()):
            base, p = untag(tagged)
            if base in self.shared_pool_bases or self.base_share_type(base) in shared_types:
                self.shared_pool_bases.add(base)
                most[base] = max(most.get(base, 0), self.itemPool[tagged])
                if p != 1:
                    del self.itemPool[tagged]
        for base, count in most.items():
            self.itemPool[tag(base, 1)] = count

    def pool_key(self, item):
        """Shared items keep one pool entry, tagged world 1."""
        base, _ = untag(item)
        return tag(base, 1) if base in self.shared_pool_bases else item

    def is_shared_base(self, base):
        """Accepts pool names ("WallJump") and output codes ("SK3")."""
        return base in self.shared_pool_bases or self.codeToName.get(base, base) in self.shared_pool_bases

    def anti_bk_val(self):
        """params.anti_bk_bias when it applies to this seed, else 0.0."""
        bias = getattr(self.params, "anti_bk_bias", 0.0) or 0.0
        return bias if bias and getattr(self, "is_multi", False) else 0.0

    def anti_bk_boost(self, p):
        """Weight (<= 1.0) for progression benefiting p: worlds ahead of the most
        check-starved one are downweighted, scaled by anti_bk_bias."""
        bias = self.anti_bk_val()
        if not bias:
            return 1.0
        lmin = min(self.locs_by_player[q] for q in self.multi_ps())
        # +8 softens the early game; at bias 1.0, twice the min's checks is ~200x down
        return ((lmin + 8.0) / (self.locs_by_player[p] + 8.0)) ** (10.0 * bias)

    # below this many checks in logic a world is "opening" and its progression prefers home slots
    ANTI_BK_LOCAL_CHECKS = 15

    def anti_bk_home(self, item):
        """The opening world this (unshared) progression item should stay in, or None."""
        if not item or not self.anti_bk_val():
            return None
        if not self.is_progression(item) or base_of(item) in self.shared_pool_bases:
            return None
        owner = untag(item)[1]
        return owner if self.locs_by_player[owner] < self.ANTI_BK_LOCAL_CHECKS else None

    def anti_bk_hostless(self, itemsToAssign, locationsToAssign):
        """Opening worlds with no home slot left this round (none at all, or all claimed
        by pinned keystones or earlier opening items)."""
        if not self.anti_bk_val():
            return frozenset()
        claims = Counter()
        for it in itemsToAssign:
            if not it:
                continue
            if self.ap_ks_pin and base_of(it) == "KS":
                claims[untag(it)[1]] += 1
            else:
                home = self.anti_bk_home(it)
                if home is not None:
                    claims[home] += 1
        slots = Counter(l.player for l in locationsToAssign)
        return frozenset(p for p in self.multi_ps()
                         if self.locs_by_player[p] < self.ANTI_BK_LOCAL_CHECKS
                         and slots[p] <= claims[p])

    def local_blocked(self, itemsToAssign, locationsToAssign):
        """Pool keys whose remaining copies are all local and whose home world has no slot
        left this round."""
        if not self.localPool:
            return frozenset()
        claims = Counter(untag(it)[1] for it in itemsToAssign if it and self.localPool.get(it))
        slots = Counter(l.player for l in locationsToAssign)
        return frozenset(key for key, owed in self.localPool.items()
                         if owed and owed >= self.itemPool.get(key, 0)
                         and slots[untag(key)[1]] <= claims[untag(key)[1]])

    def place_local(self, itemsToAssign, locationsToAssign):
        """Swap this round's local draws onto home slots (local_blocked guarantees one exists)."""
        if not self.localPool:
            return
        n = min(len(itemsToAssign), len(locationsToAssign))
        for i in range(n):
            item = itemsToAssign[i]
            if not item or not self.localPool.get(item):
                continue
            home = untag(item)[1]
            if locationsToAssign[i].player == home:
                self.localPool[item] -= 1
                continue
            for j in range(n):
                if j == i or locationsToAssign[j].player != home:
                    continue
                if itemsToAssign[j] and self.localPool.get(itemsToAssign[j]):
                    continue  # that slot is already owed to this world
                itemsToAssign[i], itemsToAssign[j] = itemsToAssign[j], itemsToAssign[i]
                self.localPool[item] -= 1
                break

    def ap_ks_cap(self, p, claim_items, locationsToAssign):
        """AP mode: p's slots this round, minus those owed to its opening progression
        (which outranks pinned keystones)."""
        cap = sum(1 for l in locationsToAssign if l.player == p)
        return cap - sum(1 for it in claim_items if it and self.anti_bk_home(it) == p)

    def anti_bk_localize(self, itemsToAssign, locationsToAssign):
        """Swap an opening world's progression onto its own slots, each with probability
        anti_bk_bias."""
        bias = self.anti_bk_val()
        if not bias:
            return
        n = min(len(itemsToAssign), len(locationsToAssign))
        for i in range(n):
            home = self.anti_bk_home(itemsToAssign[i])
            if home is None or locationsToAssign[i].player == home:
                continue
            if bias < 1.0 and self.random.random() > bias:
                continue
            for j in range(n):
                if j == i or locationsToAssign[j].player != home:
                    continue
                other = itemsToAssign[j]
                if other and self.ap_ks_pin and base_of(other) == "KS":
                    continue  # keystones are pinned home in AP mode
                if self.anti_bk_home(other) == home:
                    continue  # don't displace progression that's already home
                itemsToAssign[i], itemsToAssign[j] = itemsToAssign[j], itemsToAssign[i]
                break

    def is_progression(self, item):
        base = base_of(item)
        return base in self.skillsOutput or base in self.eventsOutput or base.startswith("TP")

    def prepare_path(self, free_space):
        abilities_to_open = OrderedDict()
        totalCost = 0.0
        free_space += len(self.balanceList)
        # find the sets of abilities we need to get somewhere
        for area in self.areasReached.keys():
            for connection in self.areas[area].get_connections():
                if connection.target in self.areasReached:
                    continue
                req_sets = connection.get_requirements()
                for req_set in req_sets:
                    requirements = []
                    cost = 0
                    cnts = defaultdict(lambda: 0)
                    for req in req_set:
                        if self.costs[req] > 0:
                            # not in the pool (e.g. held by an unprocessed fass): path is unusable
                            if self.itemPool.get(self.pool_key(req), 0) == 0:
                                requirements = []
                                break
                            base = base_of(req)
                            if base in self.countable_reqs:
                                cnts[req] += 1
                                if cnts[req] > self.inventory[req]:
                                    requirements.append(req)
                                    cost += self.costs[req]
                            else:
                                requirements.append(req)
                                cost += self.costs[req]
                                if self.var(Variation.TPSTARVED, connection.player) and (base.startswith("TP") or base.startswith("Warp")):
                                    cost += self.costs[req]
                                if self.var(Variation.FUCK_GRENADE, connection.player) and base == "Grenade":
                                    cost += self.costs[req] * 5
                                if self.var(Variation.FUCK_WALLS, connection.player) and base in ["WallJump", "Climb"]:
                                    cost += self.costs[req] * 7
                    if len(requirements) <= free_space:
                        for req in requirements:
                            if req not in abilities_to_open:
                                abilities_to_open[req] = (cost, requirements, connection.player)
                            elif abilities_to_open[req][0] > cost:
                                abilities_to_open[req] = (cost, requirements, connection.player)
        # pick a path weighted by 1/cost (and by world starvation, if biased)
        weight = lambda path: 1.0 / abilities_to_open[path][0] * self.anti_bk_boost(abilities_to_open[path][2])
        for path in abilities_to_open:
            totalCost += weight(path)
        position = 0
        target = self.random.random() * totalCost
        path_selected = None
        for path in abilities_to_open:
            position += weight(path)
            if target <= position:
                path_selected = abilities_to_open[path]
                break
        # prefer a cheaper path whose requirements are a subset of the chosen one
        subsetCheck = list(abilities_to_open.keys())
        self.random.shuffle(subsetCheck)
        for path in subsetCheck:
            isSubset = abilities_to_open[path][0] < path_selected[0]
            if isSubset:
                for req in abilities_to_open[path][1]:
                    if req not in path_selected[1]:
                        isSubset = False
                        break
                if isSubset:
                    path_selected = abilities_to_open[path]
        if path_selected:
            for req in path_selected[1]:
                if self.itemPool.get(self.pool_key(req), 0) > 0:
                    self.assignQueue.append(req)
            return path_selected[1]
        return None

    def get_location_from_balance_list(self, prefer_player=None):
        pool = list(range(len(self.balanceList)))
        if prefer_player is not None:
            bias = self.anti_bk_val()
            homes = [i for i in pool if self.balanceList[i][1].player == prefer_player]
            if homes and (bias >= 1.0 or self.random.random() <= bias):
                pool = homes
        target = pool[int(pow(self.random.random(), 1.0 / self.balanceLevel) * len(pool))]
        item, location, assignment, mw_ref = self.balanceList.pop(target)
        if mw_ref:
            # the stashed line is discarded, so its slot is too
            self.free_slot(*mw_ref)
        self.balanceListLeftovers.append(item)
        return location

    def assign_random(self, locs, recurseCount=0, ks_blocked=frozenset(), opening_hostless=frozenset(), local_blocked=frozenset()):
        value = self.random.random()
        position = 0.0
        # unshared progression is weighted by anti_bk_boost and damped for opening_hostless worlds;
        # local_blocked keys and ks_blocked worlds' keystones are not drawn
        bias = self.anti_bk_val()
        prog_weight = lambda p: self.anti_bk_boost(p) * ((1.0 - bias) if p in opening_hostless else 1.0)
        pool_weight = lambda key: 0.0 if (key in local_blocked or (ks_blocked and base_of(key) == "KS" and untag(key)[1] in ks_blocked)) \
            else self.itemPool[key] * (prog_weight(untag(key)[1]) if self.is_progression(key) and base_of(key) not in self.shared_pool_bases else 1.0)
        denom = float(sum(pool_weight(key) for key in self.itemPool.keys()))
        if denom == 0.0:
            log.warning("%s: itemPool was empty! locations: %s, balanced items: %s", self.params.flag_line(), self.locations(), self.items() - self.items(False))
            return self.assign(tag("EX*", self.random_player()))
        for key in self.itemPool.keys():
            position += pool_weight(key) / denom
            if value <= position:
                base = base_of(key)
                # starvation is the owner's preference for their own items; a
                # shared base sits on world 1, so world 1's answer covers it
                owner = untag(key)[1]
                if self.var(Variation.STARVED, owner):
                    if base in self.skillsOutput and recurseCount < 3:
                        return self.assign_random(locs, recurseCount=recurseCount + 1, ks_blocked=ks_blocked, opening_hostless=opening_hostless, local_blocked=local_blocked)
                if self.var(Variation.FUCK_WALLS, owner):
                    if base in ["WallJump", "Climb"] and recurseCount < 3 and self.total_locs() - locs < 40:
                        return self.assign_random(locs, recurseCount=recurseCount + 1, ks_blocked=ks_blocked, opening_hostless=opening_hostless, local_blocked=local_blocked)
                if self.var(Variation.FUCK_GRENADE, owner):
                    if base == "Grenade" and recurseCount < 3 and self.total_locs() - locs < 60:
                        return self.assign_random(locs, recurseCount=recurseCount + 1, ks_blocked=ks_blocked, opening_hostless=opening_hostless, local_blocked=local_blocked)
                if self.var(Variation.TPSTARVED, owner):
                    if base.startswith("TP") and recurseCount < 3 and self.total_locs() - locs < self.costs.get(key, 0):
                        return self.assign_random(locs, recurseCount=recurseCount + 1, ks_blocked=ks_blocked, opening_hostless=opening_hostless, local_blocked=local_blocked)
                return self.assign(key)
    
    costs_to_decrement_by_one = set(["KS", "EC", "HC", "AC", "WaterVeinShard", "GumonSealShard", "SunstoneShard"] + 
                                    [keysanity_ks_itemcode for keysanity_ks_itemcode in keysanityOutput.values()])

    def ap_fix_ks_pairing(self, itemsToAssign, locationsToAssign):
        """AP mode: move each generic keystone to the earliest free slot in its owner's world,
        others keep their order. No pRNG; False if some world can't host its keystones."""
        n = len(locationsToAssign)
        result = [None] * n
        moved_ks = []
        others = []
        for i in range(n):
            item = itemsToAssign[i]
            base, owner = untag(item)
            if base != "KS":
                others.append(item)
            elif locationsToAssign[i].player == owner:
                result[i] = item
            else:
                moved_ks.append(item)
        free = [i for i in range(n) if result[i] is None]
        for item in moved_ks:
            owner = untag(item)[1]
            slot = next((i for i in free if locationsToAssign[i].player == owner), None)
            if slot is None:
                return False
            free.remove(slot)
            result[slot] = item
        for i, item in zip(free, others):
            result[i] = item
        itemsToAssign[:] = result
        return True

    def _grant(self, base, it, pool_item):
        """Cost and inventory update for one world's copy; pool_item is the entry whose
        exhaustion zeroes the cost (the shared one when fanned out)."""
        if base in self.costs_to_decrement_by_one:
            if self.costs[it] > 0:
                self.costs[it] -= 1
        elif base == "RB28":
            if self.costs[it] > 0:
                self.costs[it] -= min(3, self.costs[it])
        elif it in self.costs and self.itemPool.get(pool_item, 0) == 0:
            self.costs[it] = 0
        self.inventory[it] = 1 + self.inventory.get(it, 0)

    def assign(self, item, preplaced=False):
        """item must be tagged with its owner ("Bash|2")."""
        base, owner = untag(item)
        if base in self.shared_pool_bases:
            return self.assign_shared(base, preplaced)
        if base[0:2] in ["MU", "RP"] and item not in self.itemPool:
            for multi_item in self.get_multi_items(base):
                self.assign(tag(multi_item, owner), preplaced)
        else:
            if not preplaced:
                self.itemPool[item] = max(self.itemPool.get(item, 0) - 1, 0)
            self._grant(base, item, item)
        return item

    def assign_shared(self, base, preplaced=False):
        """A shared singleton: one pool copy (world 1), granted to every world."""
        item = tag(base, 1)
        if not preplaced:
            self.itemPool[item] = max(self.itemPool.get(item, 0) - 1, 0)
        for p in self.multi_ps():
            self._grant(base, tag(base, p), item)
        return item

    # an untagged item belongs to the location's world; a tagged one keeps its owner
    def force_assign(self, item, location):
        if "|" not in item:
            item = tag(item, location.player)
        self.assign(item, True)
        self.assign_to_location(item, location)

    # world tour; TODO: replace with generalized preplacement
    def relic_assign(self, location):
        self.force_assign("Relic", location)
        self.areas[location.area].remove_location(location)
        self.relicAreas.add(location.area)

    def relics_in_reach(self):
        """Whether everything placed so far leads to every relic; the fill stops short of opening all it can."""
        reached = set(self.areasReached)
        todo = [] if self.relicAreas <= reached else list(reached)
        while todo:
            for connection in self.areas[todo.pop()].get_connections():
                if connection.target not in reached and connection.cost()[0] <= 0:
                    reached.add(connection.target)
                    todo.append(connection.target)
        return self.relicAreas <= reached

    def assign_to_location(self, item, location):
        zone = location.zone
        hist_written = False
        at_mapstone = location.orig == "MapStone"
        has_cost = item in self.costs.keys()

        loc = location.get_key()

        if at_mapstone:
            loc = self.next_ms_loc(location.player)
            self.mapstonesAssigned[location.player] += 1
            zone = "Mapstone"
        fass_key = (location.player, loc)
        pinned = item in self.early_pins
        if pinned:
            self.early_pins.remove(item)

        fixed_item = self.adjust_item(item, zone)
        if (has_cost or self.params.verbose_spoiler) and not hist_written:
            if at_mapstone:
                ms_name = "Mapstone %s" % self.mapstonesAssigned[location.player]
                if not self.solo():
                    ms_name = "Player %s's %s" % (location.player, ms_name)
                self.append_spoiler(fixed_item, ms_name)
            else:
                self.append_spoiler(fixed_item, location.to_string(self.solo()))
        assignment, mw_ref = self.get_assignment(loc, location.player, fixed_item, zone)

        if base_of(item) in self.eventsOutput:
            self.event_lists[location.player].append(assignment)
        elif self.params.balanced and not has_cost and location.orig != "MapStone" and fass_key not in self.forceAssignedLocs and not pinned:
            self.balanceList.append((fixed_item, location, assignment, mw_ref))
        else:
            self.seeds_text[location.player] += assignment

        if self.params.do_loc_analysis:
            key = location.to_string()
            if location.orig == "MapStone":
                key = "MapStone " + str(self.mapstonesAssigned[location.player])
            item_base = base_of(item)
            if item_base in self.params.locationAnalysisCopy[key]:
                self.params.locationAnalysisCopy[key][item_base] += 1
                self.params.locationAnalysisCopy[location.zone][item_base] += 1

    def append_spoiler(self, fixed_item, location_name):
        base, player = untag(fixed_item)
        pname = "Warp to " + self.warps[base][0] if base in self.warps else Pickup.name(base[:2], base[2:] or "1")
        if not self.solo():
            pname = "Shared %s" % pname if self.is_shared_base(base) else "Player %s's %s" % (player, pname)
        self.padding = max(self.padding, len(pname))
        # keyed by untagged code for form_spoiler's ordering; the player is in the text
        self.spoilerGroup[base].append(pname + "!PDPLC!-from " + location_name + "\n")


    def adjust_item(self, item, zone):
        item, player = untag(item)
        if item in self.skillsOutput:
            item = self.skillsOutput[item]
        elif item in self.eventsOutput:
            item = self.eventsOutput[item]
        elif item in self.keysanityOutput:
            item = self.keysanityOutput[item]
        elif item == "Relic":
            relic = self.choose_relic_for_zone(zone)
            item = "WT#" + relic[0] + "#\\n" + relic[1]
        elif item == "WP*":
            item = self.random_warp_id(player)
        elif item[0:2] in ["MU", "RP"]:
            # resolve starred pickups inside preplaced multipickups
            while "WT/*" in item:
                relic = self.choose_relic_for_zone(zone)
                item = item.replace("WT/*", "WT/#%s#\\n%s" % (relic[0], relic[1]), 1)
            while "WP/*" in item:
                name, x, y, area, logic_location, logic_cost = self.warps[self.random_warp_id(player)]
                item = item.replace("WP/*", "TW/Warp to %s,%s,%s,%s" % (name, x, y, logic_location), 1)
        elif item == "EX*":
            value = self.get_random_exp_value(player)
            self.expRemaining[player] -= value
            self.expSlots[player] -= 1
            item = "EX%s" % value
        return tag(item, player)

    def roll_enhanced(self, p):
        """Roll this world's ES|* / ES|** into Enhanced skills on its spawn; their pool
        slots become EX."""
        weighted = self.itemPool.pop(tag("ES*", p), 0)
        flat = self.itemPool.pop(tag("ES**", p), 0)
        if not weighted and not flat:
            return

        self.itemPool[tag("EX*", p)] = self.itemPool.get(tag("EX*", p), 0) + weighted + flat
        taken = []
        for _ in range(weighted):
            choices = [(c, w) for c, w in self.enhancedWeighted
                       if c not in taken and (c != "FLIGHT" or [f for f in self.enhancedFlight if f not in taken])]
            picked = self.weighted_choice(choices)
            if picked == "FLIGHT":
                picked = self.random.choice([f for f in self.enhancedFlight if f not in taken])
            if picked:
                taken.append(picked)

        for _ in range(flat):
            choices = [(c, 1.0) for c in self.enhancedOutput if c not in taken]
            picked = self.weighted_choice(choices)
            if picked:
                taken.append(picked)

        # Spirit Flame: +20% per ES|*, on top of the rest
        if weighted and "SpiritFlame" not in taken and self.random.random() < min(1.0, 0.2 * weighted):
            taken.append("SpiritFlame")

        # on the spawn: each effect is inert until its base skill is held
        for carrier in taken:
            rb = self.enhancedOutput[carrier]
            self.enhancedSpawn[p].append("%s/%s" % (rb[:2], rb[2:]))

    def weighted_choice(self, choices):
        total = sum(w for _, w in choices)
        if total <= 0:
            return None
        at = self.random.random() * total
        for choice, weight in choices:
            at -= weight
            if at < 0:
                return choice
        return choices[-1][0]

    def get_assignment(self, loc, player, item, zone):
        """(seed line, mw_ref) for owner-tagged item at loc in world player; mw_ref is
        (owner, slot) for a cross-world item, else None."""
        base, owner = untag(item)
        if self.is_shared_base(base):
            owner = player  # shared singletons are local lines; the netcode fans them out
        mw_ref = None
        pickup = ""
        if base.startswith("Warp"):
            name, x, y, area, logic_location, logic_cost = self.warps[base]
            pickup = "TW|Warp to " + name + "," + str(x) + ',' + str(y) + ',' + logic_location
        elif base[2:]:
            pickup = "%s|%s" % (base[:2], base[2:])
        else:
            pickup = "%s|1" % base[:2]
        if owner != player:
            slot = self.place_in_slot(owner, pickup, player, zone)
            pickup = "MW|%s,%s,%s" % (owner, slot, pickup.replace("|", ",", 1))
            mw_ref = (owner, slot)
        return ("%s|%s|%s\n" % (loc, pickup, zone), mw_ref)

    def get_random_exp_value(self, p):
        minExp = self.random.randint(2, 9)
        slots, remaining = self.expSlots[p], self.expRemaining[p]
        if slots <= 1:
            return max(remaining, minExp)
        rand_exp_found = self.inventory[tag("EX*", p)]
        return int(max(remaining * (rand_exp_found + slots / 4) * self.random.uniform(0.0, 2.0) / (slots * (slots + rand_exp_found)), minExp))

    def preferred_difficulty_assign(self, item, locationsToAssign):
        # the location's world's path_diff decides, NORMAL deferring to the item owner's;
        # total and position must use the same weight() or the loop falls through
        asked = self.params_for(untag(item)[1]).path_diff

        def weight(loc):
            pref = self.params_for(loc.player).path_diff
            if pref == PathDifficulty.NORMAL:
                pref = asked
            if pref == PathDifficulty.EASY:
                return (20 - loc.difficulty) * (20 - loc.difficulty)
            return loc.difficulty * loc.difficulty

        candidates = locationsToAssign
        home = self.anti_bk_home(item)
        if home is not None:
            bias = self.anti_bk_val()
            homes = [loc for loc in locationsToAssign if loc.player == home]
            if homes and (bias >= 1.0 or self.random.random() <= bias):
                candidates = homes
        total = 0.0
        for loc in candidates:
            total += weight(loc)
        value = self.random.random()
        position = 0.0
        for i in range(0, len(candidates)):
            position += weight(candidates[i]) / total
            if value <= position:
                self.assign_to_location(item, candidates[i])
                break
        locationsToAssign.remove(candidates[i])

    def form_areas(self):
        if self.params.do_loc_analysis:
            self.params.locationAnalysis["FinalEscape EVWarmth (-240 512)"] = self.params.itemsToAnalyze.copy()
            self.params.locationAnalysis["FinalEscape EVWarmth (-240 512)"]["Zone"] = "Horu"

        # sorry for this - only intended to last as long as 3.0 beta lasts
        meta = self.meta
        self.world_locs = len(meta["locs"])
        for p in self.multi_ps():
            logic_path_tags = self.logic_path_tags(p)
            keysOnlyForDoors = self.var(Variation.ENTRANCE_SHUFFLE, p)
            enemy = self.enemy_logic.get(p)
            for loc_name, loc_info in meta["locs"].items():
                area = Area(loc_name, p)
                self.areasRemaining.append(area.name)
                self.areas[area.name] = area

                loc = Location(
                    int(loc_info["x"]),
                    int(loc_info["y"]),
                    area.name,
                    loc_info["item"],
                    int(loc_info["difficulty"]),
                    loc_info["zone"],
                    p
                )
                area.add_location(loc)

                if self.params.do_loc_analysis:
                    key = loc.to_string()
                    if key not in self.params.locationAnalysis:
                        self.params.locationAnalysis[key] = self.params.itemsToAnalyze.copy()
                        self.params.locationAnalysis[key]["Zone"] = loc.zone
                    zoneKey = loc.zone
                    if zoneKey not in self.params.locationAnalysis:
                        self.params.locationAnalysis[zoneKey] = self.params.itemsToAnalyze.copy()
                        self.params.locationAnalysis[zoneKey]["Zone"] = loc.zone

            for home_name, home_info in meta["homes"].items():
                area = Area(home_name, p)
                self.areasRemaining.append(area.name)
                self.areas[area.name] = area

                for conn_target_name, conn_info in home_info["conns"].items():
                    connection = Connection(home_name, conn_target_name, self, p)

                    paths = enemy.paths(home_name, conn_target_name, conn_info) if enemy else conn_info["paths"]
                    if paths == []:
                        connection.add_requirements(["Free"], 1)
                    for path in paths or []:
                        valid = True
                        path_tags = path[0]
                        for path_tag in path_tags:
                            if path_tag not in logic_path_tags:
                                valid = False
                                break
                        if valid:
                            if keysOnlyForDoors:
                                altered_path = keys_only_for_doors(home_name, conn_target_name, path)
                                connection.add_requirements(altered_path[1:], self.get_difficulty(path_tags))
                            else:
                                connection.add_requirements(list(path[1:]), self.get_difficulty(path_tags))

                    if connection.get_requirements():
                        area.add_connection(connection)

                    if self.var(Variation.KEYSANITY, p):
                        connection.keys = 0

    def connect_doors(self, door1, door2, requirements=["Free"], p=1):
        connection1 = Connection(door1.name, door2.name, self, p)
        connection1.add_requirements(requirements, 1)
        self.get_area(door1.name, p).add_connection(connection1)
        connection2 = Connection(door2.name, door1.name, self, p)
        connection2.add_requirements(requirements, 1)
        self.get_area(door2.name, p).add_connection(connection2)
        dat_string = str(door1.get_key()) + "|EN|" + str(door2.x) + "|" + str(door2.y) + "\n" + str(door2.get_key()) + "|EN|" + str(door1.x) + "|" + str(door1.y) + "\n"
        spoiler_string = str("    {} <-> {}\n".format(door1.name, door2.name))
        return dat_string, spoiler_string

    def randomize_entrances(self, p=1):
        # world p only; each world shuffles independently
        doors = doors_inner + doors_outer

        for door_name, x, y in doors:
            area = self.get_area(door_name, p)
            connections = area.get_connections()[:]
            for connection in connections:
                if ("OuterDoor" in connection.target) or ("InnerDoor" in connection.target):
                    area.remove_connection(connection)


        dungeonOuterDoors = [Door("GinsoOuterDoor", 527, -43), Door("ForlornOuterDoor", -668, -246), Door("HoruOuterDoor", -78, 2)]

        oneWayLobbyDoors = [Door("HoruEscapeOuterDoor", 18, 100), Door("R1OuterDoor", 125, 382)]

        twoWayLobbyDoors = [Door("HoruInnerDoor", 68, 169), Door("L1OuterDoor", 20, 371), Door("L2OuterDoor", 13, 293), Door("L3OuterDoor", 18, 248),
                            Door("L4OuterDoor", 14, 191), Door("R2OuterDoor", 128, 288), Door("R3OuterDoor", 126, 245), Door("R4OuterDoor", 126, 196)]
        
        deadEndDoors = [Door("GinsoInnerDoor", 522, 1), Door("ForlornInnerDoor", -717, -408), Door("HoruEscapeInnerDoor", -242, 489),
                        Door("L1InnerDoor", -24, 369), Door("L2InnerDoor", -13, 301), Door("L3InnerDoor", -28, 244), Door("L4InnerDoor", -12, 188),
                        Door("R1InnerDoor", 153, 413), Door("R2InnerDoor", 163, 266), Door("R3InnerDoor", 171, 218), Door("R4InnerDoor", 144, 151)]

        header = "Entrances: {\n" if self.solo() else "Player %s's Entrances: {\n" % p
        self.entrance_spoiler += header
        doorStr = ""

        # R1 stays vanilla (its cutscene softlocks); it is also absent from doors_inner/doors_outer
        R1Outer = oneWayLobbyDoors.pop(1)
        R1Inner = deadEndDoors.pop(7)
        dat_s, spoiler_s = self.connect_doors(R1Outer, R1Inner, p=p)
        doorStr += dat_s
        self.entrance_spoiler += spoiler_s

        # one dungeon outer door leads to a two-way Horu lobby door
        outerIdx, outerDoor = self.random.choice(list(enumerate(dungeonOuterDoors)))
        lobbyIdx, lobbyDoor = self.random.choice(list(enumerate(twoWayLobbyDoors)))
        dungeonOuterDoors.pop(outerIdx)
        twoWayLobbyDoors.pop(lobbyIdx)
        dat_s, spoiler_s = self.connect_doors(outerDoor, lobbyDoor, p=p)
        doorStr += dat_s
        self.entrance_spoiler += spoiler_s

        # every remaining non-dead-end door leads to a dead end
        nonDeadEndDoors = dungeonOuterDoors + oneWayLobbyDoors + twoWayLobbyDoors
        self.random.shuffle(deadEndDoors)
        for i in range(len(deadEndDoors)):
            dat_s, spoiler_s = self.connect_doors(nonDeadEndDoors[i], deadEndDoors[i], p=p)
            doorStr += dat_s
            self.entrance_spoiler += spoiler_s
            if deadEndDoors[i].name == "HoruEscapeInnerDoor":
                for key in keys_only_for_doors("", nonDeadEndDoors[i].name, ("GinsoKey", "ForlornKey", "HoruKey")):
                    self.escape_keys[p] = self.pool_key(tag(key, p))

        self.entrance_spoiler += "}\n"
        return doorStr

    def setSeedAndPlaceItems(self, params, preplaced={}, retries=10, verbose_paths=False):
        self.verbose_paths = verbose_paths
        self.params = params
        # one parse for every attempt and world; never mutated
        self.meta = get_areas(self.params.areas_ori_path)
        # roll_world's args -> its roll; most attempts of a run pass the same args
        self.enemy_roll_memo = {}
        # a view per world, built only when some world has overrides
        self.world_params = {}
        if getattr(params, "world_settings", None):
            self.world_params = {p: params.world_params(p)
                                 for p in range(1, (params.players or 1) + 1)}

        self.random = random.Random()
        self.random.seed(stable_string_hash(self.params.seed))
        # keys are (world, loc), a bare loc meaning world 1; an owner tag ("SK0|3") survives translation
        self.preplaced = {}
        for k, v in preplaced.items():
            world, loc = k if isinstance(k, tuple) else (1, k)
            base, _, owner = v.partition("|")
            if base[0:2] == "RG":
                picked = self.pick_group_members(base)
                base = picked[0] if picked else "NO1"
            base = self.codeToName.get(base, base)
            if base in ("HC1", "AC1", "EC1", "KS1", "MS1") and loc != 2:
                base = base[0:2]  # the pool's name; spawn keeps "HC1" for its multipickup line
            self.preplaced[(world, loc)] = "%s|%s" % (base, owner) if owner else base
        self.is_cloned = self.params.sync.enabled and self.params.sync.mode == MultiplayerGameType.SHARED
        self.is_multi = self.params.sync.enabled and self.params.sync.mode == MultiplayerGameType.MULTIWORLD
        if self.params.sync.enabled and self.params.sync.mode == MultiplayerGameType.SHARED and not self.params.sync.cloned:
            log.error("Seperate Seeds generation was removed (2026-07); use Cloned Seeds or Multiworld.")
            return None
        if self.params.sync.enabled and self.params.sync.mode == MultiplayerGameType.SPLITSHARDS:
            log.error("SplitShards generation was removed (2026-07).")
            return None

        # seed_count: distinct worlds generated; clone_count: copies of world 1 cloned coop hands out
        self.seed_count = self.params.players if self.is_multi else 1
        self.clone_count = 1
        if self.is_cloned:
            self.clone_count = len(self.params.sync.teams) if self.params.sync.teams else self.params.players
        # relic zones are per world, and relics never cross worlds
        self.relicZones = {p: self.random.sample(["Glades", "Grove", "Grotto", "Blackroot", "Swamp", "Ginso", "Valley", "Misty", "Forlorn", "Sorrow", "Horu"], self.params_for(p).relic_count)
                           for p in self.multi_ps() if self.var(Variation.WORLD_TOUR, p)}
        # retries bump starting_skills; the params keep what was asked for
        skills = getattr(self.params, "starting_skills", None)
        try:
            return self.placeItemsMulti(retries)
        finally:
            if getattr(self.params, "starting_skills", None) != skills:
                self.params.starting_skills = skills

    def placeItemsMulti(self, retries):
        placements = []
        self.playerID = 1

        try:
            spoiler = self.placeItems(0, retries < 7)
        except MultiworldSlotOverflow as e:
            log.warning("%s (retrying)", e)
            spoiler = None
        if not spoiler:
            if retries > 0:
                if self.params.start != "Glades" and retries < 4:
                    log.info("Failed to generate with %s spawn and %s starting skills, adding another" % (self.params.start, self.params.starting_skills))
                    self.params.starting_skills += 1
                retries -= 1
            else:
                log.error("""Seed not completeable with these params and placements.
                            ItemCount: %s
                            Items remaining: %s,
                            Areas reached: %s,
                            AreasRemaining: %s,
                            Inventory: %s,
                            Forced Assignments: %s,
                            Buried: %s,
                            Early: %s,
                            Nonzero Costs:%s,
                            Partial Seeds: %s""",
                            self.locations(),
                            {k: v for k, v in self.itemPool.items() if v > 0},
                            [x for x in self.areasReached],
                            [x for x in self.areasRemaining],
                            {k: v for k, v in self.inventory.items() if v != 0},
                            self.forcedAssignments,
                            self.buried,
                            self.early,
                            {k: v for k, v in self.costs.items() if v != 0},
                            "\n".join("player %s:\n%s" % kv for kv in self.seeds_text.items()))
                return None
            return self.placeItemsMulti(retries)

        from archipelago.convert import keytiers_meta
        # the walk's door order is only known now; every AP seed's doors tier off it
        self.params.ks_door_order = {str(p): [list(e) for e in self.ks_door_order[p]]
                                     for p in self.multi_ps()}
        for p in self.multi_ps():
            metas = [keytiers_meta(self.params, p)]  # None outside AP mode
            if self.var(Variation.ENEMY_RANDO, p):
                metas.append(enemyopts.meta_line(getattr(self.params_for(p), "enemy_opts", None), floors=self.params.enemy_floors))
            if p in self.enemy_rolls:
                metas.append(enemyroll.meta_line(self.enemy_rolls[p]))
                metas.append(self.enemy_logic[p].shut_line())
            for meta in filter(None, metas):
                first, _, rest = self.seeds_text[p].partition("\n")
                self.seeds_text[p] = first + "\n" + meta + "\n" + rest

        if self.is_multi:
            for p in self.multi_ps():
                self.seeds_text[p] += self.mw_manifest(p)
                placements.append((self.seeds_text[p], spoiler))
        else:
            for _ in range(self.clone_count):
                placements.append((self.seeds_text[1], spoiler))
        # self.starts is the resolved spot per world; params.spawn keeps the solo
        # summary, which reads "Random" for a multiworld that rolled per world
        spawns = [self.starts[w] for w in self.multi_ps()]
        # the enemy lines are rebuilt from params on every download: placements drop // lines
        enemy_rolls = {str(w): rolls for w, rolls in self.enemy_rolls.items()} or None
        if (self.params.spawn != self.start or list(getattr(self.params, "spawns", []) or []) != spawns
                or getattr(self.params, "enemy_rolls", None) != enemy_rolls):
            self.params.spawn = self.start
            self.params.spawns = spawns
            self.params.enemy_rolls = enemy_rolls
            if getattr(self.params, "_store", True):
                self.params.put()
        return placements

    def mw_manifest(self, p):
        """p's slot manifest: `-(slot+2)|MW|<finder>,<holder>,<code>,<id>|<zone>` per slot.
        Holder is left empty here; only the AP download join fills it."""
        lines = ""
        for slot, entry in enumerate(self.mw_slots[p]):
            if entry is None:
                continue  # slot freed by balance churn and never reused
            pickup, finder, zone = entry
            code, _, id = pickup.partition("|")
            lines += "%s|MW|%s,,%s,%s|%s\n" % (-(slot + 2), finder, code, id, zone)
        return lines

    def drop_overflow(self, n):
        """Take up to n items out of the custom pools, bottom rows first, one world at a time
        from the last. Returns how many came out."""
        rows = {p: [self.poolContrib[(p, raw)] for raw in reversed(self.poolRows.get(p, []))
                    if (p, raw) in self.poolContrib] for p in self.multi_ps()}
        dropped = 0
        while dropped < n:
            took = False
            for p in reversed(self.multi_ps()):
                row = next((r for r in rows[p] if r[1] > 0 and self.itemPool.get(r[0], 0) > 0), None)
                if row is None or dropped >= n:
                    continue
                row[1] -= 1
                self.itemPool[row[0]] -= 1
                self.overflow[row[0]] += 1
                if self.localPool.get(row[0], 0) > self.itemPool[row[0]]:
                    self.localPool[row[0]] = self.itemPool[row[0]]
                dropped += 1
                took = True
            if not took:
                break
        return dropped

    def locations(self):
        """Number of remaining locations that can have items in them"""
        remaining_fass = len(self.forcedAssignments) - len(self.forceAssignedLocs)
        return sum([len(area.locations) for area in self.areas.values()]) - remaining_fass + len(self.reservedLocations)

    def items(self, include_balanced=True):
        """Number of items left to place"""
        balanced = len(self.balanceListLeftovers) if include_balanced else 0
        return sum([v for v in self.itemPool.values()]) + balanced + len(self.buried) + len(self.early)

    def buried_skill_names(self, player):
        """Skills a Buried or Early fass has claimed for this world (runs before codeToName is usable)."""
        by_code = {code: name for name, code in self.skillsOutput.items()}
        names = set()
        for (p, loc), v in self.preplaced.items():
            if loc < BURIED_LOC_BASE:
                continue
            base_v, _, owner_v = v.partition("|")
            if (int(owner_v) if owner_v else p) != player:
                continue
            if base_v[0:2] in ("MU", "RP"):
                codes = [c + i for (c, i) in decompose_multi_value(base_v[2:])]
            else:
                codes = [base_v]
            names.update(by_code[c] for c in codes if c in by_code)
        return names

    def unearth_buried(self):
        """Return buried items to the pool once enough locations are reachable (depth capped
        at the whole map)."""
        reached = self.total_locs() - self.locations()
        still_buried = []
        for depth, item in self.buried:
            if reached >= min(depth, self.total_locs()):
                self.itemPool[item] = self.itemPool.get(item, 0) + 1
            else:
                still_buried.append((depth, item))
        self.buried = still_buried

    def early_target(self, depth):
        """The spot inside an Early window the item waits for: uniform over the window."""
        cap = min(depth, self.total_locs())
        return self.random.randrange(1, cap) if cap > 1 else 0

    def early_due(self, opened, size):
        """Early items this round takes: its span (opened..opened+size) reaches their target or
        crosses their depth. A depth already passed is a warning, not a refusal."""
        due, waiting = [], []
        for depth, target, item in self.early:
            cap = min(depth, self.total_locs())
            if opened >= cap:
                self.gen_warnings["%s placed past Early%03d: every earlier round was full" % (base_of(item), depth)] = "soft-warning"
                due.append((depth, target, item))
            elif opened + size > target or opened + size >= cap:
                due.append((depth, target, item))
            else:
                waiting.append((depth, target, item))
        self.early = waiting
        return due

    def place_repeatables(self):
        # repeatables are world-local
        repeatables = defaultdict(list)
        for item, count in [(i,c)  for (i,c) in self.itemPool.items()]:
            if item.startswith("RP"):
                base, owner = untag(item)
                repeatables[owner] += count * [base]
                del self.itemPool[item]
        for p, reps in repeatables.items():
            if reps:
                forced_here = set(loc for (pp, loc) in self.forcedAssignments if pp == p)
                # still open: relics have already taken (and removed) their locations
                open_here = {l.get_key() for a in self.areas.values() if a.player == p for l in a.locations}
                true_rep_locs = [loc for loc in set(repeatable_locs) - forced_here if loc in open_here]
                for loc, pickup in zip(self.random.sample(true_rep_locs, len(reps)), reps):
                    self.forcedAssignments[(p, loc)] = pickup

    def off_tokens(self, p, found, tokens, pool=True):
        """Which of these areas.ori requirements world p never meets with its start, its whole pool (or none of it) and what
        lies on the forced spots found; a Buried row is found once its items are back in the pool."""
        placed, waiting = Counter(), Counter()
        for key, value in self.forcedAssignments.items():
            if key[1] < (EARLY_LOC_BASE if pool else BURIED_LOC_BASE):
                base, _, owner = value.partition("|")
                for item in self.get_multi_items(base) if base[0:2] in ["MU", "RP"] else [base]:
                    item = self.pool_key(tag(item, owner or key[0]))
                    placed[item] += key[1] < BURIED_LOC_BASE  # a Buried row only holds back what the pool has
                    waiting[item] += key not in found
        off = set()
        for token in tokens:
            ask = Connection("", "", self, p)
            ask.add_requirements([token], 0)
            need = ask.requirements[0]  # one item, as often as the token asks
            if need and self.costs.get(need[0], 0) > 0:
                item = self.pool_key(need[0])
                drawn = self.itemPool.get(item, 0) - self.overflow[item] if pool else 0
                if self.inventory.get(need[0], 0) + max(drawn, placed[item]) - waiting[item] < len(need):
                    off.add(token)
        return frozenset(off)

    def enemy_offs(self):
        """{world: its off_tokens at each step of a walk past the vanilla enemies that picks up the forced items it comes to}"""
        tokens = enemytags.tokens(self.meta)
        forced = {key for key in self.forcedAssignments if key[1] < EARLY_LOC_BASE}
        found = {key for key in forced if key[1] == 2}
        # the start's own kit comes first: it is all a fill has to begin with
        offs = {p: [self.off_tokens(p, found, tokens, pool=False), self.off_tokens(p, found, tokens)] for p in self.multi_ps()}
        while found < forced:
            here, reached = set(), 0
            for p, steps in offs.items():
                places = enemytags.past_vanilla(self.meta, self.logic_path_tags(p), steps[-1], self.spawn_logic_areas[self.starts[p]])
                locs = [info for name, info in self.meta["locs"].items() if name in places]
                reached += len(locs)
                here |= {(p, door_key(int(info["x"]), int(info["y"]))) for info in locs}
                here |= {(p, 24 + 4 * n) for n in range(sum(info["item"] == "MapStone" for info in locs))}
            here |= {key for key in forced if BURIED_LOC_BASE <= key[1] <= BURIED_LOC_BASE + reached}
            new = (here & forced) - found
            # shuffled doors may lead to a spot this walk never comes to, so the last step has them all
            found |= new or forced
            for p, steps in offs.items():
                steps.append(self.off_tokens(p, found, tokens))
        return offs

    def placeItems(self, depth=0, worried=False):
        self.reset(worried)
        keystoneCount = defaultdict(lambda: 0)
        mapstoneCount = defaultdict(lambda: 0)
        # AP mode: unexported generic keystones stay in their owner's world (AP logic can't see
        # a native cross-world KS)
        from archipelago.convert import exports_generic_keystones
        ap_ks_pin = (getattr(self.params, "ap_mode", False) and self.seed_count > 1
                     and not exports_generic_keystones(self.params))
        self.ap_ks_pin = ap_ks_pin

        offs = self.enemy_offs() if any(self.var(Variation.ENEMY_RANDO, p) for p in self.multi_ps()) else None
        self.overflow = Counter()
        for p in self.multi_ps():
            if self.var(Variation.ENEMY_RANDO, p):
                view = self.params_for(p)
                opts, tags, start = getattr(view, "enemy_opts", None), self.logic_path_tags(p), self.spawn_logic_areas[self.starts[p]]
                floors = enemyopts.floors_on(opts, self.params.enemy_floors)
                *earlier, off = offs[p]
                key = (self.params.seed, p, repr(opts), tuple(tags), off, floors, start, tuple(earlier))
                if key not in self.enemy_roll_memo:
                    self.enemy_roll_memo[key] = enemytags.roll_world(self.params.seed, p, opts, tags, off, self.meta, floors, start, earlier)
                self.enemy_rolls[p] = list(self.enemy_roll_memo[key])
                self.enemy_logic[p] = enemytags.EnemyLogic(self.enemy_rolls[p], self.meta, floors)

        self.form_areas()
        self.create_warp_paths()
        if self.params.do_loc_analysis:
            self.params.locationAnalysisCopy = {}
            for location in self.params.locationAnalysis:
                self.params.locationAnalysisCopy[location] = {}
                for item in self.params.locationAnalysis[location]:
                    self.params.locationAnalysisCopy[location][item] = self.params.locationAnalysis[location][item]

        for p in self.multi_ps():
            self.seeds_text[p] += (self.params_for(p).flag_line(self.verbose_paths) + "\n")

        self.spoilerGroup = defaultdict(list)
        self.relicSpoiler = []

        for p in self.multi_ps():
            if self.var(Variation.ENTRANCE_SHUFFLE, p):
                self.seeds_text[p] += self.randomize_entrances(p)

        for p in self.multi_ps():
            if self.var(Variation.WORLD_TOUR, p):
                locations_by_zone = OrderedDict({zone: [] for zone in self.relicZones[p]})
                for area in self.areas.values():
                    if area.player != p:
                        continue
                    for location in area.locations:
                        if location.zone in locations_by_zone:
                            locations_by_zone[location.zone].append(location)

                for locations in locations_by_zone.values():
                    self.random.shuffle(locations)

                    relic_loc = None

                    while not relic_loc and len(locations):
                        next_loc = locations.pop()
                        if next_loc.orig == "MapStone":
                            continue
                        # TODO: re-impl relics via preplacement
                        if (next_loc.player, next_loc.get_key()) in self.forcedAssignments:
                            continue
                        relic_loc = next_loc
                    self.relic_assign(relic_loc)
            # capture before spoilerGroup is replaced
            self.relicSpoiler = [(item, instance) for item in self.spoilerGroup.keys() if item[:2] == "WT" for instance in self.spoilerGroup[item]]

        self.place_repeatables()

        for p in self.multi_ps():
            if (p, 2) not in self.forcedAssignments:
                continue
            raw_item = self.forcedAssignments[(p, 2)]
            del self.forcedAssignments[(p, 2)]
            # the seed line carries every world's shared draws; pool and spoiler book only this world's
            book_item = self.spawn_book.get(p, raw_item)
            item = tag(raw_item, p)
            self.assign(tag(book_item, p))
            if book_item[0:2] in ["MU", "RP"] and tag(book_item, p) not in self.itemPool:
                for multi_item in self.get_multi_items(book_item):
                    if not multi_item.startswith("WS"): # avoid dumb padding thing
                        self.append_spoiler(self.adjust_item(tag(multi_item, p), "Glades"), "Spawn")
            else:
                name = self.codeToName.get(book_item, book_item)
                self.append_spoiler(self.adjust_item(tag(name, p), "Glades"), "Spawn")
            ass, _ = self.get_assignment(2, p, self.adjust_item(item, "Glades"), "Glades")
            self.seeds_text[p] += ass

        if len(self.spoilerGroup):
            self.spoiler.append((["Spawn"], [], self.spoilerGroup))
            self.spoilerGroup = defaultdict(list)

        # Buried and Early items leave the pool (hidden from fill and path forcing) until their
        # round comes; a multipickup holds each part at the row's depth
        for key in [k for k in self.forcedAssignments if k[1] >= BURIED_LOC_BASE]:
            p, loc = key
            early = loc >= EARLY_LOC_BASE
            # not "depth": that is placeItems' retry counter
            held_depth = loc - (EARLY_LOC_BASE if early else BURIED_LOC_BASE)
            held, kind = (self.early, "Early") if early else (self.buried, "Buried")
            v = self.forcedAssignments.pop(key)
            base_v, _, owner_v = v.partition("|")
            fass_p = int(owner_v) if owner_v else p
            parts = self.get_multi_items(base_v) if base_v[0:2] in ["MU", "RP"] else [base_v]
            for item in parts:
                pool_k = self.pool_key(tag(item, fass_p))
                # hold only what the pool gave up: every held entry comes back
                if self.itemPool.get(pool_k, 0) > 0:
                    self.itemPool[pool_k] -= 1
                    held.append((held_depth, pool_k))
                    continue
                # the start TP went to spawn and TPGlades took its pool slot
                if item == "TP" + self.starts.get(fass_p, ""):
                    glades = self.pool_key(tag("TPGlades", fass_p))
                    if self.itemPool.get(glades, 0) > 0:
                        self.itemPool[glades] -= 1
                        held.append((held_depth, glades))
                        continue
                self.gen_warnings["%s%03d: the pool had no %s left for it" % (kind, held_depth, base_of(pool_k))] = "warning"

        # one draw per held item, in pull order, so a seed string always waits for the same spot
        self.early = [(d, self.early_target(d), item) for d, item in self.early]

        # fass pool bookkeeping: an owner tag decrements the owner's entry, else the host world's
        for (p, loc), v in self.forcedAssignments.items():
            base_v, _, owner_v = v.partition("|")
            fass_p = int(owner_v) if owner_v else p
            if base_v[0:2] in ["MU", "RP"]:
                for item in self.get_multi_items(base_v):
                    key = self.pool_key(tag(item, fass_p))
                    if key in self.itemPool:
                        self.itemPool[key] -= 1
                    loc_name = all_locations[loc].to_string() if loc in all_locations else str(loc)
                    name = item
                    if not self.solo():
                        name = "Shared %s" % item if self.is_shared_base(item) else "Player %s's %s" % (fass_p, item)
                        loc_name = "Player %s's %s" % (p, loc_name)
                    self.spoilerGroup[item].append("%s preplaced at %s \n" % (name, loc_name))
            tagged_v = self.pool_key(tag(base_v, fass_p))
            if tagged_v in self.itemPool:
                self.itemPool[tagged_v] -= 1

        locationsToAssign = []
        self.connectionQueue = []
        self.reservedLocations = []

        self.skillCount = 10 * self.seed_count

        self.doorQueue = defaultdict(OrderedDict)
        self.mapQueue = defaultdict(OrderedDict)
        spoilerPath = []

        for p in self.multi_ps():
            if self.var(Variation.OPEN_WORLD, p):
                # the first Glades keystone door is free
                for connection in list(self.get_area("GladesFirstKeyDoor", p).connections):
                    if connection.target == tag("GladesFirstKeyDoorOpened", p):
                        self.get_area("GladesFirstKeyDoor", p).remove_connection(connection)
                connection = Connection("GladesFirstKeyDoor", "GladesFirstKeyDoorOpened", self, p)
                connection.add_requirements([], 0)
                self.get_area("GladesFirstKeyDoor", p).add_connection(connection)

            if self.var(Variation.ENTRANCE_SHUFFLE, p) and self.params_for(p).key_mode == KeyMode.SHARDS:
                for connection in list(self.get_area("TeleporterNetwork", p).connections):
                    if base_of(connection.target) in ["HoruTeleporter", "GinsoTeleporter", "ForlornTeleporter"]:
                        self.get_area("TeleporterNetwork", p).remove_connection(connection)
                connection = Connection("TeleporterNetwork", "HoruTeleporter", self, p)
                connection.add_requirements(["TPHoru", "SunstoneShard", "SunstoneShard"], 0)
                self.get_area("TeleporterNetwork", p).add_connection(connection)
                connection = Connection("TeleporterNetwork", "GinsoTeleporter", self, p)
                connection.add_requirements(["TPGinso", "WaterVeinShard", "WaterVeinShard"], 0)
                self.get_area("TeleporterNetwork", p).add_connection(connection)
                connection = Connection("TeleporterNetwork", "ForlornTeleporter", self, p)
                connection.add_requirements(["TPForlorn", "GumonSealShard", "GumonSealShard"], 0)
                self.get_area("TeleporterNetwork", p).add_connection(connection)

            self.reach_area(tag(self.spawn_logic_areas[self.starts[p]], p))

        if getattr(self.params, "ap_mode", False):
            # a room would count on this spot's item before the goal modes let Ori have it
            for p in self.multi_ps():
                self.forcedAssignments.setdefault((p, FINALE_LOC), "EX100")
        # a forced finale is off the map: not a pending location fass, and it takes nothing at the end
        forced_finales = {p for p in self.multi_ps() if (p, FINALE_LOC) in self.forcedAssignments}
        self.forceAssignedLocs |= {(p, FINALE_LOC) for p in forced_finales}
        open_finales = self.seed_count - len(forced_finales)

        # EXP fills the rest; each open final escape is one slot beyond locations()
        self.expSlots = {p: 0 for p in self.multi_ps()}
        slots_to_fill = self.locations() - sum([v for v in self.itemPool.values()]) - len(self.buried) - len(self.early) + open_finales
        if slots_to_fill < 0:
            dropped = self.drop_overflow(-slots_to_fill)
            if dropped:
                self.gen_warnings["Item pool larger than world - dropped %s items to compensate." % dropped] = "warning"
            slots_to_fill += dropped
        for p in self.multi_ps():
            self.itemPool.setdefault(tag("EX*", p), 0)
        for _ in range(slots_to_fill):
            owner = self.random_player()
            self.itemPool[tag("EX*", owner)] += 1
            self.expSlots[owner] += 1
        for p in self.multi_ps():
            exp_pickups = self.itemPool[tag("EX*", p)]
            if self.params_for(p).exp_pool == 10000 and 0 < exp_pickups < 25:
                world = "World %s: " % p if self.seed_count > 1 else ""
                self.gen_warnings["%s10k Experience was compressed into %s pickups, expect large values" % (world, exp_pickups)] = "soft-warning"
        locs = self.locations()
        while locs > 0:
            if locs != self.items() - open_finales:  # each open final escape holds one extra item
                log.warning("Item (%s) /Location (%s) desync!", self.items(), self.locations())
            self.balanceLevel += 1
            opening = True
            while opening:
                (opening, keys, mapstones) = self.open_free_connections()
                for p in self.multi_ps():
                    keystoneCount[p] += keys[p]
                    mapstoneCount[p] += mapstones[p]
                    if mapstoneCount[p] >= 9:
                        mapstoneCount[p] = 11
                    if mapstoneCount[p] == 8:
                        mapstoneCount[p] = 9
                for connection in self.connectionQueue:
                    self.areas[connection[0]].remove_connection(connection[1])
                self.connectionQueue = []
            reset_loop = False
            # the round's opening count: get_all_accessible_locations hands its slots out of the areas
            round_opened = self.total_locs() - self.locations()
            locationsToAssign, reset_loop = self.get_all_accessible_locations()
            if self.buried:
                self.unearth_buried()

            # nothing to open and nowhere to place: force progression
            if (not any(self.doorQueue[p] and self.inventory[tag("KS", p)] >= keystoneCount[p] for p in self.multi_ps())
                    and not any(self.mapQueue[p] and self.inventory[tag("MS", p)] >= mapstoneCount[p] for p in self.multi_ps())
                    and not reset_loop and len(locationsToAssign) == 0):
                if self.reservedLocations:
                    locationsToAssign.append(self.reservedLocations.pop(0))
                    locationsToAssign.append(self.reservedLocations.pop(0))
                spoilerPath = self.prepare_path(len(locationsToAssign) + len(self.balanceList))
                if self.params.balanced:
                    for item in self.assignQueue:
                        if len(self.balanceList) == 0:
                            break
                        # an opening world's forced progression prefers reclaiming its own slot
                        locationsToAssign.append(self.get_location_from_balance_list(self.anti_bk_home(item)))
                if not self.assignQueue:
                    # cornered: start over
                    if depth > max(self.seed_count * self.seed_count, 1):
                        return
                    return self.placeItems(depth + 1, worried)

            itemsToAssign = []
            ks_deficit = sum(max(keystoneCount[p] - self.inventory[tag("KS", p)], 0) for p in self.multi_ps())
            ms_deficit = sum(max(mapstoneCount[p] - self.inventory[tag("MS", p)], 0) for p in self.multi_ps())
            need = len(self.assignQueue) + ks_deficit + ms_deficit
            if ap_ks_pin:
                # unhostable keystones defer instead of demanding space; an empty round
                # against real need still corners
                q_ks = Counter(untag(it)[1] for it in self.assignQueue if base_of(it) == "KS")
                blocked = 0
                for p in self.multi_ps():
                    want = q_ks[p] + max(keystoneCount[p] - self.inventory[tag("KS", p)], 0)
                    cap = self.ap_ks_cap(p, itemsToAssign + self.assignQueue, locationsToAssign)
                    blocked += max(want - cap, 0)
                cornered = (len(locationsToAssign) < need - blocked
                            or (not locationsToAssign and need > 0))
            else:
                cornered = len(locationsToAssign) < need
            if cornered:
                # spend the reserved pair, else start over
                if not self.reservedLocations:
                    if depth > max(self.seed_count * self.seed_count, 1):
                        return
                    return self.placeItems(depth + 1, worried)
                locationsToAssign.append(self.reservedLocations.pop(0))
                locationsToAssign.append(self.reservedLocations.pop(0))
            # Early items take only the slots the round's forcing leaves spare
            early_room = max(0, len(locationsToAssign) - need)
            early_due = self.early_due(round_opened, len(locationsToAssign)) if self.early else []
            for i in range(0, len(locationsToAssign)):
                locs = self.locations()
                if self.assignQueue:
                    qi = 0
                    if ap_ks_pin:
                        # skip (but keep queued) keystones their owner's world can't host this round
                        while qi < len(self.assignQueue):
                            base, qp = untag(self.assignQueue[qi])
                            if base == "KS":
                                cap = self.ap_ks_cap(qp, itemsToAssign + self.assignQueue, locationsToAssign)
                                held = sum(1 for it in itemsToAssign if it == tag("KS", qp))
                                if held >= cap:
                                    qi += 1
                                    continue
                            break
                    if qi < len(self.assignQueue):
                        itemsToAssign.append(self.assign(self.assignQueue.pop(qi)))
                        continue
                    # the whole queue is unhostable keystones; fall through
                # a due Early item outranks the per-world cell forcing, inside its spare slots
                if early_due and early_room > 0:
                    early_room -= 1
                    # holding it already took this copy out of the pool
                    item = self.assign(early_due.pop(0)[-1], True)
                    self.early_pins.append(item)
                    itemsToAssign.append(item)
                    continue
                for p in self.multi_ps():
                    if self.inventory[tag("KS", p)] < keystoneCount[p]:
                        if ap_ks_pin:
                            # force only a KS its owner's world can host; else the door stays shut
                            cap = self.ap_ks_cap(p, itemsToAssign + self.assignQueue, locationsToAssign)
                            held = sum(1 for it in itemsToAssign if it == tag("KS", p))
                            if held >= cap:
                                continue
                        itemsToAssign.append(self.assign(tag("KS", p)))
                        break
                    elif self.inventory[tag("MS", p)] < mapstoneCount[p]:
                        itemsToAssign.append(self.assign(tag("MS", p)))
                        break
                    elif (self.inventory[tag("HC", p)] - 2) * self.params_for(p).cell_freq < (self.total_locs() - locs) and self.itemPool[tag("HC", p)] > 0:
                        # -2: the 3 starting cells don't count, plus one for the next cell
                        itemsToAssign.append(self.assign(tag("HC", p)))
                        break
                    elif self.inventory[tag("EC", p)] * self.params_for(p).cell_freq < (self.total_locs() - locs) and self.itemPool[tag("EC", p)] > 0:
                        # no +1: the first EC is forced immediately
                        itemsToAssign.append(self.assign(tag("EC", p)))
                        break
                    elif self.itemPool.get(tag("RB28", p), 0) > 0 and self.itemPool[tag("RB28", p)] >= locs:
                        itemsToAssign.append(self.assign(tag("RB28", p)))
                        break
                else:  # no per-world forcing fired; place something random
                    # drain balance leftovers as the pool runs dry (each open finale takes one more)
                    if self.balanceListLeftovers and self.items(include_balanced=False) < 1 + open_finales:
                        itemsToAssign.append(self.balanceListLeftovers.pop(0))
                    else:
                        blocked = frozenset()
                        if ap_ks_pin:
                            blocked = frozenset(
                                p for p in self.multi_ps()
                                if sum(1 for it in itemsToAssign if it == tag("KS", p)) >=
                                self.ap_ks_cap(p, itemsToAssign + self.assignQueue, locationsToAssign))
                        itemsToAssign.append(self.assign_random(locs, ks_blocked=blocked,
                                                                opening_hostless=self.anti_bk_hostless(itemsToAssign, locationsToAssign),
                                                                local_blocked=self.local_blocked(itemsToAssign, locationsToAssign)))

            # due items the round had no slot for wait for the next one
            self.early.extend(early_due)

            # prefer_path_difficulty places skills and events by location difficulty
            for item in list(itemsToAssign):
                if self.params_for(untag(item)[1]).path_diff == PathDifficulty.NORMAL:
                    continue
                if base_of(item) in self.skillsOutput or base_of(item) in self.eventsOutput:
                    self.preferred_difficulty_assign(item, locationsToAssign)
                    itemsToAssign.remove(item)

            self.random.shuffle(itemsToAssign)
            if ap_ks_pin and not self.ap_fix_ks_pairing(itemsToAssign, locationsToAssign):
                # a keystone has no accessible spot in its owner's world
                if depth > max(self.seed_count * self.seed_count, 1):
                    return
                return self.placeItems(depth + 1, worried)
            self.anti_bk_localize(itemsToAssign, locationsToAssign)
            self.place_local(itemsToAssign, locationsToAssign)
            for i in range(0, len(locationsToAssign)):
                self.assign_to_location(itemsToAssign[i], locationsToAssign[i])

            self.spoiler.append((self.currentAreas, spoilerPath, self.spoilerGroup))

            # open affordable doors for the next round; KS before MS per world (order is pinned)
            for p in self.multi_ps():
                for key, queue, need in (("KS", self.doorQueue, keystoneCount),
                                         ("MS", self.mapQueue, mapstoneCount)):
                    if self.inventory[tag(key, p)] < need[p]:
                        continue
                    for area in queue[p].keys():
                        conn = queue[p][area]
                        if conn.target not in self.areasReached:
                            difficulty = conn.cost()[2]
                            self.seedDifficulty += difficulty * difficulty
                        self.reach_area(conn.target)
                        if conn.target in self.areasRemaining:
                            self.areasRemaining.remove(conn.target)
                        self.areas[area].remove_connection(conn)

            locationsToAssign = []
            self.spoilerGroup = defaultdict(list)
            self.currentAreas = []

            self.doorQueue = defaultdict(OrderedDict)
            self.mapQueue = defaultdict(OrderedDict)
            spoilerPath = []

        # the last round can open a forced spot's area after the loop stops looking
        while len(self.forcedAssignments) > len(self.forceAssignedLocs):
            opened = self.open_free_connections()[0]
            for area, connection in self.connectionQueue:
                self.areas[area].remove_connection(connection)
            self.connectionQueue = []
            if not (self.get_all_accessible_locations()[1] or opened):
                break
        for p, loc in sorted(set(self.forcedAssignments) - self.forceAssignedLocs):
            world = "World %s: " % p if self.seed_count > 1 else ""
            # partition, not base_of: most forced values carry no owner tag
            item = self.forcedAssignments[(p, loc)].partition("|")[0]
            spot = all_locations[loc].to_string() if loc in all_locations else loc
            self.gen_warnings["%s%s was left out: its spot (%s) never opened" % (world, item, spot)] = "warning"

        # a relic's spot is no location of the fill's, so the fill can end without a way to it
        if not self.relics_in_reach():
            return

        if self.params.balanced:
            for (_, loc, assignment, _) in self.balanceList:
                self.seeds_text[loc.player] += assignment

        # each world's final escape takes one more item, never onto the balance list
        balanced = self.params.balanced
        self.params.balanced = False
        try:
            for p in self.multi_ps():
                # outside the fill loop, so its fass lands here or nowhere
                finale = Location(-240, 512, 'FinalEscape', 'EVWarmth', 0, 'Horu', p)
                if p in forced_finales:
                    self.force_assign(self.forcedAssignments[(p, FINALE_LOC)], finale)
                    continue
                for item in self.itemPool:
                    if self.itemPool[item] > 0:
                        if ap_ks_pin and base_of(item) == "KS" and untag(item)[1] != p:
                            continue  # AP mode: keystones stay in their owner's world
                        if item == self.escape_keys.get(p) and not self.inventory[item]:
                            return  # the only key to the escape can't be on it: start over
                        # decrement, or every finale takes a copy of the same item
                        self.itemPool[item] -= 1
                        self.assign_to_location(item, Location(-240, 512, 'FinalEscape', 'EVWarmth', 0, 'Horu', p))
                        break
                else:  # the pool is empty
                    if len(self.balanceListLeftovers) > 0:
                        item = self.balanceListLeftovers.pop(0)
                        log.info("Empty item pool: placing %s from balanceListLeftovers onto warmth returned.", item)
                        self.assign_to_location(item, Location(-240, 512, 'FinalEscape', 'EVWarmth', 0, 'Horu', p))
                    else:
                        log.warning("%s: No item found for warmth returned! Placing EXP", self.params_for(p).flag_line())
                        self.assign_to_location(tag("EX*", p), Location(-240, 512, 'FinalEscape', 'EVWarmth', 0, 'Horu', p))
        finally:
            self.params.balanced = balanced

        if ap_ks_pin:
            stranded = {k: v for k, v in self.itemPool.items() if v > 0 and base_of(k) == "KS"}
            if stranded:
                # dropping a KS would break the per-world 40-keystone count; regenerate
                log.info("AP mode: keystones stranded after finale placement (%s), retrying", stranded)
                return

        for p in self.multi_ps():
            self.random.shuffle(self.event_lists[p])
            for event in self.event_lists[p]:
                self.seeds_text[p] += event

        if len(self.balanceListLeftovers) > 0:
            log.warning("%s: Balance list was not empty! %s", self.params.flag_line(), self.balanceListLeftovers)

        if len(self.spoilerGroup):
            self.spoiler.append((self.currentAreas, spoilerPath, self.spoilerGroup))

        spoilerStr = self.form_spoiler()
        # one header per world, collapsed to one line when every world agrees
        headers = [self.params_for(p).flag_line(self.verbose_paths) for p in self.multi_ps()]
        if len(set(headers)) > 1:
            headers = ["World %s: %s" % (p, line) for p, line in zip(self.multi_ps(), headers)]
        else:
            headers = headers[:1]
        spoilerStr = "\n".join(headers) + "\n" + "Difficulty Rating: " + str(self.seedDifficulty // self.seed_count) + "\n" + spoilerStr

        if self.params.do_loc_analysis:
            self.params.locationAnalysis = self.params.locationAnalysisCopy

        return spoilerStr

    def get_multi_items(self, multi_item):
        multi_items = []
        for (code, id) in decompose_multi_value(multi_item[2:]):
            item = code + id
            if item[0:2] in ["AC", "EC", "KS", "MS", "HC"]:
                item = item[0:2]
            multi_items.append(self.codeToName.get(item, item))
        return multi_items

    def form_spoiler(self):
        def pad(instance):
          name, _, loc = instance.partition("!PDPLC!-")
          return name + (2+self.padding - len(name))*" " + loc
        i = 0
        # a spawn preplacement adds a group; preplaced keys are (world, loc)
        groupDepth = -1 if any(loc == 2 for _, loc in self.preplaced) else 0
        spoilerStr = ""

        while i < len(self.spoiler):
            sets_forced = 1 if self.spoiler[i][1] else 0
            groupDepth += 1
            self.currentAreas = self.spoiler[i][0]
            spoilerPath = self.spoiler[i][1]
            self.spoilerGroup = self.spoiler[i][2]
            while i + 1 < len(self.spoiler) and len(self.spoiler[i + 1][0]) == 0:
                spoilerPath += self.spoiler[i + 1][1]
                sets_forced += 1 if self.spoiler[i + 1][1] else 0
                for item in self.spoiler[i + 1][2]:
                    self.spoilerGroup[item] += self.spoiler[i + 1][2][item]
                i += 1
            i += 1
            currentGroupSpoiler = ""

            if spoilerPath:
                shown_path = [display_name(r, self.solo()) for r in spoilerPath]
                currentGroupSpoiler += ("    " + str(sets_forced) + " forced pickup set" + ("" if sets_forced == 1 else "s") + ": " + str(shown_path) + "\n")
            for skill in self.skillsOutput:
                code = self.skillsOutput[skill]
                if code in self.spoilerGroup:
                    for instance in self.spoilerGroup[code]:
                        currentGroupSpoiler += "    " + pad(instance)
                    if skill in self.seedDifficultyMap:
                        self.seedDifficulty += groupDepth * self.seedDifficultyMap[skill]

            for event in self.eventsOutput:
                code = self.eventsOutput[event]
                if code in self.spoilerGroup:
                    for instance in self.spoilerGroup[code]:
                        currentGroupSpoiler += "    " + pad(instance)

            for key in self.spoilerGroup:
                if key[:2] == "TP":
                    for instance in self.spoilerGroup[key]:
                        currentGroupSpoiler += "    " + pad(instance)

            for warp_id in self.warps.keys():
                if warp_id in self.spoilerGroup:
                    for instance in self.spoilerGroup[warp_id]:
                        currentGroupSpoiler += "    " + pad(instance)

            for pickup_type in ["RB", "MS", "KS", "HC", "EC", "AC", "EX"]:
                for key in self.spoilerGroup:
                    if key[:2] == pickup_type:
                        if key in ["RB17", "RB19", "RB21"]:
                            continue # shards are RB17/19/21, they've already been printed above
                        for instance in self.spoilerGroup[key]:
                            currentGroupSpoiler += "    " + pad(instance)
            self.currentAreas.sort()

            shown_areas = [display_name(a, self.solo()) for a in self.currentAreas]
            spoilerStr += str(groupDepth) + ": " + str(shown_areas) + " {\n"

            spoilerStr += currentGroupSpoiler

            spoilerStr += "}\n"

        if self.relicSpoiler:
            spoilerStr += "Relics: {\n"

            relics = []
            relic_padding = 0
            for item, instance in self.relicSpoiler:
                _, _, loc = instance.partition("!PDPLC!-")
                relic_name = item.partition("\\n")[0][3:-1]
                relics.append((relic_name, loc))
                relic_padding = max(relic_padding, len(relic_name))

            for relic, loc in relics:
                spoilerStr += "    " + relic + (2 + relic_padding - len(relic))*" " + loc

            spoilerStr += "}\n"

        spoilerStr += self.entrance_spoiler
        return spoilerStr
