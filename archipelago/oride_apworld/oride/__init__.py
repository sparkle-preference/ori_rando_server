"""Ori DE Randomizer -- Archipelago world for orirando.com seeds.

This world does NOT roll its own seed: orirando.com generates the Ori seed,
reserves K locations for AP fill, exports K items to the AP pool, and emits
a paired yaml whose `orirando` blob carries the seed's config (logic
pathsets, variations, reserved locations, local progression placements,
graph overrides, shuffled doors, goal). Local progression is pre-placed here as locked
items so AP's reachability state simulates the Ori seed exactly.
"""
import json
import logging
import pkgutil
from collections import Counter

from BaseClasses import Item, ItemClassification, Location, Region, Tutorial
from worlds.AutoWorld import WebWorld, World

from .options import OriDEOptions
from .rules import RuleCompiler, make_rule
from .shared import entrance_paths, kill_paths
from .shared import KEYSTONE_DOORS, keystone_door_tiers
from .version import data_version_problem

# renaming the game renames docs/en_<secure_filename(game)>.md (docs/en_Ori_DE_Rando.md)
GAME_NAME = "Ori DE Rando"

logger = logging.getLogger("oride")


def _load(name):
    # a packaged .apworld is a zip: open() on a __file__ path inside it finds
    # nothing, pkgutil goes through the loader either way
    return json.loads(pkgutil.get_data(__name__, "data/" + name).decode("utf-8"))


ITEMS = _load("items.json")
LOCATIONS = _load("locations.json")
GRAPH = _load("graph.json")

ITEM_TABLE = {item["name"]: item for item in ITEMS}
LOC_TABLE = {loc["name"]: loc for loc in LOCATIONS}

# upgrades, experience and warps are filler: no compiled rule names one (the graph has
# no warp edges, even under InLogicWarps)
PROGRESSION_CATEGORIES = {"skills", "events", "teleporters", "cells", "stones"}

# Warmth Returned is a no-op troll pickup (game-end triggers are positional;
# no logic path requires it) -- exportable, but never progression
FILLER_OVERRIDES = {"Warmth Returned"}

MAPSTONE_TURNIN_NAMES = ["MS%d" % n for n in range(1, 10)]


class OriDEItem(Item):
    game = GAME_NAME


class OriDELocation(Location):
    game = GAME_NAME


class OriDEWeb(WebWorld):
    theme = "grass"
    # options live in the orirando.com seed; the yaml is downloaded, never hand-written
    options_page = "https://bf.orirando.com/"
    game_info_languages = ["en"]  # -> docs/en_Ori_DE_Rando.md
    tutorials = [Tutorial(
        "Multiworld Setup Guide",
        "A guide to playing Ori DE Rando in an Archipelago multiworld.",
        "English",
        "setup_en.md",
        "setup/en",
        ["orirando.com"],
    )]


class OriDEWorld(World):
    """Ori and the Blind Forest: Definitive Edition randomizer (orirando.com).
    Seeds are rolled on orirando.com, which emits the paired yaml for this
    world; item delivery in game rides the orirando multiworld netcode."""
    game = GAME_NAME
    web = OriDEWeb()
    options_dataclass = OriDEOptions
    options: OriDEOptions
    item_name_to_id = {item["name"]: item["ap_id"] for item in ITEMS}
    location_name_to_id = {loc["name"]: loc["ap_id"] for loc in LOCATIONS}
    origin_region_name = "Menu"

    def generate_early(self):
        cfg = dict(self.options.orirando.value)
        if not cfg:
            raise Exception(
                "%s (%s): empty orirando data. Roll a seed with the Archipelago "
                "game mode on bf.orirando.com and use the yaml it emits." %
                (self.player_name, GAME_NAME))
        # ahead of every table read: a yaml from a newer server otherwise
        # dies as a KeyError on a name this build never heard of
        problem = data_version_problem(cfg)
        if problem:
            raise Exception("%s (%s): %s" % (self.player_name, GAME_NAME, problem))
        self.cfg = cfg
        self.reserved = list(cfg.get("reserved_locations", []))
        self.exported = dict(cfg.get("exported_items", {}))
        self.local_progression = dict(cfg.get("local_progression", {}))
        # per-world counts differ by design; AP's fill enforces the room-wide totals
        exported_total = sum(self.exported.values())
        if exported_total != len(self.reserved):
            logger.info(
                "%s (%s): %d exported items, %d reserved locations "
                "(cross-world drift, balanced across the orirando game)",
                self.player_name, GAME_NAME, exported_total, len(self.reserved))
        for name in self.exported:
            if name not in ITEM_TABLE:
                raise Exception("%s (%s): unknown exported item %r" %
                                (self.player_name, GAME_NAME, name))
        ks_tiers = None
        if not cfg.get("variations", {}).get("keysanity"):
            # cumulative tiers, not face costs: a CollectionState counts keys, never spends them.
            # The yaml's tiers follow the seed's door order, else the canonical one.
            kt = cfg.get("key_tiers")
            if kt:
                ks_tiers = {(h, t): v for (h, t, _), v in
                            zip(KEYSTONE_DOORS, kt) if v}
            else:
                ks_tiers = keystone_door_tiers(cfg.get("variations", {}))
        self.compiler = RuleCompiler(cfg, logger.warning, ks_tiers=ks_tiers)

    def create_regions(self):
        player = self.player
        regions = {"Menu": Region("Menu", player, self.multiworld)}
        for home in GRAPH["homes"]:
            regions[home] = Region(home, player, self.multiworld)
        self.multiworld.regions.extend(regions.values())

        spawn = self.cfg.get("spawn", "SunkenGladesRunaway")
        regions["Menu"].connect(regions[spawn])

        reserved = set(self.reserved)
        placed = set()
        pedestal_accesses = {}  # pedestal -> [(region, rule)]
        pickup_accesses = {}  # location -> [(home, needs)]
        overrides = {(o["home"], o["target"]): o
                     for o in self.cfg.get("graph_overrides", [])}
        # enemy rando: a miniboss room past this edge holds something a path must be able to kill
        killers = {(k["home"], k["target"]): k["kills"]
                   for k in self.cfg.get("arena_killers", [])}
        doors = self.cfg.get("entrances", {})  # Entrance Shuffle: each door and the one it leads to

        for home, conns in GRAPH["homes"].items():
            for target, conn in conns.items():
                if home in doors and target in doors:
                    continue  # rewired below
                paths = conn["paths"]
                override = overrides.get((home, target))
                if override:
                    if override.get("remove"):
                        continue
                    paths = override.get("paths", paths) + override.get("add_paths", [])
                if (home, target) in killers:
                    paths = kill_paths(paths, killers[(home, target)])
                if doors:
                    paths = entrance_paths(home, target, paths, self.cfg.get("key_mode") == "shards")
                needs = self.compiler.compile_paths(paths, edge=(home, target))
                if conn["type"] == "conn":
                    if not needs:
                        continue  # edge dead under this seed's logic
                    regions[home].connect(
                        regions[target], "%s -> %s" % (home, target),
                        make_rule(needs, player))
                    continue
                # pickup node
                if conn.get("item") == "MapStone":
                    pedestal_accesses.setdefault(target, []).append(
                        (regions[home], make_rule(needs, player)))
                    continue
                pickup_accesses.setdefault(target, []).append((home, needs))

        for door, other in doors.items():
            regions[door].connect(regions[other], "%s -> %s" % (door, other))
            if door < other:
                self.multiworld.spoiler.set_entrance(door, other, "both", player)

        for target, accesses in pickup_accesses.items():
            if len(accesses) == 1:
                home, needs = accesses[0]
                self._attach_location(regions[home], target, needs, placed)
                continue
            if target not in reserved | set(self.local_progression):
                continue
            # multiple approach regions: OR them via a node region
            node = Region(target, player, self.multiworld)
            self.multiworld.regions.append(node)
            for home, needs in accesses:
                if not needs:
                    continue  # approach dead under this seed's logic
                regions[home].connect(node, "%s -> %s" % (home, target),
                                      make_rule(needs, player))
            self._attach_location(node, target, None, placed)

        # locations orirando fills but areas.ori doesn't model (escapes,
        # first EC): the yaml supplies their region + requirements
        for name, extra in self.cfg.get("extra_locations", {}).items():
            # an older yaml can still list a location the graph now models
            if name in placed:
                continue
            needs = self.compiler.compile_paths(extra.get("paths", [{"tags": [], "reqs": []}]))
            self._attach_location(regions[extra["region"]], name, needs, placed)

        # mapstone turn-ins: MSn needs bump(n) Mapstones and n usable pedestals
        for n, name in enumerate(MAPSTONE_TURNIN_NAMES, start=1):
            if name not in set(self.reserved) | set(self.local_progression):
                continue
            rule = self._mapstone_rule(n, pedestal_accesses)
            self._attach_location(regions[spawn], name, None, placed, rule=rule)

        missing = (reserved | set(self.local_progression)) - placed
        if missing:
            raise Exception("%s (%s): locations not in graph and not in "
                            "extra_locations: %s" %
                            (self.player_name, GAME_NAME, sorted(missing)))

        goal_region = self.cfg.get("goal", {}).get("region")
        if not goal_region or goal_region not in regions:
            raise Exception("%s (%s): goal.region %r missing from graph" %
                            (self.player_name, GAME_NAME, goal_region))
        victory_loc = OriDELocation(player, "Victory", None, regions[goal_region])
        victory_loc.place_locked_item(
            OriDEItem("Victory", ItemClassification.progression, None, player))
        regions[goal_region].locations.append(victory_loc)
        self.multiworld.completion_condition[player] = \
            lambda state: state.has("Victory", player)

    def _attach_location(self, region, name, needs, placed, rule=None):
        """Reserved -> real AP location; local progression -> locked item at
        an event location; anything else isn't AP's business."""
        if rule is None and needs is not None:
            rule = make_rule(needs, self.player)
        if name in set(self.reserved):
            loc = OriDELocation(self.player, name, self.location_name_to_id[name], region)
        elif name in self.local_progression:
            item_name = self.local_progression[name]
            if item_name not in ITEM_TABLE:
                raise Exception("%s (%s): unknown local progression item %r at %r" %
                                (self.player_name, GAME_NAME, item_name, name))
            loc = OriDELocation(self.player, "%s (local)" % name, None, region)
            loc.place_locked_item(OriDEItem(
                item_name, ItemClassification.progression, None, self.player))
        else:
            return
        if rule is not None:
            loc.access_rule = rule
        region.locations.append(loc)
        placed.add(name)

    # the engines keep the pool's +2 slack: the 8th turn-in wants 9 stones, the 9th 11
    MAPSTONE_BUMPS = {8: 9, 9: 11}

    def _mapstone_rule(self, n, pedestal_accesses):
        player = self.player
        stones = self.MAPSTONE_BUMPS.get(n, n)
        def rule(state):
            if not state.has("Mapstone", player, stones):
                return False
            usable = sum(
                1 for accesses in pedestal_accesses.values()
                if any(state.can_reach_region(region.name, player)
                       and (approach is None or approach(state))
                       for region, approach in accesses))
            return usable >= n
        return rule

    def create_items(self):
        for name, count in self.exported.items():
            for _ in range(count):
                self.multiworld.itempool.append(self.create_item(name))

    def create_item(self, name):
        category = ITEM_TABLE[name]["category"]
        classification = (ItemClassification.progression
                          if category in PROGRESSION_CATEGORIES
                          and name not in FILLER_OVERRIDES
                          else ItemClassification.filler)
        return OriDEItem(name, classification, self.item_name_to_id[name], self.player)

    def get_filler_item_name(self):
        # filler has no manifest slot and arrives on tick field 10: never make it progression
        return "100 experience"

    def fill_slot_data(self):
        return {
            "params_id": self.cfg.get("params_id"),
            "world": self.cfg.get("world"),
            "death_link": bool(self.cfg.get("death_link")),
        }
