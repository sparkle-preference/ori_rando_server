"""Token vocabulary shared between areas.ori requirements and AP item names.

The expansion tables mirror seedbuilder/generator.py:19-26 exactly; the
name maps mirror pickups.py display names and generator.py:444. Divergence
here silently corrupts logic -- the differential reach test is the guard.
"""

# requirement token -> AP item name (all count 1)
SIMPLE_ITEM_TOKENS = {
    "Bash": "Bash", "ChargeFlame": "Charge Flame", "WallJump": "Wall Jump",
    "Stomp": "Stomp", "DoubleJump": "Double Jump", "ChargeJump": "Charge Jump",
    "Climb": "Climb", "Glide": "Glide", "Dash": "Dash", "Grenade": "Grenade",
    "SpiritFlame": "Spirit Flame",
    "TPGrove": "Grove teleporter", "TPSwamp": "Swamp teleporter",
    "TPGrotto": "Grotto teleporter", "TPValley": "Valley teleporter",
    "TPForlorn": "Forlorn teleporter", "TPSorrow": "Sorrow teleporter",
    "TPGinso": "Ginso teleporter", "TPHoru": "Horu teleporter",
    "TPBlackroot": "Blackroot teleporter", "TPGlades": "Glades teleporter",
    "Water": "Clean Water", "Wind": "Wind Restored", "Warmth": "Warmth Returned",
    "WaterVeinShard": "Water Vein Shard", "GumonSealShard": "Gumon Seal Shard",
    "SunstoneShard": "Sunstone Shard",
}

# Health=N / Keystone=N style tokens -> counted AP item
LONGFORM_ITEMS = {
    "Health": "Health Cell", "Energy": "Energy Cell", "Ability": "Ability Cell",
    "Keystone": "Keystone", "Mapstone": "Mapstone",
}

# dungeon key tokens; resolution depends on the seed's key mode
KEY_EVENT_ITEMS = {"GinsoKey": "Water Vein", "ForlornKey": "Gumon Seal", "HoruKey": "Sunstone"}
KEY_SHARD_ITEMS = {"GinsoKey": ("Water Vein Shard", 5), "ForlornKey": ("Gumon Seal Shard", 5),
                   "HoruKey": ("Sunstone Shard", 5)}

# keysanity area-key tokens -> (item, count); mirrors generator.py keysanity_map
KEYSANITY_TOKENS = {
    "GladesPoolKeys": ("Glades Pool Keystone", 2), "LowerSpiritCavernsKeys": ("Lower Spirit Caverns Keystone", 2),
    "GrottoKeys": ("Grotto Keystone", 2), "SwampKeys": ("Swamp Keystone", 2),
    "UpperSpiritCavernsKeys": ("Upper Spirit Caverns Keystone", 4), "LowerGinsoKeys": ("Lower Ginso Keystone", 4),
    "UpperGinsoKeys": ("Upper Ginso Keystone", 4), "MistyKeys": ("Misty Keystone", 4),
    "ForlornKeys": ("Forlorn Keystone", 4), "LowerSorrowKeys": ("Lower Sorrow Keystone", 4),
    "MidSorrowKeys": ("Mid Sorrow Keystone", 4), "UpperSorrowKeys": ("Upper Sorrow Keystone", 4),
}

# variation-flag pseudo-tokens, resolved from the yaml's variations dict
VARIATION_TOKENS = {"Open": "open", "OpenWorld": "open_world", "Keysanity": "keysanity"}

# generic-keystone doors with face costs. A door requires the cumulative cost of its tier
# prefix; this order is the wire position of per-seed tiers and the fallback ranking. Append only.
KEYSTONE_DOORS = [
    ("GladesFirstKeyDoor", "GladesFirstKeyDoorOpened", 2),
    ("SpiritCavernsDoor", "SpiritCavernsDoorOpened", 2),
    ("GumoHideout", "DoubleJumpKeyDoor", 2),
    ("SwampKeyDoorPlatform", "SwampKeyDoorOpened", 2),
    ("SpiritTreeDoor", "SpiritTreeDoorOpened", 4),
    ("BashTreeDoorClosed", "BashTreeDoorOpened", 4),
    ("UpperGinsoDoorClosed", "UpperGinsoDoorOpened", 4),
    ("MistyBeforeMiniBoss", "MistyOrbRoom", 4),
    ("ForlornKeyDoor", "ForlornKeyDoorOpened", 4),
    ("LowerSorrow", "LeftSorrowLowerDoor", 4),
    ("LeftSorrowMiddleDoorClosed", "LeftSorrowMiddleDoorOpen", 4),
    ("ChargeJumpDoor", "ChargeJumpDoorOpen", 4),
]


# with shuffled doors a dungeon's key opens only its own outer door, from outside; mirrors seedbuilder.entrances
KEY_DOORS = {"GinsoKey": "GinsoOuterDoor", "ForlornKey": "ForlornOuterDoor", "HoruKey": "HoruOuterDoor"}
# and in shards mode a dungeon's teleporter wants two of its shards
SHARD_TELEPORTERS = {"GinsoTeleporter": "WaterVeinShard", "ForlornTeleporter": "GumonSealShard", "HoruTeleporter": "SunstoneShard"}


def entrance_paths(home, target, paths, shards):
    """An edge's paths in a world whose doors are shuffled."""
    def stays(tok):
        # the frog on this ledge only spawns with the Sunstone
        return tok not in KEY_DOORS or home == "WilhelmLedge" or (KEY_DOORS[tok] == target and "InnerDoor" not in home)
    extra = [SHARD_TELEPORTERS[target]] * 2 if shards and home == "TeleporterNetwork" and target in SHARD_TELEPORTERS else []
    return [{"tags": p["tags"], "reqs": [tok for tok in p["reqs"] if stays(tok)] + extra} for p in paths]


def keystone_door_tiers(variations):
    """(home, target) -> cumulative threshold for doors live under these
    variations; OpenWorld's open Glades door drops out of the sum."""
    tiers, total = {}, 0
    for home, target, cost in KEYSTONE_DOORS:
        if variations.get("open_world") and home == "GladesFirstKeyDoor":
            continue
        total += cost
        tiers[(home, target)] = total
    return tiers


def kill_paths(paths, kills):
    """Paths past a miniboss room enemy rando filled: per kind there, a path stays as it is when
    it can kill one, else grows one copy per killer. Mirrors seedbuilder.enemyroll.kill_paths."""
    grown = [dict(p) for p in paths] or [{"tags": [], "reqs": []}]
    for killers in kills:
        step = []
        for p in grown:
            if any(tok in killers for tok in p["reqs"]):
                step.append(p)
            else:
                step += [{"tags": list(p["tags"]), "reqs": list(p["reqs"]) + [k]} for k in killers]
        grown = step
    return grown
