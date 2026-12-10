from collections import defaultdict
import logging as log

from models import BingoCard, CORNERS, SYMMETRY_FAMILY, SYMMETRY_PAIRS, lines_by_index, touching

# here, not in web/: presets, the generator and the bingo routes all build it
def bingo_board_url(game, params, disc=None, team_max=None):
    url = "/bingo/board?game_id=%s&fromGen=1&seed=%s&bingoLines=%s" % (
        game.key.id(), params.seed, params.bingo_lines)
    # the create modal opens on these, so a board matches the seed it came from
    url += "&bingoGoal=%s&bingoSquares=%s&bingoDiff=%s" % (
        params.bingo_goal, params.bingo_squares, params.bingo_diff)
    if params.bingo_meta:
        url += "&bingoMeta=1"
    # a caller's disc wins even when it is an explicit off, so a reroll keeps it
    disc = params.bingo_disc if disc is None else disc
    if disc:
        url += "&disc=%s" % disc
    if team_max:
        url += "&teamMax=%s" % team_max
    return url


# A need is what a full inventory lacks when the squares tagged with it go out of reach.
# Blue is blue breakage: a charge flame or a grenade (charge dash never counts in standard logic).
NEED_ITEMS = {
    "Grenade": ("Grenade",), "Stomp": ("Stomp",), "Blue": ("ChargeFlame", "Grenade"),
    "Ginso": ("GinsoKey", "TPGinso"), "Forlorn": ("ForlornKey", "TPForlorn"), "Horu": ("HoruKey", "TPHoru"),
}
NEEDS = tuple(NEED_ITEMS)
# a need that is one way of meeting another carries it: a grenade square is a blue-breakage square
IMPLIES = {"Grenade": ("Blue",)}

def with_implied(needs):
    return set(needs) | {implied for need in needs for implied in IMPLIES.get(need, ())}

# most squares per board that may hinge on one need; an unlisted need (Blue) is unlimited
NEEDS_BUDGET = {
    "easy":   {need: 2 for need in NEEDS if need != "Blue"},
    "normal": {need: 2 for need in NEEDS if need != "Blue"},
    "hard":   {need: 4 for need in NEEDS if need != "Blue"},
}
# nothing in a dungeon is reachable without it
ZONE_NEEDS = {"Ginso": "Ginso", "Forlorn": "Forlorn", "Horu": "Horu"}
# Pickups a zone keeps without a need, map altars excluded, where a roll can exceed it.
# Standard logic, pinned by test/bingoneeds_test.py.
ZONE_CAPS = {
    "Blackroot": {"Grenade": 15, "Blue": 14},
    "Forlorn":   {"Stomp": 9, "Blue": 8},
    "Ginso":     {"Blue": 21},
    "Glades":    {"Grenade": 25, "Blue": 25},
    "Grotto":    {"Blue": 28},
    "Grove":     {"Grenade": 25, "Blue": 19},
    "Horu":      {"Stomp": 16},
    "Misty":     {"Grenade": 15, "Blue": 14},
    "Sorrow":    {"Grenade": 25, "Blue": 23},
    "Swamp":     {"Grenade": 19, "Blue": 17},
    "Valley":    {"Grenade": 17, "Blue": 15},
}
# the same for vanilla cell, fragment and altar locations, by areas.ori item code;
# empty when no roll reaches what a need takes away
LOC_CAPS = {
    "HC": {},
    "EC": {},
    "AC": {"Grenade": 26, "Blue": 26},
    "MS": {"Horu": 8},
    "MapStone": {"Forlorn": 8, "Horu": 8},
}
EVENT_NEEDS = {"Clean Water": ["Ginso"], "Wind Restored": ["Forlorn"], "Warmth Returned": ["Horu"]}
# kind-zone pairs whose only specimens sit behind something; dungeon zones tag themselves
DEFEAT_NEEDS = {"Spitters-Blackroot": ["Grenade"]}


class BingoGoal(object):
    max_repeats = 1
    tags = []
    needs = frozenset()
    def card(self, needs = (), **fields):
        """A BingoCard stamped with the needs the board budget charges it for."""
        card = BingoCard(**fields)
        card.needs = with_implied(set(self.needs) | set(needs))
        return card

class BoolGoal(BingoGoal):
    goalType = "bool"
    def __init__(self, name, disp_name = None, help_lines = [], tags = [], needs = ()):
        self.name = name
        self.disp_name = disp_name or self.name
        self.help_lines = help_lines
        self.tags = set(tags)
        self.needs = frozenset(needs)

    def to_card(self, rand, banned = {}):
        return self.card(
            name = self.name,
            disp_name = self.disp_name,
            help_lines = [str(l) for l in self.help_lines],
            goal_type = "bool",
            early = "early" in self.tags,
            meta = "meta" in self.tags
        )

class IntGoal(BingoGoal):
    goalType = "int"
    def __init__(self, name, disp_name, help_lines, range_func, early_max = None, tags = [], needs = (), caps = None):
        self.name = name
        self.disp_name = disp_name
        self.help_lines = help_lines
        self.range_func = range_func
        self.early_max = early_max
        self.tags = set(tags)
        self.needs = frozenset(needs)
        # caps: the most of these there are without a need
        self.caps = dict(caps or {})
        if early_max and self.range_func.min < early_max:
            self.tags.add("early")


    def to_card(self, rand, banned = {}):
        t = self.range_func()
        return self.card(
            needs = [need for need, cap in self.caps.items() if t > cap],
            name = self.name,
            disp_name = self.disp_name,
            help_lines = self.help_lines[:],
            goal_type = "int",
            target = t,
            early = t <= self.early_max if self.early_max else False,
        )

class GoalGroup(BingoGoal):
    def __init__(self, name, goals, methods, name_func, help_lines = [],  max_repeats = 1, tags = [], needs = ()):
        self.name = name
        self.methods = methods
        self.name_func = name_func
        self.help_lines = help_lines
        self.max_repeats = max_repeats
        self.goals = goals
        self.tags = set(tags)
        self.needs = frozenset(needs)

    def to_card(self, rand, banned = {}):
        card = self.card(
            name = self.name,
            goal_type = "multi",
            meta = "meta" in self.tags
        )
        hls = self.help_lines[:]

        card.goal_method, countFunc = rand.choice([(m, c) for m, c in self.methods if m not in banned["methods"]])
        count = countFunc()
        if card.goal_method.startswith("count"):
            card.disp_name = self.name_func("", count > 1)
            if "always_list_subgoals" in self.tags:
                for subgoal in self.goals:
                    if subgoal.help_lines:
                        hls.append(subgoal.disp_name + ":" + subgoal.help_lines[0])
            card.help_lines = hls[:]
            card.target = count
            card.early = False
            # a count the untagged subgoals alone cannot fill is charged every need in the group
            if len([goal for goal in self.goals if not goal.needs]) < count:
                card.needs |= with_implied({need for goal in self.goals for need in goal.needs})
            return card
        banned_tags = set()
        if count == 1:
            banned_tags.add("no_singleton")
        if card.goal_method.startswith("or"):
            banned_tags.add("no_or")
        subgoals = [goal for goal in self.goals if goal.name not in banned["goals"] and not (banned_tags & goal.tags)]
        count = min(count, len(subgoals))
        if count == 0:
            return None
        join = ""
        subgoals = [subgoal.to_card(rand) for subgoal in rand.sample(subgoals, count)]
        if count == 1:
            card.early = subgoals[0].early
        elif card.goal_method.startswith("or"):
            join = "any"
            card.early = any([s.early for s in subgoals])
        elif card.goal_method.startswith("and"):
            join = "each"
            card.early = all([s.early for s in subgoals])
        
        card.disp_name = self.name_func(join, False)
        for subgoal in subgoals:
            card.needs |= subgoal.needs  # an any-of is charged every subgoal's needs
            sjson = subgoal.to_json([], True)
            card.subgoals.append(sjson)
            if sjson["help_lines"]:
                hls.append(sjson["disp_name"] + ": " + sjson["help_lines"][0])
        
        card.help_lines = hls[:]
        return card



def journey_key(frm, to):
    # must match BingoController.JourneyKey in the client
    return "%s-%s" % (frm, to)

# well ids, not zone names: Sorrow's well is valleyOfTheWind and Valley's is
# sorrowPass. Mirrors Randomizer.TeleportTable in the client.
SPAWN_TELEPORTERS = {
    "Glades": "sunkenGlades", "Grove": "spiritTree", "Swamp": "swamp",
    "Grotto": "moonGrotto", "Forlorn": "forlorn", "Valley": "sorrowPass",
    "Horu": "mountHoru", "Ginso": "ginsoTree", "Sorrow": "valleyOfTheWind",
    "Blackroot": "mangroveFalls",
}
# EnterArea subgoals you can spawn in
SPAWN_AREAS = {"Sorrow": "Sorrow Pass", "Forlorn": "Forlorn Ruins", "Horu": "Mount Horu", "Ginso": "Ginso Tree"}
FREE_SQUARE_TAGS = {"no_or", "no_singleton", "early"}
# the connected opening; spawning anywhere in it opens the same zones
SPAWN_CLUSTER = {"Glades", "Grove", "Grotto", "Blackroot", "Swamp"}
CLUSTER_ZONES = {"Glades", "Grove", "Grotto"}
# most of Swamp is out of reach from the Swamp well, so no spawn makes it early
NEVER_EARLY_ZONES = {"Swamp"}

def spawn_early_zones(spawn):
    """Pickup zones a spawn puts within early reach."""
    zones = {spawn} | (CLUSTER_ZONES if spawn in SPAWN_CLUSTER else set())
    if spawn == "Sorrow":
        zones |= {"Valley", "Misty"}
    return zones - NEVER_EARLY_ZONES

GROVE_WELL = "spiritTree"
SORROW_WELL = "valleyOfTheWind"
LOST_GROVE = "mangroveB"
LOST_GROVE_APPROACHES = {"mangroveFalls", "sunkenGlades", "moonGrotto", "swamp"}
DUNGEON_WELLS = {"mountHoru", "ginsoTree", "forlorn"}
# adjacent hops: a free square, so easy boards only
EASY_ONLY_JOURNEYS = [{"sunkenGlades", "mangroveFalls"}, {"sunkenGlades", "spiritTree"}, {"swamp", "moonGrotto"}]

def hard_only_journey(frm, to):
    """Journeys too tedious for a normal board, plus Grove, which may not be completable."""
    pair = {frm, to}
    return (frm == LOST_GROVE
            or (to == LOST_GROVE and frm not in LOST_GROVE_APPROACHES)
            or pair <= DUNGEON_WELLS
            or pair == {SORROW_WELL, "ginsoTree"}
            or GROVE_WELL in pair)

def journey_pairs(wells, easy = False, hard = False):
    """The ordered well pairs a board of this difficulty may draw from."""
    return [(frm, to) for frm in wells for to in wells
            if frm != to
            and (easy or {frm, to} not in EASY_ONLY_JOURNEYS)
            and (hard or not hard_only_journey(frm, to))]

class JourneyGoal(BingoGoal):
    """One card, one ordered pair of spirit wells. Picking (X, Y) bans every other
    journey out of X and the trip back."""
    goalType = "multi"
    def __init__(self, pairs, disp_names, max_repeats = 2, tags = ["journey"], well_needs = None):
        self.name = "Journey"
        self.pairs = pairs
        self.disp_names = disp_names
        self.max_repeats = max_repeats
        self.tags = set(tags)
        self.well_needs = well_needs or {}
        self.help_lines = [
            "Travel from the first spirit well to the second without touching any other spirit well or teleporting/warping.",
            "This goal will update to show that it's in-progress."
        ]

    def to_card(self, rand, banned = {}):
        banned_goals = banned.get("goals", [])
        avail = [pair for pair in self.pairs if journey_key(*pair) not in banned_goals]
        if not avail:
            return None
        frm, to = rand.choice(avail)
        banned_goals.extend([journey_key(f, t) for f, t in self.pairs if f == frm or (f, t) == (to, frm)])
        card = self.card(
            needs = set(self.well_needs.get(frm, ())) | set(self.well_needs.get(to, ())),
            name = self.name,
            disp_name = "Journey between spirit wells",
            help_lines = [str(l) for l in self.help_lines],
            goal_type = "multi",
            early = False
        )
        card.goal_method = "and"
        subgoal = BoolGoal(journey_key(frm, to),
                           disp_name = "%s → %s" % (self.disp_names[frm], self.disp_names[to])).to_card(rand)
        card.subgoals.append(subgoal.to_json([], True))
        return card

# Where each enemy kind shows up for the purposes of bingo tracking.
DEFEAT_ZONES = {
    "Slimes":   {"default": ["Blackroot",  "Misty", "Horu", "Glades", "Grove", "Grotto", "Valley", "Forlorn", "Sorrow", "Ginso", "Swamp"]},
    "Frogs":    {"default": ["Sorrow",  "Valley", "Misty", "Blackroot", "Grotto", "Grove", "Swamp", "Forlorn"], "hard": [ "Ginso"]},
    "Fronkeys": {"default": ["Glades",  "Misty", "Ginso", "Grove", "Blackroot", "Valley", "Grotto", "Sorrow"], "hard": [ "Horu"]},
    "Spiders":  {"default": ["Grove",  "Grotto", "Valley", "Ginso", "Sorrow", "Blackroot", "Forlorn" ], "hard": [ "Misty"]},
    "Spitters": {"default": ["Misty",  "Horu", "Swamp", "Ginso", "Blackroot", "Sorrow"], "hard": ["Forlorn"]},
    "Birds":    {"default": ["Sorrow",  "Valley", "Blackroot", "Misty", "Glades", "Grove"]},
    "Rhinos":   {"default": ["Swamp",  "Valley", "Grove", "Grotto", "Misty"]},
    "Fish":     {"default": ["Blackroot",  "Swamp", "Valley", "Glades", "Grove"], "hard": ["Horu"]},
    "Swarms":   {"default": ["Grove",  "Horu", "Swamp", "Grotto"], "hard": ["Blackroot", "Misty"]},
    "Elementals": {"default": ["Horu", "Grove"], "hard": ["Ginso"]},
}

DEFEAT_SINGULAR = {
    "Slimes": "Slime", "Spitters": "Spitter", "Frogs": "Frog", "Fronkeys": "Fronkey", "Spiders": "Spider",
    "Birds": "Bird", "Fish": "Fish", "Rhinos": "Rhino", "Swarms": "Swarm", "Elementals": "Elemental",
}

# what each kind is, first on a card that names it
DEFEAT_HELP = {
    "Slimes": "Slimes are the crawling enemies that cling to floors, walls, and ceilings, firing unbashable projectiles in sets of three.",
    "Spitters": "Spitters are the stationary worm-like enemies that emerge from holes to spit bashable projectiles at you.",
    "Frogs": "Frogs are the squat round amphibian enemies that fire bashable projectiles with a slow arc.",
    "Fronkeys": "Fronkeys are the jumping enemies that look like a weird cross between a frog and a monkey.",
    "Spiders": "Spiders hang in the air and shoot at you.",
    "Birds": "Birds are birds. (Kuro cannot be defeated by Ori, so whether or not she counts as a bird for the purposes of this card is unknowable.)",
    "Fish": "Fish are fish. They live in the water.",
    "Rhinos": "Rhinos are the grey charging enemies with an outer shell that must be broken before they can be damaged.",
    "Swarms": "Swarms are the large, blob-shaped, slow-moving enemies that split apart when hit.",
    "Elementals": "Elementals are the angry floating rocks that shoot bashable projectiles. (The red kind also fires lasers.)",
}

def a_kind(kind):
    singular = DEFEAT_SINGULAR[kind]
    return ("an " if singular[0] in "AEIOU" else "a ") + singular

def defeat_key(kind, zone):
    return "%s-%s" % (kind, zone)

# pairs a cluster spawn meets on its way out
EARLY_DEFEATS = {defeat_key(kind, zone) for zone, kinds in [
    ("Glades", ["Slimes", "Fronkeys", "Fish"]),
    ("Grove", ["Slimes", "Spiders", "Fronkeys"]),
    ("Grotto", ["Slimes", "Spiders", "Fronkeys"]),
    ("Blackroot", ["Slimes", "Spiders", "Fronkeys"]),
] for kind in kinds}

def defeat_zones(hard = False):
    """kind -> the zones a card may send you to at this difficulty."""
    out = {}
    for kind, spec in DEFEAT_ZONES.items():
        out[kind] = spec["default"] + (spec["hard"] if hard and "hard" in spec else [])
    return out

class DefeatGoal(BingoGoal):
    """"Defeat a Slime in each" of some zones, or by_zone "In Misty, defeat each" of some kinds; always "and".
    Both shapes share one name, so budget, repeat cap and banned pairs: no two squares on a kill."""
    goalType = "multi"
    def __init__(self, zones_by_kind, count_func, by_zone = False, max_repeats = 2, tags = ["defeat"], early = ()):
        self.name = "Defeat"
        self.zones_by_kind = zones_by_kind
        self.count_func = count_func
        self.by_zone = by_zone
        self.early = frozenset(early)
        self.max_repeats = max_repeats
        self.tags = set(tags)
        self.help_lines = [
            "A kill counts for the zone you are standing in, the one the stats page (alt+5 by default) shows.",
            "Most enemies come back a minute after you leave the area.",
        ]

    def to_card(self, rand, banned = {}):
        banned_goals = banned.get("goals", [])
        options = defaultdict(list)
        for kind, zones in self.zones_by_kind.items():
            for zone in zones:
                if defeat_key(kind, zone) not in banned_goals:
                    options[zone if self.by_zone else kind].append(kind if self.by_zone else zone)
        if not options:
            return None
        subject = rand.choice(sorted(options))
        picks = rand.sample(options[subject], min(self.count_func(), len(options[subject])))
        # the board lists the subgoals under it
        each = " each" if len(picks) > 1 else ""
        if self.by_zone:
            disp = "In %s, defeat%s" % (subject, each)
            subgoals = [(defeat_key(kind, subject), DEFEAT_SINGULAR[kind]) for kind in picks]
        else:
            disp = "Defeat %s in%s" % (a_kind(subject), each)
            subgoals = [(defeat_key(subject, zone), zone) for zone in picks]
        kinds = picks if self.by_zone else [subject]
        zones = [subject] if self.by_zone else picks
        needs = [ZONE_NEEDS[zone] for zone in zones if zone in ZONE_NEEDS]
        needs += [need for key, _ in subgoals for need in DEFEAT_NEEDS.get(key, ())]
        card = self.card(
            needs = needs,
            name = self.name,
            disp_name = disp,
            help_lines = [DEFEAT_HELP[kind] for kind in sorted(kinds)] + [str(l) for l in self.help_lines],
            goal_type = "multi",
            early = all(key in self.early for key, _ in subgoals)
        )
        card.goal_method = "and"
        for key, label in subgoals:
            card.subgoals.append(BoolGoal(key, disp_name = label).to_card(rand).to_json([], True))
        return card

BREADTH_ZONES = ["Glades", "Grove", "Grotto", "Blackroot", "Swamp", "Ginso", "Valley", "Misty", "Forlorn", "Sorrow", "Horu"]

class BreadthGoal(BingoGoal):
    """"Collect P pickups in Z different zones": a count over the zone pickup counters, each done at P."""
    goalType = "multi"
    def __init__(self, each_func, zones_func):
        self.name = "Breadth"
        self.each_func = each_func
        self.zones_func = zones_func
        self.tags = set()
        self.help_lines = [
            "Progress towards this goal by collecting at least the target number of pickups in different zones.",
            "(Mapstone turn-ins are not in any zone.)",
        ]

    def to_card(self, rand, banned = {}):
        each, zones = self.each_func(), self.zones_func()
        if each <= 2:
            # few pickups in few zones is a square the seed completes for you
            zones = max(zones, 7)
        free = len([zone for zone in BREADTH_ZONES if zone not in ZONE_NEEDS])
        card = self.card(
            needs = set(ZONE_NEEDS.values()) if zones > free else (),
            name = self.name,
            disp_name = "Collect a pickup in %s different zones" % zones if each == 1 else "Collect %s pickups in %s different zones" % (each, zones),
            help_lines = self.help_lines[:],
            goal_type = "multi",
            target = zones,
            early = False
        )
        card.goal_method = "count"
        for zone in BREADTH_ZONES:
            sub = IntGoal("PickupsIn%s" % zone, zone, [], lambda: each).to_card(rand)
            card.subgoals.append(sub.to_json([], True))
        return card

# the client's counter, the area, its areas.ori locations, the needs of the hardest of them, and what the help says counts
CLEAR_OUT_AREAS = [
    ("ClearDeathGauntlet", "Death Gauntlet",
     ("DeathGauntletExp", "DeathGauntletEnergyCell", "DeathGauntletStompSwim", "DeathGauntletSwimEnergyDoor",
      "DeathGauntletRoofHealthCell", "DeathGauntletRoofPlant"), ("Blue",),
     "Death Gauntlet is the energy-door-gated area that connects Sunken Glades directly to Moon Grotto. It contains 6 pickups: 2 exp orbs, one EC, one AC, one HC, and one plant."),
    ("ClearSpiderLake", "Spider Lake",
     ("GroveSpiderWaterSwim", "GroveAboveSpiderWaterExp", "GroveAboveSpiderWaterHealthCell", "GroveAboveSpiderWaterEnergyCell"),
     ("Grenade",),
     "Spider Lake is the water area with 5 vertical posts and 2 spiders that sits below Horu Fields on the map. It contains 4 pickups: an exp orb in the water, another in the left shaft, and then an HC and EC in the right shaft."),
    ("ClearOuterSwamp", "Outer Swamp",
     ("OuterSwampAbilityCell", "OuterSwampStompExp", "OuterSwampHealthCell", "OuterSwampMortarPlant", "OuterSwampGrenadeExp",
      "OuterSwampMortarAbilityCell"), ("Grenade",),
     "Two ability cells, two Exp orbs, the health cell and the plant. The pickups at the Swamp entrance are not part of it."),
    ("ClearInnerSwamp", "Inner Swamp",
     ("InnerSwampDrainExp", "InnerSwampHiddenSwimExp", "InnerSwampSwimLeftKeystone", "InnerSwampSwimRightKeystone",
      "InnerSwampSwimMapstone", "InnerSwampStompExp", "InnerSwampEnergyCell"), ("Stomp",),
     "Three Exp orbs, two keystones, the mapstone and the energy cell."),
]
# too rough for anything but a hard board
CLEAR_OUT_HARD = {"ClearInnerSwamp"}

class ClearOutGoal(BingoGoal):
    """"Clear out <area>": every pickup in one named corner of the map, counted by the client."""
    goalType = "int"
    def __init__(self, areas):
        self.name = "ClearOut"
        self.areas = areas
        self.tags = set()

    def to_card(self, rand, banned = {}):
        name, area, locs, needs, what = rand.choice(self.areas)
        return self.card(
            needs = needs,
            name = name,
            disp_name = "Clear out %s" % area,
            help_lines = ["Collect every pickup in the specified area.", what],
            goal_type = "int",
            target = len(locs),
            early = False
        )

def namef(verb, noun = None, plural_form = None):
    """A list goal's heading: join is "any" or "each" of its subgoals, or "" for one or a count."""
    if noun and not plural_form:
        plural_form = noun + "s"
    def name(join, plural):
        if join:
            return "%s %s %s" % (verb, join, noun or "of")
        if not noun:
            return verb
        return "%s %s" % (verb, plural_form if plural else noun)
    return name

def roll_func(rand, easy, hard):
    """The r() a difficulty's ranges are rolled through."""
    def r(easy_params, params, hard_params, scalar=1, flat=False):
        low, high = easy_params if easy else (hard_params if hard else params)
        func = (lambda: rand.randint(low, high)*scalar) if flat else (lambda: int(round(rand.triangular(low, high, (low+high) * 3.0 / 5.0)))*scalar)
        func.min = low
        func.max = high
        return func
    return r

class BingoGenerator(object):
    @staticmethod
    def goal_pool(rand, rando = False, difficulty = "normal", open_world = True, meta = False, lockout = False, keysanity = False, spawn = "Glades", enemy_rando = False):
        """Every goal a board with these settings may draw from."""
        easy = difficulty == "easy"
        hard = difficulty == "hard"
        r = roll_func(rand, easy, hard)

        early_zones = spawn_early_zones(spawn)
        early_frac = 0.15 if easy else (0.4 if hard else 0.25)
        cluster_early = ["early"] if spawn in SPAWN_CLUSTER else []

        def zone_pickups(zone, easy_range, params_range, hard_range):
            rf = r(easy_range, params_range, hard_range)
            # a Glades spawn opens most of Glades
            frac = 0.75 if zone == spawn == "Glades" else early_frac
            return IntGoal(
                name = "PickupsIn%s" % zone,
                disp_name = "Collect pickups in %s" % zone,
                help_lines = ["You can use the stats feature (alt+5 by default) to see your pickup counts by zone.", "Mapstone turn-ins are not in any zone."],
                range_func = rf,
                # a slice of the roll range counts as early where spawn opens the zone up
                early_max = max(rf.min + 1, int(round(rf.min + frac * (rf.max - rf.min)))) if zone in early_zones else None,
                tags = ["pickups_in_zone"],
                needs = [ZONE_NEEDS[zone]] if zone in ZONE_NEEDS else [],
                caps = ZONE_CAPS.get(zone),
            )

        tpGoals = [
            BoolGoal(name = "sunkenGlades", disp_name = "Sunken Glades", tags = [ "early" ]),
            BoolGoal(name = "moonGrotto", disp_name = "Moon Grotto", tags = [ "early" ]),
            BoolGoal(name = "mangroveFalls", disp_name = "Blackroot Burrows", tags = [ "early" ]),
            BoolGoal(name = "valleyOfTheWind", disp_name = "Sorrow Pass"),
            BoolGoal(name = "sorrowPass", disp_name = "Valley of the Wind"),
            BoolGoal(name = "spiritTree", disp_name = "Hollow Grove", tags = [ "early" ]),
            BoolGoal(name = "mangroveB", disp_name = "Lost Grove", needs = ["Grenade"]),
            BoolGoal(name = "horuFields", disp_name = "Horu Fields", needs = ["Stomp"]),
            BoolGoal(name = "ginsoTree", disp_name = "Ginso Tree", needs = ["Ginso"]),
            BoolGoal(name = "forlorn", disp_name = "Forlorn Ruins", needs = ["Forlorn"]),
            BoolGoal(name = "mountHoru", disp_name = "Mount Horu", needs = ["Horu"]),
        ]
        if rando:
            tpGoals += [
                BoolGoal(name = "swamp", disp_name = "Thornfelt Swamp", tags = [ "early" ]),
            ]
        areaGoals = [
            BoolGoal("Lost Grove", help_lines = ["The upper boundary is the grenade door after the fight room, where the music changes"]),
            BoolGoal("Misty Woods", help_lines = ["The first green frog is far enough"]),
            BoolGoal("Sorrow Pass", help_lines = ["The lower boundary is where the always-on wind begins"]),
            BoolGoal("Forlorn Ruins", help_lines = ["Requires the Gumon Seal or Forlorn TP. The Forlorn approach is in Valley, not Forlorn"], needs = ["Forlorn"]),
            BoolGoal("Mount Horu", help_lines = ["Requires the Sunstone or Horu TP. Horu Fields is in Grove, not Horu"], needs = ["Horu"]),
            BoolGoal("Ginso Tree", help_lines = ["Requires the Water Vein or Ginso TP"], tags = ["no_singleton"], needs = ["Ginso"])
        ]
        # spawn hands you its own well and area, so neither can carry a card alone
        free_squares = {SPAWN_TELEPORTERS.get(spawn), SPAWN_AREAS.get(spawn)}
        for goal in tpGoals + areaGoals:
            if goal.name in free_squares:
                goal.tags |= FREE_SQUARE_TAGS
        # journeys are drawn from whatever wells this seed actually has
        tp_disp = {goal.name: goal.disp_name for goal in tpGoals}
        journeys = journey_pairs(tp_disp, easy, hard)
        goals = [
            BoolGoal(
                name = "DrainSwamp",
                disp_name = "Drain the Swamp",
                help_lines = ["Drain the pool in the area above and to the right of the Grotto Teleporter by breaking the blue barrier there."],
                needs = ["Blue"]
                ),
            BoolGoal(
                name = "DropSpiderSac",
                disp_name = "Drop the spidersack",
                help_lines = ["Break the sac hanging in the spider cave right of the Spirit Tree so that it falls."],
                tags = cluster_early,
                needs = ["Blue"]
                ),
            BoolGoal(
                name = "WilhelmScream",
                disp_name = "Make Wilhelm scream",
                help_lines = ["Throw Wilhelm (a green spitter on the top left cliff in the main Valley of the Wind room) off his cliff.", 
                        "Note: Wilhelm does not spawn unless you have the Sunstone."]
            ),
            IntGoal(
                name = "OpenKSDoors",
                disp_name = "Open keystone doors",
                help_lines = [
                    "Keystone doors by zone:", 
                    "Glades: 2 (Spirit Caverns Access, Spirit Tree Access)" if open_world else "Glades: 3 (First Door, Spirit Caverns Access, Spirit Tree Access)", 
                    "Grotto: 1 (Double Jump Access)", 
                    "Ginso: 2 (Bash Access, Ginso TP Access)",
                    "Swamp: 1 (Stomp Access)",
                    "Misty: 1 (Atsu's Torch Access)",
                    "Forlorn: 1 (Right Forlorn Access)",
                    "Sorrow: 3 (Questionable KS Door, Tumbleweed Door, Charge Jump Access)",
                ],
                range_func = r((2, 4), (4, 8), (7, 11)) if not open_world else r((1,3), (2,5), (7,11)),
                early_max = 3,
                # two of the doors are Ginso's and one is Forlorn's
                caps = {"Ginso": (11 if open_world else 12) - 2, "Forlorn": (11 if open_world else 12) - 1}
            ),
            IntGoal(
                name = "OpenEnergyDoors", 
                disp_name = "Open energy doors",
                help_lines = [
                    "Energy doors by zone: ",
                    "Grotto: 2 (Glide Vault, Redirect Puzzle)",
                    "Glades: 3 (Gladezer, Death Gauntlet, Death Gauntlet Water)",
                    "Grove: 1 (Spidersack Energy Door)",
                    "Sorrow: 1 (Questionable Energy Door)"
                ],
                range_func  = r((2, 4), (3, 6), (4, 7)),
            ),
            IntGoal(
                name = "BreakFloors",
                disp_name = "Break floors or ceilings",
                help_lines = ["A floor or ceiling is a horizontal barrier that can be broken with a skill or enemy attack.",
                             "Almost half of the game's horizontal barriers are in either Sorrow or Swamp"],
                range_func = r((4, 10), (8, 24), (20, 42))                
            ),
            IntGoal(
                name = "BreakWalls",
                disp_name = "Break walls",
                help_lines = ["A wall is a vertical barrier that can be broken with a skill."],
                range_func = r((4, 10), (8, 20), (16, 28)),
                # 16 of the 30 walls the client counts break without blue breakage
                caps = {"Blue": 16}
            ),
            IntGoal(
                name = "BreakPlants",
                disp_name = "Break plants",
                help_lines = ["Plants are the large blue bulbs that can only be broken with Charge Flame, Grenade, or Charge Dash"],
                range_func = r((3, 8), (6, 15), (12, 21)),
                early_max = 9,
                needs = ["Blue"]
            ),
            IntGoal(
                name = "TotalPickups",
                disp_name = "Collect pickups",
                help_lines = ["This includes petrified plants, mapstone turnins, world events, and horu rooms."],
                range_func = (r((40, 80), (60, 140), (100, 180)) if rando else r((30, 60), (40, 120), (100, 140)))
            ),
            IntGoal(
                name = "UnderwaterPickups",
                disp_name = "Collect underwater pickups",
                help_lines = ["Pickups are considered underwater if they are submerged or in an area only reachable by swimming."],
                range_func = r((2, 6), (4, 10), (8, 16)),
                early_max = 5
            ),
            IntGoal(
                name = "LightLanterns",
                disp_name = "Light lanterns",
                help_lines = ["The lanterns in the pre-dash area of Blackroot Burrows do not count."],
                range_func = r((4, 6), (4, 10), (8, 14))
            ), 
            IntGoal(
                name = "SpendPoints",
                disp_name = "Spend ability points",
                help_lines = ["What you spend them on is up to you."],
                range_func = r((12, 15), (15, 30), (25, 35))
            ),
            IntGoal(
                name = "GainExperience",
                disp_name = "Gain spirit light",
                help_lines = ["bonus experience gained from Spirit Light Efficiency counts."],
                range_func = r((12, 20), (14, 28), (20, 40), scalar = 250)
            ),
            IntGoal(
                name = "KillEnemies",
                disp_name = "Defeat enemies",
                help_lines = ["Large swarms count as 3 enemies (the initial swarm and the first split)"],
                range_func = r((25, 75), (50, 125), (75, 175))                
            ),
            zone_pickups("Glades",     (8, 15),  (10, 22), (16, 27)),
            zone_pickups("Grove",      (7, 14),  (10, 19), (16, 26)),
            zone_pickups("Grotto",     (8, 16),  (12, 28), (20, 33)),
            zone_pickups("Blackroot",  (4, 10),  (7, 15),  (10, 19)),
            zone_pickups("Swamp",      (4, 10),  (7, 16),  (11, 20)),
            zone_pickups("Ginso",      (6, 12),  (8, 18),  (12, 22)),
            zone_pickups("Valley",     (4, 9),   (7, 14),  (11, 18)),
            zone_pickups("Misty",      (4, 8),   (6, 13),  (10, 16)),
            zone_pickups("Forlorn",    (3, 6),   (5, 9),   (8, 10)),
            zone_pickups("Sorrow",     (7, 14),  (8, 19),  (16, 26)),
            zone_pickups("Horu",       (4, 10),  (7, 15),  (10, 19)),
            BreadthGoal(r((1, 3), (2, 5), (4, 8), flat=True), r((6, 8), (7, 10), (9, 11), flat=True)),
            ClearOutGoal([area for area in CLEAR_OUT_AREAS if hard or area[0] not in CLEAR_OUT_HARD]),
            GoalGroup(
                name = "CompleteHoruRoom", 
                name_func = namef("Complete", "Horu room"),
                help_lines = ["A room is completed when the 'lava drain' animation plays"],
                goals = [
                    BoolGoal("L1", help_lines = ["Laser/Platform puzzle. Requires Stomp"], needs = ["Stomp"]),
                    BoolGoal("L2", help_lines = ["Spinning Laser Block Push. Requires Stomp"], needs = ["Stomp"]),
                    BoolGoal("L3", help_lines = ["Dangerous Path"]),
                    BoolGoal("L4", help_lines = ["Lava Escape/Spinning Laser. Requires Stomp"], needs = ["Stomp"]),
                    BoolGoal("R1", help_lines = ["Spiked Elevators"]),
                    BoolGoal("R2", help_lines = ["Kill Elementals. Requires Stomp"], needs = ["Stomp"]),
                    BoolGoal("R3", help_lines = ["Elevator of Death"]),
                    BoolGoal("R4", help_lines = ["Laser Tumbleweed Puzzle"]),
                ],
                methods = [
                    ("or", r((2, 3), (1, 3), (1, 1), flat=True)), 
                    ("and", r((1, 2), (1, 3), (2, 4), flat=True)), 
                    ("count", r((1, 3), (2, 4), (3, 7), flat=True))
                ],
                needs = ["Horu"]
                ),
            GoalGroup(
                name = "ActivateTeleporter", 
                name_func = namef("Activate", "spirit well"),
                help_lines = ["Activate spirit wells by standing on them or unlocking them via pickup"],
                goals = tpGoals, # defined above for reasons
                methods = [
                        ("or", r((1,2), (1,2), (1,1), flat=True)), 
                        ("and", r((1, 2), (2, 3), (3, 4), flat=True)), 
                        ("count", r((4, 7), (5, 9), (8, 11), flat=True))
                    ],
                max_repeats = 2
                ),
            JourneyGoal(journeys, tp_disp, well_needs = {goal.name: goal.needs for goal in tpGoals}),
            DefeatGoal(defeat_zones(hard), r((1, 3), (2, 4), (3, 5), flat=True), early = EARLY_DEFEATS if cluster_early else ()),
            DefeatGoal(defeat_zones(hard), r((1, 2), (2, 4), (3, 5), flat=True), by_zone = True, early = EARLY_DEFEATS if cluster_early else ()),
            GoalGroup(
                name = "EnterArea",
                name_func = namef("Enter", "area"),
                help_lines = ["Enter these areas (either manually or by teleporting into them)"],
                goals = areaGoals, # defined above for reasons
                methods = [
                    ("or", r((2, 3), (2, 2), (1, 1), flat=True)), 
                    ("and", r((1, 1), (1, 2), (2, 3), flat=True))
                ],
                max_repeats = 2
                ),
            GoalGroup(
                name = "GetItemAtLoc", 
                name_func = namef("Get", "pickup"),
                help_lines = ["Collect the pickups in these locations"],
                goals = [
                    BoolGoal(name = "LostGroveLongSwim", disp_name = "Lost Grove Swim AC", help_lines = ["The ability cell behind the hidden underwater crushers in Lost Grove"], needs = ["Grenade"]),
                    BoolGoal(name = "ValleyEntryGrenadeLongSwim", disp_name = "Valley Long Swim", help_lines = ["The energy cell at the end of the grenade-locked swim in Valley entry"], needs = ["Grenade"]),
                    BoolGoal(name = "SpiderSacEnergyDoor", disp_name = "Spider Energy Door", help_lines = ["The ability cell behind the energy door in the spidersac area right of the Spirit Tree"], tags = cluster_early),
                    BoolGoal(name = "SorrowHealthCell", disp_name = "Sorrow HC", help_lines = ["The health cell in the room above the lowest keystone door in Sorrow"]),
                    BoolGoal(name = "SunstonePlant", disp_name = "Sunstone Plant", help_lines = ["The plant at the top of Sorrow"], needs = ["Blue"]),
                    BoolGoal(name = "GladesLaser", disp_name = "Gladzer EC", help_lines = ["The energy cell in the Glades Laser area, reachable via a hidden 4 energy door in Spirit Caverns"], tags = cluster_early),
                    BoolGoal(name = "LowerBlackrootLaserAbilityCell", disp_name = "BRB Right Laser AC", help_lines = ["The ability cell to the far right of the lower BRB area, past the very long laser"]),
                    BoolGoal(name = "MistyGrenade", disp_name = "Misty Grenade EX", help_lines = ["The grenade-locked Exp orb near the very end of Misty"], needs = ["Grenade"]),
                    BoolGoal(name = "LeftSorrowGrenade", disp_name = "Sorrow Grenade EX", help_lines = ["The grenade-locked Exp orb in the far left part of lower Sorrow"], needs = ["Grenade"]),
                    BoolGoal(name = "DoorWarpExp", disp_name = "Door Warp EX", help_lines = ["The hidden Exp orb in the bottom of Horu, across from the Final Escape access door"], needs = ["Horu"]),
                    BoolGoal(name = "HoruR3Plant", disp_name = "R3 Plant", help_lines = ["The plant behind the lava column in R3"], needs = ["Horu", "Blue"]),
                    BoolGoal(name = "RightForlornHealthCell", disp_name = "Right Forlorn HC", help_lines = ["The health cell in the stomp-locked area at the far right of Forlorn"], needs = ["Forlorn", "Stomp"]),
                    BoolGoal(name = "ForlornEscapePlant", disp_name = "Forlorn Escape Plant", help_lines = ["The plant in the Forlorn escape"], needs = ["Forlorn", "Blue"])
                ],
                methods = [
                    ("or", r((2, 3), (1, 2), (1, 1), flat=True)), 
                    ("and", r((1, 1), (2, 3), (2, 4), flat=True))
                ],
                max_repeats = 2
                ),
            GoalGroup(
                name = "VisitTree",
                name_func = namef("Visit", "tree"),
                help_lines = ["'Tree' refers to a location where a skill is gained in the base game (Kuro's feather counts as a tree). For consistency with the randomizer, Sein / Spirit Flame does not count as a tree."],
                goals = [BoolGoal(name, needs = ["Ginso"] if name == "Bash" else [], tags = cluster_early if name in ("Wall Jump", "Charge Flame", "Double Jump") else [])
                         for name in ["Wall Jump", "Charge Flame", "Double Jump", "Bash", "Stomp", "Glide", "Climb", "Charge Jump", "Grenade", "Dash"]],
                methods = [
                        ("or",    r((1, 3), (1, 2), (1, 1), flat=True)), 
                        ("and",   r((1, 2), (2, 3), (3, 4), flat=True)), 
                        ("count", r((4, 6), (4, 8), (7, 10), flat=True))
                    ],
                max_repeats = 2
                ),
            GoalGroup(
                name = "GetAbility", 
                name_func = namef("Level", "ability", plural_form = "abilities"),
                goals = [BoolGoal(name, help_lines = ["in the %s ability tree. requires %s ability points" % (color, cost)]) for name, cost, color in [("Ultra Defense", 19, "Blue"), ("Spirit Potency", 10, "Purple"), ("Ultra Stomp", 10, "Red")]],
                methods = [
                    ("or", r((2, 2), (1, 2), (1, 1), flat=True)), 
                    ("and", r((1, 1), (1, 2), (2, 3), flat=True))
                ],
                max_repeats = 1
                ),
            GoalGroup(
                name = "StompPeg", 
                name_func = namef("Stomp", "peg"),
                help_lines = ["Pegs must be fully stomped to count; Using a Fronkey to stomp a peg is permitted"],
                goals = [
                    BoolGoal(name = "BlackrootTeleporter", disp_name = "BRB/Grotto", help_lines = ["The peg to the right of the blackroot TP; opens the shortcut between Blackroot and Grotto"]),
                    BoolGoal(name = "SwampPostStomp", disp_name = "Stomp Miniboss", help_lines = ["The peg to the right of the stomp tree; opens door to the Swamp Rhino miniboss"]),
                    BoolGoal(name = "GroveMapstoneTree", disp_name = "Buttercell", help_lines = ["The peg hidden in the tree near the Grove mapstone; opens the door to the underwater AC below"]),
                    BoolGoal(name = "HoruFieldsTPAccess", disp_name = "Horu Fields TP", help_lines = ["The peg behind the wall in Horu Fields; opens the door to the Horu Fields TP"]),
                    BoolGoal(name = "L1", disp_name = "L1", help_lines = ["The peg in L1; drains the lava"], needs = ["Horu"]),
                    BoolGoal(name = "R2", disp_name = "R2", help_lines = ["The peg in R2; drains the lava"], needs = ["Horu"]),
                    BoolGoal(name = "L2", disp_name = "L2", help_lines = ["The peg in L2; activates the spinning laser"], needs = ["Horu"]),
                    BoolGoal(name = "L4Fire", disp_name = "L4 (Upper)", help_lines = ["The upper peg in L4; activates the lava chase"], needs = ["Horu"]),
                    BoolGoal(name = "L4Drain", disp_name = "L4 (Lower)", help_lines = ["The lower peg in L4; drains the lava"], needs = ["Horu"]),
                    BoolGoal(name = "SorrowLasersArea", disp_name = "Sorrow Laser Area", help_lines = ["The peg in the laser / tumbleweed puzzle room in the middle of Sorrow; blocks a laser"]),
                    BoolGoal(name = "SpiderLake", disp_name = "Spider Lake", help_lines = ["The center post in the Spider Lake area of Grove; opens the underwater path between Grove and Grotto"]),
                    BoolGoal(name = "GroveGrottoUpper", disp_name = "DG Roof (Upper)", help_lines = ["The upper peg in the room connecting the Spider Lake area of Grove to the passageway between Glades and Grotto (Death Gauntlet); blocks a laser."]),
                    BoolGoal(name = "GroveGrottoLower", disp_name = "DG Roof (Lower)", help_lines = ["The lower peg in the room connecting the Spider Lake area of Grove to the passageway between Glades and Grotto (Death Gauntlet); blocks a laser."]),
                    BoolGoal(name = "ForlornLaserPeg", disp_name = "Right Forlorn Access", help_lines = ["The peg in Forlorn, near the moving lasers; opens the door to the right Forlorn HC and plant."], needs = ["Forlorn"]),
                ],
                methods = [
                        ("or",    r((1, 3), (1, 2), (1, 1), flat=True)),
                        ("and",   r((1, 2), (2, 3), (3, 4), flat=True)),
                        ("count", r((3, 6), (4, 8), (6, 10), flat=True))
                    ],
                max_repeats = 2,
                needs = ["Stomp"]
            ),
            GoalGroup(
                name = "HuntEnemies",
                name_func = namef("Open", "purple door"),
                help_lines = ["Purple doors are opened by defeating nearby enemies. (R2 has 2 purple doors, but only the second one is counted.)"],
                goals = [
                    BoolGoal(name = "Misty Miniboss", help_lines = ["Kill the 2 jumping purple spitters at the end of Misty"]),
                    BoolGoal(name = "Lost Grove Fight Room", disp_name = "Lost Grove Access", help_lines = ["Kill the 2 birds and 2 slimes above the entrance to Lost Grove"], needs = ["Grenade"]),
                    BoolGoal(name = "Frog Toss", disp_name = "Lower BRB Frogs", help_lines = ["Kill 2 frogs on either side of the purple door across from the lower lasers."]),
                    BoolGoal(name = "R2", disp_name = "R2 (Upper)", help_lines = ["Kill 8 elementals in R2"], needs = ["Horu", "Stomp"]),
                    BoolGoal(name = "Grotto Miniboss", help_lines = ["Kill the jumping purple spitter in lower left Grotto that protects one of the 2 keystones normally used for the Double Jump tree"], tags = ["early"]),
                    BoolGoal(name = "Lower Ginso Miniboss", help_lines = ["Kill the purple spitter enemy below the Bash tree area in Ginso"], needs = ["Ginso"]),
                    BoolGoal(name = "Upper Ginso Miniboss", help_lines = ["Kill the elemental below the Ginso tree core"], needs = ["Ginso"]),
                    BoolGoal(name = "Swamp Rhino Miniboss", disp_name = "Stomp Area Rhino", help_lines = ["Kill the rhino miniboss past the Stomp tree in Swamp"], needs = ["Stomp"]),
                    BoolGoal(name = "Mount Horu Miniboss", disp_name = "Horu Final Miniboss",  help_lines = ["Kill the orange jumping spitter enemy that blocks access to the final escape in Horu"], needs = ["Horu"])
                ],
                methods = [
                        ("or",    r((1, 3), (1, 2), (1, 1), flat=True)),
                        ("and",   r((1, 2), (2, 3), (2, 4), flat=True)),
                        ("count", r((2, 4), (3, 6), (5, 9), flat=True))
                    ],
                max_repeats = 2,
                tags = ["always_list_subgoals"]
            ),
            GoalGroup(
                name = "CompleteEscape",
                name_func = namef("Escape", "dungeon"),
                goals = [
                    BoolGoal(name = "Forlorn Ruins", help_lines = ["Completed once you reach the plant at the end of the Forlorn escape"], needs = ["Forlorn"]),
                    BoolGoal(name = "Ginso Tree", help_lines = ["Completed once you recieve the pickup at vanilla clean water" if rando else "Completed once you recieve clean water"], needs = ["Ginso"]),
                    BoolGoal(name = "Mount Horu", help_lines = ["Escape from Kuro outside Mount Horu. (Finishing the Horu escape before completing your bingo objectives will put you back inside the dungeon to let you continue playing the seed.)"], needs = ["Horu"]),
                ],
                methods = [
                    ("or",    r((1, 3), (1, 2), (1, 1), flat=True)),
                    ("and",   r((1, 1), (1, 2), (2, 3), flat=True)),
                ]
            ),
            # Ginso's escape cannot be run twice, so a clean run of it would be missable
            GoalGroup(
                name = "CleanEscape",
                name_func = lambda join, plural: "Escape %s dungeon unharmed" % join if join else "Escape unharmed",
                help_lines = ["Complete the specified dungeon escape sequence(s) without taking damage."],
                goals = [
                    BoolGoal(name = "Forlorn Ruins", help_lines = ["You can always retry the Forlorn escape, even after completing it once."], needs = ["Forlorn"]),
                    BoolGoal(name = "Mount Horu", help_lines = ["Completing the Horu escape before completing your bingo objectives will put you back inside the dungeon to let you continue playing the seed."], needs = ["Horu"]),
                ],
                methods = [
                    ("or",    r((1, 2), (1, 2), (1, 1), flat=True)),
                    ("and",   r((1, 1), (1, 1), (1, 2), flat=True)),
                ]
            ),
            GoalGroup(
                name = "DieTo",
                name_func = namef("Die to"),
                help_lines = ["Rekindle when you respawn to avoid accidentally losing progress"],
                goals = [
                    BoolGoal(name = "Sunstone Lightning", help_lines = ["The Lightning that strikes if you go too far left or right at the very top of Sorrow Pass"]),
                    BoolGoal(name = "Lost Grove Laser", help_lines = ["The laser in the very bottom right room in Lost Grove"], needs = ["Grenade"]),
                    BoolGoal(name = "Forlorn Void", help_lines = ["The bottomless pit outside of Forlorn"]),
                    BoolGoal(name = "Stomp Rhino", help_lines = ["The Rhino miniboss past the Stomp tree in Swamp"], needs = ["Stomp"]),
                    BoolGoal(name = "Horu Fields Acid", help_lines = ["The yellowish liquid in the lower area of the main Horu Fields room"]),
                    BoolGoal(name = "Doorwarp Lava", help_lines = ["The lava at the very bottom of Horu"], needs = ["Horu"]),
                    BoolGoal(name = "Ginso Escape Fronkey", disp_name = "Ginso Escape Fronkey", help_lines = ["Any fronkey in the Ginso Escape (you can complete the escape and come back via the teleporter)"], needs = ["Ginso"]),
                    BoolGoal(name = "Blackroot Teleporter Crushers", disp_name = "BRB TP Crushers", help_lines = ["The crushers below the Blackroot Teleporter"], tags = cluster_early),
                    BoolGoal(name = "NoobSpikes", disp_name = "Sorrow Spike Maze", help_lines = ["The long spike maze room in upper sorrow with 2 keystones on each side"]),
                    BoolGoal(name= "Right Forlorn Laser", help_lines = ["The lasers above the HC and rightmost plant in Forlorn"], needs = ["Forlorn", "Stomp"]),
                    BoolGoal(name= "Misty Vertical Lasers", help_lines = ["The vertical lasers past the 3rd keystone in Misty"]),
                    BoolGoal(name = "Valley Map Baneling", help_lines = ["The baneling in the hallway below the Valley map altar"]),
                    BoolGoal(name = "R1 Door Baneling", help_lines = ["The baneling that guards R1 door at the top of the Horu hub"], needs = ["Horu"]),
                    BoolGoal(name = "Swamp Swim Crushers", help_lines = ["The crushing platforms in the Swamp swim section"]),
                    BoolGoal(name = "Grotto Vault Lasers", help_lines = ["The lasers in the Grotto 4-energy vault"], tags = cluster_early),
                    BoolGoal(name = "Spidersack Spikes", help_lines = ["The instant-death spikes below the Spider Sac in Grove"], tags = cluster_early),
                    BoolGoal(name = "Valley Floor Frogs", help_lines = ["The green frogs at the bottom of the giant room in Valley"])
                ],
                methods = [
                        ("or",    r((1, 2), (1, 2), (1, 1), flat=True)),
                        ("or_",   r((1, 2), (1, 2), (1, 1), flat=True)),
                        ("and",   r((1, 1), (1, 2), (2, 3), flat=True)),
                        ("and_",  r((1, 1), (1, 2), (2, 3), flat=True)),
                ],
                max_repeats = 2
            )
        ]
        if enemy_rando:
            # a seed's supply of each kind is random
            goals = [goal for goal in goals if not isinstance(goal, DefeatGoal)]
            # deaths to one particular enemy the roll may move (pinned ones stay)
            for group in goals:
                if isinstance(group, GoalGroup) and group.name == "DieTo":
                    group.goals = [g for g in group.goals if g.name not in ("Valley Map Baneling", "Valley Floor Frogs", "Ginso Escape Fronkey")]
        if not keysanity:
            goals.append(IntGoal(
                name = "UnspentKeystones",
                disp_name = "Keystones in inventory",
                help_lines = ["Keyduping is allowed, and you can spend your keys after completing this goal."],
                range_func = r((6, 10), (8, 20), (20, 30)),
                early_max = 9
            ))
        if rando:
            goals += [
                IntGoal(
                    name = "HealthCellLocs",
                    disp_name = "Get pickups from health cells",
                    help_lines = ["Collect pickups from this many vanilla health cell locations."],                    
                    range_func = r((4, 7), (4, 9), (8, 11)),
                    early_max = 7,
                    caps = LOC_CAPS["HC"]
                    ),
                IntGoal(
                    name = "EnergyCellLocs",
                    disp_name = "Get pickups from energy cells",
                    help_lines = ["Collect pickups from this many vanilla energy cell locations."],
                    range_func = r((4, 7), (4, 9), (8, 13)),
                    early_max = 6,
                    caps = LOC_CAPS["EC"]
                ),
                IntGoal(
                    name = "AbilityCellLocs",
                    disp_name = "Get pickups from ability cells",
                    help_lines = ["Collect pickups from this many vanilla ability cell locations."],
                    range_func = r((6, 10), (8, 21), (15, 30)),
                    caps = LOC_CAPS["AC"]
                ),
                IntGoal(
                    name = "MapstoneLocs",
                    disp_name = "Get pickups from mapstone fragments",
                    help_lines = ["Collect pickups from this many vanilla mapstone fragment locations.", "(Mapstone fragments are the small pickups tracked in the top left of the screen)"],
                    range_func = r((3, 5), (3, 7), (5, 9)),
                    early_max = 4,
                    caps = LOC_CAPS["MS"]
                ),
                GoalGroup(
                    name = "VanillaEventLocs",
                    name_func = namef("Visit", "event location"),
                    help_lines = ["The event locations are where the 3 dungeon keys and Clean Water, Wind Restored, and Warmth Returned are obtained in the base game.", 
                                 "Visiting an event location requires getting (and keeping) the pickup at that location."],
                    goals = [BoolGoal(name, needs = EVENT_NEEDS.get(name, []), tags = cluster_early if name == "Water Vein" else [])
                             for name in ["Water Vein", "Gumon Seal", "Sunstone", "Clean Water", "Wind Restored", "Warmth Returned"]],
                    methods = [
                        ("or",    r((1, 2), (1, 2), (1, 1))), 
                        ("and",   r((1, 1), (1, 2), (2, 3))), 
                    ],
                    max_repeats = 2
                    ),
                GoalGroup(
                    name = "TouchMapstone",
                    name_func = namef("Touch", "map altar"),
                    help_lines = ["To touch a map altar, have Sein enter the slot"],
                    goals = [
                        BoolGoal(name = "sunkenGlades", disp_name = "Glades", tags = ["early"]),
                        BoolGoal(name = "hollowGrove", disp_name = "Grove", tags = ["early"]),
                        BoolGoal(name = "moonGrotto", disp_name = "Grotto", tags = ["early"]),
                        BoolGoal(name = "mangrove", disp_name = "Blackroot", tags = ["early"]),
                        BoolGoal(name = "thornfeltSwamp", disp_name = "Swamp"),
                        BoolGoal(name = "valleyOfTheWind", disp_name = "Valley"),
                        BoolGoal(name = "forlornRuins", disp_name = "Forlorn", needs = ["Forlorn"]),
                        BoolGoal(name = "sorrowPass", disp_name = "Sorrow"),
                        BoolGoal(name = "mountHoru", disp_name = "Horu", needs = ["Horu"]),
                    ],
                methods = [
                        ("or",    r((1, 3), (1, 2), (1, 1), flat=True)), 
                        ("and",   r((1, 2), (2, 3), (3, 4), flat=True)), 
                        ("count", r((3, 6), (4, 8), (6, 9), flat=True))
                    ],
                max_repeats = 2
                )
            ]
        else:
            goals += [
                IntGoal( name = "CollectMapstones",
                    disp_name = "Collect mapstones",
                    help_lines = ["You do not need to turn them in."],
                    range_func = r((3, 5), (3, 7), (5, 9)),
                    caps = LOC_CAPS["MS"]
                ),
                IntGoal(name = "ActivateMaps",
                    disp_name = "Activate map altars",
                    help_lines = ["There are map altars in every zone besides Misty and Ginso"],
                    range_func = r((3, 5), (3, 7), (5, 9)),
                    caps = LOC_CAPS["MapStone"]
                ),
                IntGoal( name = "HealthCells",
                    disp_name = "Collect health cells",
                    help_lines = ["Any bonus health cells you spawn with will not count."],
                    range_func = r((4, 7), (4, 9), (8, 11)),
                    caps = LOC_CAPS["HC"]
                ),
                IntGoal( name = "EnergyCells",
                    disp_name = "Collect energy cells",
                    help_lines = ["Any bonus energy cells you spawn with will not count."],
                    range_func = r((4, 7), (4, 9), (8, 13)),
                    caps = LOC_CAPS["EC"]
                ),
                IntGoal( name = "AbilityCells",
                    disp_name = "Collect ability cells",
                    help_lines = ["Any bonus ability cells you spawn with will not count."],
                    range_func = r((6, 10), (8, 21), (15, 30)),
                    caps = LOC_CAPS["AC"]
                ),
                GoalGroup(
                    name = "GetEvent",
                    name_func = namef("Get", "event"),
                    help_lines = ["Remember that half the events require one of the other events as a pre-requisite"],
                    goals = [BoolGoal(name, needs = EVENT_NEEDS.get(name, [])) for name in ["Water Vein", "Gumon Seal", "Sunstone", "Clean Water", "Wind Restored", "Warmth Returned"]],
                    methods = [
                        ("or",    r((1, 3), (1, 2), (1, 1), flat=True)),
                        ("and",   r((1, 1), (1, 2), (2, 3), flat=True)),
                    ],
                    max_repeats = 2
                ),
            ]
        if hard:
            goals += [
                BoolGoal(
                    name = "CoreSkip",
                    disp_name = "Core Skip",
                    help_lines = ["Skip one of the Ginso core rooms by destroying both sets of brambles with a well-timed level-up."],
                    needs = ["Ginso"]
                ),
                BoolGoal(
                    name = "FastStompless",
                    disp_name = "Fast Stompless",
                    help_lines = ["Break the rocks above Kuro's head in the Valley of the Wind with a long-distance spider shot"]
                ),
            ]
        else:
            goals.append(BoolGoal(
                name = "DrownFrog",
                disp_name = "Drown an amphibian",
                help_lines = ["The amphibians native to Nibel are fronkeys, red spitters, and green spitters"],
                # the roll can move every amphibian out of the opening
                tags = [] if enemy_rando else ["early"]
            ))
        if meta:
            if not lockout:
                goals += [
                    # names are baked into saved games: VertSym mirrors left-right (column C), HorizSym top-bottom (row 3)
                    BoolGoal("VertSym",
                    disp_name= "Left-right symmetric board",
                    help_lines = [
                        "Your bingo board is left-right symmetric if for every completed square in columns A and B, the same squares in columns D and E are completed.",
                        "For example, \"W\" is left-right (but not top-bottom) symmetric.",
                        "You can regain and lose this square based on changes to your bingo board."
                        ],
                    tags=["early", "meta", "symmetry"]
                    ),
                    BoolGoal("HorizSym",
                    disp_name= "Top-bottom symmetric board",
                    help_lines = [
                        "Your bingo board is top-bottom symmetric if for every completed square in rows 1 and 2, the same squares in row 4 and 5 are completed.",
                        "For example, \"E\" is top-bottom (but not left-right) symmetric.",
                        "You can regain and lose this square based on changes to your bingo board."
                        ],
                    tags=["early", "meta", "symmetry"]
                    ),
                    # placement picks its two lines and names it after them
                    BoolGoal("Balance",
                    disp_name = "Balance two lines",
                    help_lines = [
                        "Two lines are balanced when they have the same number of completed squares.",
                        "You can regain and lose this square based on changes to your bingo board."
                        ],
                    tags=["early", "meta", "symmetry"]
                    ),
                ]
            # counted from the board: placement keeps meta squares out of what they count
            goals += [
                GoalGroup(
                    name = "Corners",
                    name_func = namef("Activate", "corner"),
                    help_lines = ["The corners of the board are A1, E1, A5, and E5.", "To activate a square, complete the goal specified on that square."],
                    goals = [BoolGoal(corner) for corner in ["A1", "E1", "A5", "E5"]],
                    methods = [("count", r((2, 3), (3, 4), (4, 4), flat=True))],
                    tags = ["meta"]
                ),
                GoalGroup(
                    name = "Neighbors",
                    name_func = namef("Activate", "neighbor"),
                    help_lines = ["A square's neighbors are the squares that it shares an edge with.", "To activate a square, complete the goal specified on that square."],
                    goals = [BoolGoal(side) for side in ["Above", "Below", "Left", "Right"]],
                    methods = [("count", r((2, 3), (2, 3), (3, 4), flat=True))],
                    tags = ["meta"]
                ),
            ]
            goals.append(GoalGroup(
                    name = "Activate Squares",
                    name_func = namef("Activate", "square"),
                    help_lines = ["To activate a square, complete the goal specified on that square."],
                    goals = [ BoolGoal("SQUARE_PLACEHOLDER_%s" % i) for i in range(20)],
                    methods = [
                        ("or",    r((1, 3), (2, 2), (1, 1), flat=True)), 
                        ("or_",   r((1, 3), (1, 2), (1, 1), flat=True)), 
                        ("and",   r((1, 2), (2, 2), (2, 3), flat=True)), 
                        ("and_",  r((1, 2), (1, 3), (2, 3), flat=True)), 
                    ],
                    max_repeats = 4,
                    tags = ["meta"]
                ),
            )
        return goals

    @staticmethod
    def get_cards(rand, count = 25, rando = False, difficulty = "normal", open_world = True, discovery = 0, meta = False, lockout = False, keysanity = False, spawn = "Glades", enemy_rando = False):
        easy = difficulty == "easy"
        hard = difficulty == "hard"
        r = roll_func(rand, easy, hard)
        goals = BingoGenerator.goal_pool(rand, rando, difficulty, open_world, meta, lockout, keysanity, spawn, enemy_rando)
        groupSeen = defaultdict(lambda: (1, [], []))
        cards = []
        # per-board budgets, shared by every goal carrying the tag
        budgets = {"pickups_in_zone": 2, "defeat": 2}
        needs_left = dict(NEEDS_BUDGET["easy" if easy else "hard" if hard else "normal"])
        patience = 7 * discovery
        meta_count = int(round(rand.triangular(2, 5, 2.75))) if meta else 0
        is_disc = discovery > 0
        if meta and is_disc:
            discovery += 2
        while len(cards) < count:
            goal = None
            if meta_count > 0:
                meta_goals = [goal for goal in goals if "meta" in goal.tags]
                if len(meta_goals):
                    goal = rand.choice(meta_goals)
                    meta_count -= 1
                    if meta_count == 0:
                        goals = [g for g in goals if not "meta" in g.tags] # when we're done, clean up - code does not support >5 metas
                else:
                    log.error("Not enough meta goals! D:")
                    meta_count = 0
                    continue
            elif discovery > 0:
                # a goal whose budget is spent can never be accepted, so it must not be drawn here
                early_goals = [goal for goal in goals if "early" in goal.tags
                               and all(budgets[tag] > 0 for tag in budgets if tag in goal.tags)]
                if len(early_goals):
                    goal = rand.choice(early_goals)
                    if isinstance(goal, IntGoal):
                        drange = (goal.range_func.min, goal.early_max)
                        goal.range_func = r(drange, drange, drange)
            if not goal:
                goal = rand.choice(goals)
            budget = next((tag for tag in budgets if tag in goal.tags), None)
            if budget and budgets[budget] <= 0:
                continue
            repeats, banned_subgoals, banned_methods = groupSeen[goal.name]
            # the card draws against copies, so a refused card leaves no bans behind
            banned = {"methods": banned_methods[:], "goals": banned_subgoals[:]}
            card = goal.to_card(rand, banned = banned)
            if not card:
                continue
            if any(needs_left.get(need, 1) <= 0 for need in card.needs):
                if any(needs_left.get(need, 1) <= 0 for need in goal.needs) and goal in goals:
                    goals.remove(goal)  # nothing it makes would be accepted
                continue
            if discovery > 0 and patience > 0:
                if card.early:
                    discovery -= 1
                    patience += 1
                elif "meta" not in goal.tags:
                    patience -= 1
                    continue
            if budget:
                budgets[budget] -= 1
            for need in card.needs:
                if need in needs_left:
                    needs_left[need] -= 1
            if card.goal_type == "multi":
                banned["methods"].append(card.goal_method)
                card.goal_method = card.goal_method.strip('_')
                banned["goals"] += [subgoal["name"] for subgoal in card.subgoals]
            # a second card closes the family, so a board never holds three
            if "symmetry" in goal.tags and (rand.random()<.8 or any(c.name in SYMMETRY_FAMILY for c in cards)):
                 # (you can have both at most 20% of the time. bc it kinda sucks.)
                goals = [goal for goal in goals if not "symmetry" in goal.tags]
            groupSeen[goal.name] = (repeats+1, banned["goals"], banned["methods"])
            if repeats == goal.max_repeats and goal in goals: # the meta cleanup may already have dropped it
                goals.remove(goal)
            cards.append(card)
        rand.shuffle(cards)
        if is_disc:
            edges = [0,1,2,3,4,5,9,10,14,15,19,20,21,22,23,24]
            centers  = [6,8,16,18, 7,11, 13, 17, 12]
            early_on_edge = [i for i, card in enumerate(cards) if card.early and i in edges]
            late_centers = [i for i, card in enumerate(cards) if not card.early and i in centers]
            rand.shuffle(early_on_edge)
            rand.shuffle(late_centers)
            while late_centers and early_on_edge:
                late = late_centers.pop()
                early = early_on_edge.pop()
                cards[late], cards[early] = cards[early], cards[late]
        if meta:
            # bullshit to put meta cards in places that aren't stupid for them
            metas_by_name = defaultdict(lambda: [])
            for index, card in enumerate(cards):
                if card.meta:
                    metas_by_name[card.name].append(index)
            # with both symmetry cards, one takes the center
            if "HorizSym" in metas_by_name and "VertSym" in metas_by_name:
                center_guy = rand.choice(["HorizSym", "VertSym"])
                center_i = metas_by_name[center_guy][0]
                if center_i != 12:
                    cards[center_i], cards[12] = cards[12], cards[center_i]
                    if cards[center_i].meta:
                        displaced_meta = cards[center_i]
                        metas_by_name[displaced_meta.name] = [i for i in metas_by_name[displaced_meta.name] if i != 12] + [center_i]
                del metas_by_name[center_guy]
            # vertical symmetry must be in column c (so it can't see itself)
            if "VertSym" in metas_by_name:
                col_c = [i for i in range(2,23,5) if not cards[i].meta] # if this is empty than we don't need to swap because there are max 5 meta cards
                if is_disc and len([i for i in col_c if i not in [2, 22]]): # discovery optimization: only put it in the center 3
                    [col_c.remove(i) for i in [2, 22] if i in col_c]
                v_sym = metas_by_name["VertSym"][0]
                if v_sym not in col_c:
                    i = rand.choice(col_c)
                    cards[v_sym], cards[i] = cards[i], cards[v_sym] 
            # horizontal symmetry must be in row 3 (so it can't see itself)
            if "HorizSym" in metas_by_name:
                row_3 = [i for i in range(10,15) if not cards[i].meta] # if this is empty than we don't need to swap because there are max 5 meta cards
                h_sym = metas_by_name["HorizSym"][0]
                if h_sym not in row_3:
                    if is_disc and len([i for i in row_3 if i not in [10, 14]]): # discovery optimization: only put it in the center 3
                        [row_3.remove(i) for i in [10, 14] if i in row_3]
                    i = rand.choice(row_3)
                    cards[h_sym], cards[i] = cards[i], cards[h_sym]
            find = lambda name: next((i for i, card in enumerate(cards) if card.name == name), None)
            def move(i, spots):
                j = rand.choice(spots)
                cards[i], cards[j] = cards[j], cards[i]
                return j
            # the squares Corners and Neighbors count stay plain, as Activate Squares targets do
            fixed = {i for i, card in enumerate(cards) if card.name in SYMMETRY_PAIRS}
            plain_only = set(CORNERS) if find("Corners") is not None else set()
            n = find("Neighbors")
            if n is not None:
                # enough sides for its count, and none of them a symmetry square, which can't move away
                fits = [i for i in range(25) if i not in fixed | plain_only and len(touching(i)) >= cards[n].target and not fixed & set(touching(i))]
                if n not in fits:
                    n = move(n, fits)
                plain_only |= set(touching(n))
            for i in range(25):
                if cards[i].meta and i in plain_only:
                    move(i, [j for j in range(25) if not cards[j].meta and j not in plain_only])
            b = find("Balance")
            if b is not None:
                # HorizSym balances rows by itself and VertSym columns, so Balance takes the other kind
                kind = "Col" if find("HorizSym") is not None else "Row" if find("VertSym") is not None else rand.choice(["Row", "Col"])
                # never its own line or a symmetry square's: it must not read itself, or a square that reads it
                lines = [name for name, line in lines_by_index.items() if name.startswith(kind) and not set(line) & (fixed | {b})]
                cards[b].lines = sorted(rand.sample(lines, 2))
                cards[b].disp_name = "Balance %s %s and %s" % ("rows" if kind == "Row" else "columns", cards[b].lines[0][-1], cards[b].lines[1][-1])
            # activate squares needs to target non-meta squares
            if "Activate Squares" in metas_by_name:
                non_metas = set([i for i, card in enumerate(cards) if not card.meta])
                subgoals_json = [BoolGoal(str(5*row+col), col_name+str(row+1)).to_card(rand).to_json([], True) # a subgoal that targets exactly 1 square
                                for row in range(5) for (col,col_name) in enumerate(["A","B","C","D","E"]) # cartesian product - all squares 
                                if 5*row+col in non_metas] # i wanted to just have the non_metas definition here but it'd recalc every time...
                rand.shuffle(subgoals_json)
                cards_to_update = [i for i, card in enumerate(cards) if card.name == "Activate Squares"]
                while cards_to_update:
                    c = cards[cards_to_update.pop()]
                    c.subgoals = [subgoals_json.pop() for _ in c.subgoals]
        for i, card in enumerate(cards):
            card.square = i
        return cards

