import logging as log

from enums import ShareType
from util import add_single, inc_stackable, compose_multi_value, decompose_multi_value

class Pickup(object):
    @staticmethod
    def subclasses():
        return [Skill, Event, Teleporter, Upgrade, Experience, AbilityCell, HealthCell, EnergyCell, Keystone,
                Mapstone, Message, Hint, Relic, Multiple, Repeatable, Warp, WarpSave, Nothing, TPWarp, MultiworldItem,
                SlotWrite, BoxModify, BoxMove]
    @staticmethod
    def strtypes():
        return [s.code for s in Pickup.subclasses() if not s.int_id]

    stacks = False
    has_children = False
    int_id = True
    takes_players = False   # only a cross-world line needs the seed's player count

    share_type = ShareType.NOT_SHARED
    def __eq__(self, other):
        return isinstance(other, Pickup) and self.id == other.id and self.code == other.code
    @classmethod
    def from_str(cls, code_id):
        code, _, pid = code_id.partition("|")
        return cls.n(code, pid)

    @classmethod
    def n(cls, code, id, *args):
        # args is the seed's player count
        for subcls in Pickup.subclasses():
            if code == subcls.code:
                return subcls(id, *args) if args and subcls.takes_players else subcls(id)
        return None
    # a negative id removes rather than grants, and this must precede the subclass
    # loop -- HealthCell("-1") builds happily and would name a removal like a grant
    REMOVES_ON_NEGATIVE = ("HC", "EC", "AC", "KS", "MS", "RB", "EX")

    @classmethod
    def name(cls, code, id):
        sid = str(id)
        if code in Pickup.REMOVES_ON_NEGATIVE and sid.startswith("-") and sid[1:].isdigit():
            positive = Pickup.name(code, sid[1:])
            if positive != "%s|%s" % (code, sid[1:]):
                return "Remove " + positive
        for subcls in Pickup.subclasses():
            if id and code == subcls.code and subcls(id):
                return subcls(id).name
        return "%s|%s" % (code, id)
    def add_to_bitfield(self, bits_int, remove=False):
        if self.stacks:
            return inc_stackable(bits_int, self.bit, remove)
        return add_single(bits_int, self.bit, remove)
    def is_shared(self, share_types):
        return self.share_type in share_types

class Skill(Pickup):
    bits = {0: 1, 2: 2, 3: 4, 4: 8, 5: 16, 8: 32, 12: 64, 14: 128, 50: 256, 51: 512, 15: 1024}
    names = {0: "Bash", 2: "Charge Flame", 3: "Wall Jump", 4: "Stomp", 5: "Double Jump", 8: "Charge Jump", 12: "Climb", 14: "Glide", 50: "Dash", 51: "Grenade", 15: "Spirit Flame"}
    code = "SK"
    share_type = ShareType.SKILL
    def __new__(cls, id):
        id = int(id)
        if id not in Skill.bits or id not in Skill.names:
            return None
        inst = super(Skill, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, Skill.bits[id], Skill.names[id]
        return inst

class Event(Pickup):
    bits = {0: 1, 1: 2, 2: 4, 3: 8, 4: 16, 5: 32, 6: 64, 7: 128}
    names = {0: "Water Vein", 1: "Clean Water", 2: "Gumon Seal", 3: "Wind Restored", 4: "Sunstone", 5: "Warmth Returned",
             6: "Darkness Lifted", 7: "Forlorn Energy Restored"}
    untracked = {6, 7}  # never shared, never on the tracker
    code = "EV"
    share_type = ShareType.EVENT
    def __new__(cls, id):
        id = int(id)
        if id not in Event.bits or id not in Event.names:
            return None
        inst = super(Event, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, Event.bits[id], Event.names[id]
        if id in Event.untracked:
            inst.share_type = ShareType.NOT_SHARED
        return inst

class Teleporter(Pickup):
    bits = {"Grove": 1, "Swamp": 2, "Grotto": 4, "Valley": 8, "Forlorn": 16, "Sorrow": 32, "Ginso": 64, "Horu": 128, "Blackroot": 256, "Glades": 512}
    code = "TP"
    share_type = ShareType.TELEPORTER
    int_id = False
    def __new__(cls, id):
        if id not in Teleporter.bits:
            return None
        inst = super(Teleporter, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, Teleporter.bits[id], id + " teleporter"
        return inst

class Upgrade(Pickup):
    stacking = set([6, 13, 15, 17, 19, 21])
    name_only = set([0, 1, 2, 3, 4, 5, 34, 35, 38, 39, 81, 1100, 1110, 1111] + list(range(40, 50)))
    maxes = {17: 3, 19: 3, 21: 3}
    names = {
            17: "Water Vein Shard", 19: "Gumon Seal Shard", 21: "Sunstone Shard", 28: "Warmth Fragment", 6: "Attack Upgrade", 13: "Health Regeneration", 2: "Go Home", 3: "Kill Ori", 4: "Air Refresh", 5: "Save Game",
            15: "Energy Regeneration", 8: "Explosion Power Upgrade", 9: "Spirit Light Efficiency", 10: "Extra Air Dash", 11: "Charge Dash Efficiency",
            12: "Extra Double Jump", 0: "Mega Health", 1: "Mega Energy", 38: "Mini Health", 39: "Mini Energy", 30: "Bleeding", 31: "Health Drain", 32: "Energy Drain", 33: "Skill Velocity Upgrade",
            81: "Stompnade Hint", 40: "Remove Wall Jump", 41: "Remove Charge Flame", 42: "Remove Double Jump", 43: "Remove Bash", 44: "Remove Stomp", 45: "Remove Glide",
            46: "Remove Climb", 47: "Remove Charge Jump", 48: "Remove Dash", 49: "Remove Grenade", 34: "Disable Alt+R", 35: "Enable Alt+R", 36: "Underwater Skill Usage", 37: "Jump Upgrade",
            101: "Polarity Shift", 102: "Gravity Swap", 103: "Extreme Speed", 104: "Teleport: Last AltR", 105: "Teleport: Soul Link", 106: "Respec", 
            107: "Level Explosion", 110: "Invincibility", 109: "Timewarp", 111: "Wither", 113: "Bash/Stomp Damage", 117: "Warp to Grenade", 4087: "Credit Warp", 1587: "Credit Warp (Legacy pre-5.0 ID)", 
            200: "Quick Flame", 201: "Spark Flame", 202: "Charge Flame Burn", 203: "Split Flame", 204: "Ultra Light Burst", 205: "Cinder Flame",
            206: "Ultra Stomp", 207: "Rapid Flame", 208: "Charge Flame Blast", 209: "Ultra Split Flame", 210: "Spirit Magnet", 211: "Map Markers",
            212: "Life Efficiency", 213: "Ultra Spirit Magnet", 214: "Energy Efficiency", 215: "Spirit Efficiency", 216: "Spirit Potency",
            217: "Life Regen (Ability)", 218: "Energy Regen (Ability)", 219: "Sense", 220: "Rekindle", 221: "Regroup", 222: "Charge Flame Efficiency",
            223: "Air Dash", 224: "Ultra Soul Link", 225: "Charge Dash", 226: "Water Breath", 227: "Soul Link Efficiency", 228: "Triple Jump", 229: "Ultra Defense",
            230: "Remove Quick Flame", 231: "Remove Spark Flame", 232: "Remove Charge Flame Burn", 233: "Remove Split Flame", 234: "Remove Ultra Light Burst",
            235: "Remove Cinder Flame", 236: "Remove Ultra Stomp", 237: "Remove Rapid Flame", 238: "Remove Charge Flame Blast", 239: "Remove Ultra Split Flame",
            240: "Remove Spirit Magnet", 241: "Remove Map Markers", 242: "Remove Life Efficiency", 243: "Remove Ultra Spirit Magnet",
            244: "Remove Energy Efficiency", 245: "Remove Spirit Efficiency", 246: "Remove Spirit Potency", 247: "Remove Life Regen (Ability)",
            248: "Remove Energy Regen (Ability)", 249: "Remove Sense", 250: "Remove Rekindle", 251: "Remove Regroup", 252: "Remove Charge Flame Efficiency",
            253: "Remove Air Dash", 254: "Remove Ultra Soul Link", 255: "Remove Charge Dash", 256: "Remove Water Breath", 257: "Remove Soul Link Efficiency",
            258: "Remove Triple Jump", 259: "Remove Ultra Defense",
            260: "Remove Water Vein", 261: "Remove Clean Water", 262: "Remove Gumon Seal", 263: "Remove Wind Restored",
            264: "Remove Sunstone", 265: "Remove Warmth Returned", 266: "Remove Darkness Lifted", 267: "Remove Forlorn Energy Restored",
            300: "Glades Pool Keystone", 301: "Lower Spirit Caverns Keystone", 302: "Grotto Keystone", 303: "Swamp Keystone", 304: "Upper Spirit Caverns Keystone",
            305: "Lower Ginso Keystone", 306: "Upper Ginso Keystone", 307: "Misty Keystone", 308: "Forlorn Keystone", 309: "Lower Sorrow Keystone",
            310: "Mid Sorrow Keystone", 311: "Upper Sorrow Keystone",
            313: "Glades Pool Door Hint", 314: "Lower Spirit Caverns Door Hint", 315: "Grotto Door Hint", 316: "Swamp Door Hint", 317: "Upper Spirit Caverns Door Hint",
            318: "Lower Ginso Door Hint", 319: "Upper Ginso Door Hint", 320: "Misty Door Hint", 321: "Forlorn Door Hint", 322: "Lower Sorrow Door Hint",
            323: "Mid Sorrow Door Hint", 324: "Upper Sorrow Door Hint",
            410: "Enhanced Spirit Flame", 411: "Enhanced Wall Jump", 412: "Enhanced Charge Flame", 413: "Enhanced Double Jump", 414: "Enhanced Bash", 415: "Enhanced Stomp", 
            416: "Enhanced Glide", 417: "Enhanced Climb", 418: "Enhanced Charge Jump", 419: "Enhanced Dash", 420: "Enhanced Grenade", 422: "Enhanced Clean Water", 
            900: "Wall Jump Tree", 901: "Charge Flame Tree", 902: "Double Jump Tree", 903: "Bash Tree", 904: "Stomp Tree", 905: "Glide Tree", 906: "Climb Tree",
            907: "Charge Jump Tree", 908: "Grenade Tree", 909: "Dash Tree", 911: "Glades Relic", 912: "Grove Relic", 913: "Grotto Relic", 914: "Blackroot Relic",
            915: "Swamp Relic", 916: "Ginso Relic", 917: "Valley Relic", 918: "Misty Relic", 919: "Forlorn Relic", 920: "Sorrow Relic", 921: "Horu Relic", 1100: "Enable Frag Sense", 1110: "Ally Soul Link Saves",
            1111: "Spawn Pokeball Enemy",
        }

    bits = {17: 1, 19: 4, 21: 16, 6: 64, 13: 256, 15: 1024, 8: 4096, 9: 8192, 10: 16384, 11: 32768, 12: 65536}
    code = "RB"
    def __new__(cls, id):
        id = int(id)
        if id in Upgrade.name_only:
            inst = super(Upgrade, cls).__new__(cls)
            inst.id, inst.share_type, inst.name, inst.max = id, ShareType.NOT_SHARED, Upgrade.names[id], None
            if id in [81]:
                inst.share_type = ShareType.SKILL
            return inst
        if id not in Upgrade.names:
            return None
        inst = super(Upgrade, cls).__new__(cls)
        inst.id, inst.name = id, Upgrade.names[id]
        inst.bit = Upgrade.bits[id] if id in Upgrade.bits else -1
        inst.max = Upgrade.maxes[id] if id in Upgrade.maxes else None
        inst.stacks = id in Upgrade.stacking
        if id in [17, 19, 21, 28]:  # shards and warmth fragments are world events
            inst.share_type = ShareType.EVENT
        elif id >= 900:  # trees and relics are misc pickups
            inst.share_type = ShareType.MISC
        elif id >= 300 and id <= 324: # keysanity keys + door hints are misc pickups
            inst.share_type = ShareType.MISC
        elif "Remove " in inst.name:  # why would these be shared. that'd be terrible
            inst.share_type = ShareType.NOT_SHARED
        else:
            inst.share_type = ShareType.UPGRADE
        return inst

class Experience(Pickup):
    code = "EX"
    def __new__(cls, id):
        id = int(id)
        inst = super(Experience, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "%s experience" % id
        return inst

class AbilityCell(Pickup):
    code = "AC"
    def __new__(cls, id):
        id = int(id)
        inst = super(AbilityCell, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Ability Cell"
        return inst

class HealthCell(Pickup):
    code = "HC"
#    share_type = ShareType.MISC
    def __new__(cls, id):
        id = int(id)
        inst = super(HealthCell, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Health Cell"
        return inst

class EnergyCell(Pickup):
    code = "EC"
#    share_type = ShareType.MISC
    def __new__(cls, id):
        id = int(id)
        inst = super(EnergyCell, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Energy Cell"
        return inst

class Mapstone(Pickup):
    code = "MS"
    def __new__(cls, id):
        id = int(id)
        inst = super(Mapstone, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Mapstone"
        return inst

class Keystone(Pickup):
    code = "KS"
    def __new__(cls, id):
        id = int(id)
        inst = super(Keystone, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Keystone"
        return inst

class Message(Pickup):
    code = "SH"
    int_id = False
    def __new__(cls, id):
        inst = super(Message, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Message: " + id
        return inst

# Neither is rolled into a seed; they exist so the plando editor keeps the whole id
# instead of parseInt-ing it down to the slot or box number and dropping the rest.
class SlotWrite(Pickup):
    code = "RI"
    int_id = False
    def __new__(cls, id):
        inst = super(SlotWrite, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Slot " + id
        return inst

class BoxModify(Pickup):
    code = "BM"
    int_id = False
    def __new__(cls, id):
        inst = super(BoxModify, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Box " + id
        return inst

class BoxMove(Pickup):
    code = "BR"
    int_id = False
    def __new__(cls, id):
        inst = super(BoxMove, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Box move " + id
        return inst

class Hint(Pickup):
    code = "HN"
    int_id = False
    def __new__(cls, id):
        inst = super(Hint, cls).__new__(cls)
        inst.id, inst.bit = id, None
        hintParts = id.split('-')
        inst.name = "Hint: %s for %s" % (hintParts[1], hintParts[2])
        return inst

class Multiple(Pickup):
    code = "MU"
    int_id = False
    has_children = True
    def __new__(cls, id):
        inst = super(Multiple, cls).__new__(cls)
        inst.id, inst.bit = id, None
        inst.children = []
        for (partCode, partId) in decompose_multi_value(id):
            try:
                child = Pickup.n(partCode, partId)
                if child:
                    inst.children.append(child)
            except Exception as e:
                log.warning("failed creating pickup %s|%s in multipickup %s: %s", partCode, partId, id, e)
        inst.name = ", ".join([child.name for child in inst.children])
        return inst
    @classmethod
    def with_pickups(cls, children):
        if not children:
            log.warning("Can't build empty multipickup.")
            return None
        parts = []
        for child in children:
            if child.has_children:
                parts += [(grandchild.code, grandchild.id) for grandchild in child.children]
            else:
                parts.append((child.code, child.id))
        return cls.__new__(cls, compose_multi_value(parts))
    def add_pickups(self, children):
        for child in children:
            self.add_pickup(child)

    def add_pickup(self, child):
        if child.has_children:
            self.add_pickups(child.children)
        else:
            self.id += "/" + compose_multi_value([(child.code, child.id)])
            self.children.append(child)
    def is_shared(self, share_types):
        return False # if you have a multipickup you have its children, so...

class Repeatable(Multiple):
    code = "RP"
    def __new__(cls, id):
        inst = super(Repeatable, cls).__new__(cls, id)
        inst.name = "Repeatable: " + inst.name
        return inst
    # repeatable pickups can't be shared
    def is_shared(self, share_types):
        return False

class Relic(Pickup):
    code = "WT"
    int_id = False
    share_type = ShareType.MISC
    def __new__(cls, id):
        inst = super(Relic, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Relic"
        return inst

class Warp(Pickup):
    code = "WP"
    int_id = False
    def __new__(cls, id):
        inst = super(Warp, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Warp to " + id
        return inst

class Nothing(Pickup):
    code = "NO"
    def __new__(cls, id):
        inst = super(Nothing, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Nothing"
        return inst


class WarpSave(Pickup):
    code = "WS"
    int_id = False
    def __new__(cls, id):
        inst = super(WarpSave, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, "Warp to " + id + " and save"
        return inst

class TPWarp(Pickup):
    code = "TW"
    int_id = False
    share_type = ShareType.TELEPORTER
    def __new__(cls, id):
        inst = super(TPWarp, cls).__new__(cls)
        inst.id, inst.bit, inst.name = id, None, id.split(",")[0]
        return inst

class MultiworldItem(Pickup):
    # another player's item. Finder's line <loc>|MW|<owner>,<slot>,<code>,<id>|<zone> (parsed here);
    # owner's manifest line -(slot+2)|MW|<finder>,<holder>,<code>,<id>|<zone>
    code = "MW"
    int_id = False
    takes_players = True
    share_type = ShareType.NOT_SHARED
    def __new__(cls, id, players=None):
        parts = id.split(",", 2)
        if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
            return None
        inst = super(MultiworldItem, cls).__new__(cls)
        inst.id, inst.bit = id, None
        inst.owner, inst.slot = int(parts[0]), int(parts[1])
        # an owner above the player count is an Archipelago shadow, and its line
        # carries the room's recipient and promised slot ahead of the item
        rest = parts[2]
        inst.reserved = players is not None and inst.owner > int(players)
        if inst.reserved and rest.count(",") >= 3:
            _, _, rest = rest.split(",", 2)
        code, _, item_id = rest.partition(",")
        inst.item_code, inst.item_id = code, item_id
        if code == "AP":
            shown = item_id  # not an Ori item; the id is the room's own name
        elif Pickup.n(code, item_id) is not None:
            shown = Pickup.name(code, item_id)
        else:
            # a format-1 id carries a display name where the code goes
            shown = rest
        inst.shown = shown
        inst.name = inst.named_for()
        return inst

    def named_for(self, names=None):
        """The item with its owner's name, when `names` (from the tick) has one."""
        return "%s's %s" % ((names or {}).get(self.owner) or "Player %s" % self.owner,
                            self.shown)
