import re
import sys
from os import path
from collections import OrderedDict
from itertools import product

def _parsefatal(line, msg):
    if _VERBOSE:
        print("[FATAL] line %d - %s" % (line, msg))

def _parseerror(line, msg):
    if _VERBOSE:
        print("[ERROR] line %d - %s" % (line, msg))

def _parsewarn(line, msg):
    if _VERBOSE:
        print("[WARN] line %d - %s" % (line, msg))

_VERBOSE = False

def get_path_tags(parts):
    tags = []
    difficulty = parts[0]
    if difficulty in _DIFFICULTIES_IGNORING_TAGS:
        tags.append(difficulty)
        return tags
    
    for part in parts[1:]:
        if part in _TAGS:
            tags.append(difficulty + part)
        if part.startswith("Health="):
            tags.append(difficulty + "DamageBoost")
        if part.startswith("Ability="):
            tags.append(difficulty + "Abilities")

    if len(tags) == 0:
        # no tag, damage boost or ability: a Core path
        tags.append(difficulty + "Core")
            
    return tags


_DIFFICULTIES_IGNORING_TAGS = [
    "glitched",
    "timed-level",
    "insane"
]

_DIFFICULTIES_WITH_TAGS = [
    "casual",
    "standard",
    "expert",
    "master",
]

_DIFFICULTIES = _DIFFICULTIES_WITH_TAGS + _DIFFICULTIES_IGNORING_TAGS

_PATH_TAGS_FROM_PATHSET = {
    "casual-core": ["casualCore", "casualBashGrenade"],
    "casual-dboost": ["casualDamageBoost"],
    "standard-core": ["standardCore", "standardBashGrenade"],
    "standard-dboost": ["standardDamageBoost"],
    "standard-lure": ["standardLure"],
    "standard-abilities": ["standardAbilities", "standardAirDash", "standardRekindle"],
    "expert-core": ["expertCore", "expertBashGrenade"],
    "expert-dboost": ["expertDamageBoost"],
    "expert-lure": ["expertLure"],
    "expert-abilities": ["expertAbilities", "expertChargeDash", "expertRocketJump", "expertAirDash", "expertRekindle"],
    "dbash": ["expertDoubleBash"],
    "master-core": ["masterCore", "masterDoubleBash", "masterBashGrenade"],
    "master-dboost": ["masterDamageBoost"],
    "master-lure": ["masterLure"],
    "master-abilities": ["masterAbilities", "masterChargeFlameBurn", "masterChargeDash", "masterRocketJump", "masterAirDash", "masterTripleJump", "masterUltraDefense", "masterRekindle"],
    "gjump": ["masterGrenadeJump"],
    "glitched": ["glitched"],
    "timed-level": ["timed-level"],
    "insane": ["insane"]
}
PATHSETS_BY_REVERSE_DIFF =     ["insane", "timed-level", "glitched", "gjump", "master-abilities", "master-lure", "master-dboost", "master-core", "dbash", "expert-abilities", "expert-lure", "expert-dboost", "expert-core", "standard-abilities", "standard-lure", "standard-dboost", "standard-core", "casual-dboost", "casual-core"]

def get_path_tags_from_pathsets(pathsets):
    path_tags = []
    for pathset in pathsets:
        for path_tag in _PATH_TAGS_FROM_PATHSET.get(pathset, []):
            if path_tag not in path_tags:
                path_tags.append(path_tag)
    return path_tags
# hacky and bad; fix later
def hardest_pathset_from_tags(tags):
    pathsets = list(set([get_pathset_from_tag(tag) for tag in tags]))
    for pset in PATHSETS_BY_REVERSE_DIFF:
        if pset in pathsets:
            return pset
    return pathsets[0]
def get_pathset_from_tag(tag):
    for pset, tags in _PATH_TAGS_FROM_PATHSET.items():
        if tag in tags:
            return pset
# DamageBoost and Abilities are implicit tags.
_TAGS = [
    "Lure",
    "DoubleBash",
    "GrenadeJump",
    "ChargeFlameBurn",
    "ChargeDash",
    "RocketJump",
    "AirDash",
    "TripleJump",
    "UltraDefense",
    "BashGrenade",
    "Rekindle"
]

_TAGS_SKILLS = {
    "Lure": [],
    "DoubleBash": ["Bash"],
    "GrenadeJump": ["Climb", "ChargeJump", "Grenade"],
    "ChargeFlameBurn": ["ChargeFlame"],
    "ChargeDash": ["Dash"],
    "RocketJump": ["Dash"],
    "AirDash": ["Dash"],
    "TripleJump": ["DoubleJump"],
    "UltraDefense": [],
    "BashGrenade": ["Bash", "Grenade"],
    "Rekindle": []
}

_TAGS_ABILITY = {
    "Lure": 0,
    "DoubleBash": 0,
    "GrenadeJump": 0,
    "ChargeFlameBurn": 3,
    "ChargeDash": 6,
    "RocketJump": 6,
    "AirDash": 3,
    "TripleJump": 12,
    "UltraDefense": 12,
    "BashGrenade": 0,
    "Rekindle": 0
}

_REQS = [
    "WallJump",
    "ChargeFlame",
    "DoubleJump",
    "Bash",
    "Stomp",
    "Glide",
    "Climb",
    "ChargeJump",
    "Grenade",
    "Dash",
    "GinsoKey",
    "ForlornKey",
    "HoruKey",
    "Water",
    "Wind",
    "TPGlades",
    "TPGrove",
    "TPSwamp",
    "TPGrotto",
    "TPGinso",
    "TPValley",
    "TPForlorn",
    "TPSorrow",
    "TPHoru",
    "TPBlackroot",
    "Health",
    "Energy",
    "Ability",
    "Keystone",
    "Mapstone",
    "Free",
    "Open",
    "OpenWorld",
    "Keysanity",
    "GladesPoolKeys",
    "LowerSpiritCavernsKeys",
    "GrottoKeys",
    "SwampKeys",
    "UpperSpiritCavernsKeys",
    "LowerGinsoKeys",
    "UpperGinsoKeys",
    "MistyKeys",
    "ForlornKeys",
    "LowerSorrowKeys",
    "MidSorrowKeys",
    "UpperSorrowKeys"
]

# Enemy tags live after "--", so a reader that stops there sees the line untagged.
# "--@ <expr>" ends a path, conn or pickup line; "--@?" means the same, unreviewed.
TAG_MARKS = ("--@", "--@?")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# a set's word, maybe with one filter: (Ndbash), N or more double bashes there; (Nchase), (Nsight), (Nrange), (Nhop),
# birds that chase, frogs that see, worms and elementals that shoot from, fronkeys that hop N or more
_WORD = re.compile(r"^[A-Za-z][A-Za-z0-9]*(\([1-9][0-9]*(dbash|chase|sight|range|hop)\))?$")
# a tag whose conditions multiply past this many branches is refused
_MAX_BRANCHES = 256


def _cut(tokens):
    """Tokens up to the first that starts a comment."""
    return next((tokens[:j] for j, t in enumerate(tokens) if t[:2] == "--"), tokens)


STRAY_MARK = "ignoring a later --@: a line takes one tag, before any -- note"


def _stray_mark(tokens):
    return any(t[:3] == "--@" for t in tokens)


def _parse_tag(tokens):
    """Tokens after --@ -> (branches, None) or (None, error). A term is (name, words), or (cond, None)."""
    if not tokens:
        return None, "an empty tag"
    branches, branch = [], []
    for token in tokens + ["|"]:
        if token == "|":
            if not branch:
                return None, "a side of | is empty"
            branches.append(branch)
            branch = []
            continue
        if "|" in token:
            return None, "`%s`: put spaces around |" % token
        name, colon, words = token.partition(":")
        if not _NAME.match(name):
            return None, "`%s` is not a name" % token
        if not colon:
            branch.append((name, None))
            continue
        words = words.split("+")
        if not all(_WORD.match(w) for w in words):
            return None, ("`%s`: a set is words joined with +, each maybe ending in a filter like (3dbash), (45chase), "
                          "(25sight) or (40range)" % token)
        branch.append((name, tuple(words)))
    return branches, None


def tag_and(a, b):
    """Both tags, as one: every pairing of their branches."""
    out = []
    for x, y in product(a, b):
        branch = tuple(dict.fromkeys(x + y))
        if branch not in out:
            out.append(branch)
    return tuple(out)


def _spell_out(words, sets):
    """A set's words with each --@set among them as the words it stands for. Raises ValueError."""
    out = []
    for word in words:
        name, paren, _ = word.partition("(")
        if name in sets and paren:
            raise ValueError("`%s`: %s is a --@set, which takes no filter" % (word, name))
        out += sets.get(name, (word,))
    return tuple(dict.fromkeys(out))


def _expand_tags(contents, raw_conds, raw_tags):
    """Every tag as branches of (name, words) atoms, with each condition and each named set standing in for its own."""
    names, conds, sets = contents["enemy"]["names"], contents["enemy"]["conds"], contents["enemy"]["sets"]

    def expand(branches, seen):
        out = []
        for branch in branches:
            acc = ((),)
            for name, words in branch:
                if words is not None:
                    if name in raw_conds:
                        raise ValueError("`%s` is a --@cond, which takes no set" % name)
                    if name not in names:
                        raise ValueError("`%s` has no --@name" % name)
                    acc = tag_and(acc, (((name, _spell_out(words, sets)),),))
                    continue
                if name in names:
                    raise ValueError("`%s` needs a set, as in %s:vanilla" % (name, name))
                if name not in raw_conds:
                    raise ValueError("`%s` is neither a --@name nor a --@cond" % name)
                if name in seen:
                    raise ValueError("`%s` refers to itself" % name)
                acc = tag_and(acc, expand(raw_conds[name][0], seen | {name}))
                if len(acc) > _MAX_BRANCHES:
                    raise ValueError("more than %d branches" % _MAX_BRANCHES)
            out += [b for b in acc if b not in out]
        return tuple(out)

    for name, (branches, line) in raw_conds.items():
        try:
            conds[name] = expand(branches, {name})
        except ValueError as e:
            _parseerror(line, "ignoring --@cond %s: %s" % (name, e))
    expanded = OrderedDict()
    for key, (branches, line) in raw_tags.items():
        try:
            expanded[key] = expand(branches, frozenset())
        except ValueError as e:
            _parseerror(line, "ignoring an enemy tag: %s" % e)
    return expanded


def _declare(tokens, line, contents, raw_conds):
    """A --@name, --@cond or --@set line."""
    names, sets = contents["enemy"]["names"], contents["enemy"]["sets"]
    body = _cut(tokens[1:])
    if _stray_mark(tokens[1 + len(body):]):
        _parseerror(line, STRAY_MARK)
    tokens = tokens[:1] + body
    name = tokens[1] if len(tokens) > 1 else ""
    if not _NAME.match(name):
        _parseerror(line, "ignoring %s with no name" % tokens[0])
        return
    if name in names or name in raw_conds or name in sets:
        _parseerror(line, "ignoring a second declaration of `%s`" % name)
        return
    if tokens[0] == "--@name":
        try:
            if len(tokens) != 6:
                raise ValueError
            names[name] = " ".join(str(int(t)) for t in tokens[2:])
        except ValueError:
            _parseerror(line, "ignoring --@name %s: it takes the placement's guid, four numbers" % name)
        return
    if tokens[0] == "--@set":
        words = tokens[3].split("+") if len(tokens) == 4 and tokens[2] == "=" else []
        # its name is a word in a tag's set, so it takes letters and digits only
        if not words or not all(_WORD.match(w) for w in [name] + words):
            _parseerror(line, "ignoring --@set %s: write --@set %s = <words joined with +>" % (name, name))
            return
        try:
            sets[name] = _spell_out(words, sets)
        except ValueError as e:
            _parseerror(line, "ignoring --@set %s: %s" % (name, e))
        return
    if len(tokens) < 4 or tokens[2] != "=":
        _parseerror(line, "ignoring --@cond %s: write --@cond %s = <tag>" % (name, name))
        return
    branches, err = _parse_tag(tokens[3:])
    if err:
        _parseerror(line, "ignoring --@cond %s: %s" % (name, err))
        return
    raw_conds[name] = (branches, line)


def _record_tag(contents, raw_tags, key, branches, draft, line):
    if key in raw_tags:
        # a conn named twice in one home: both its lines' tags hold
        branches = [x + y for x, y in product(raw_tags[key][0], branches)]
    raw_tags[key] = (branches, line)
    if draft:
        contents["enemy"]["drafts"].append((line, key[0], key[1]))


def _attach_tags(contents, expanded):
    """conn["enemy"]: each path's tag, the conn line's joined in, or None; conn["enemy_free"]: a pathless conn's."""
    for home, target in dict.fromkeys((home, target) for home, target, _ in expanded):
        conn = contents["homes"][home]["conns"][target]
        conn_tag = expanded.get((home, target, None))
        tags = []
        for k in range(len(conn["paths"])):
            tag = expanded.get((home, target, k))
            if conn_tag is not None:
                tag = conn_tag if tag is None else tag_and(conn_tag, tag)
            tags.append(tag)
        if any(tag is not None for tag in tags):
            conn["enemy"] = tags
        if not conn["paths"] and conn_tag is not None:
            conn["enemy_free"] = conn_tag


def tag_text(tag):
    """A tag in branches, written as areas.ori says it."""
    return " | ".join(" ".join("%s:%s" % (name, "+".join(words)) for name, words in branch) for branch in tag)


def get_areas(areas_ori_path="", verbose=False):
    if areas_ori_path == "":
        dir_path = path.dirname(path.realpath(__file__))
        return ori_load_file("%s/areas.ori" % dir_path, verbose)
    else:
        return ori_load_file(areas_ori_path, verbose)

def ori_load_file(fn, verbose=False):
    with open(fn, 'r') as f:
        lines = f.readlines()

    return ori_load(lines, verbose)


def ori_load(lines, verbose=False):
    global _VERBOSE
    _VERBOSE = verbose

    contents = OrderedDict([
        ('locs', OrderedDict()),
        ('homes', OrderedDict()),
        # names: --@name -> guid; sets: --@set -> its words; conds: --@cond -> its tag; drafts: (line, home, target) per --@? tag
        ('enemy', OrderedDict([('names', OrderedDict()), ('sets', OrderedDict()), ('conds', OrderedDict()), ('drafts', [])])),
    ])
    context_home = None
    context_conn = None
    raw_conds = OrderedDict()
    # (home, target, path index, or None for the conn line) -> (branches, line)
    raw_tags = OrderedDict()
    i = 0

    while i < len(lines):
        tokens = lines[i].split()
        i += 1

        # "--" starts a comment
        if len(tokens) == 0:
            continue
        if tokens[0] in ("--@name", "--@cond", "--@set"):
            _declare(tokens, i, contents, raw_conds)
            continue
        if tokens[0][:2] == "--":
            if tokens[0][:3] == "--@":
                _parseerror(i, "ignoring an enemy tag with no path, conn or pickup line to end")
            continue

        enemy_tag = None
        for j in range(len(tokens)):
            if tokens[j][:2] == "--":
                rest = tokens[j + 1:]
                if tokens[j] in TAG_MARKS:
                    body = _cut(rest)
                    rest = rest[len(body):]
                    enemy_tag, err = _parse_tag(body)
                    if err:
                        _parseerror(i, "ignoring an enemy tag: %s" % err)
                    elif tokens[j] == "--@?":
                        enemy_draft = True
                    else:
                        enemy_draft = False
                elif tokens[j][:3] == "--@":
                    _parseerror(i, "ignoring `%s`: a tag is --@ then a space" % tokens[j])
                if _stray_mark(rest):
                    _parseerror(i, STRAY_MARK)
                tokens = tokens[:j]
                break

        if enemy_tag and tokens[0][-1:] == ":" and tokens[0][:-1] not in ("pickup", "conn"):
            _parseerror(i, "ignoring an enemy tag on a %s line" % tokens[0])
            enemy_tag = None

        if tokens[0][-1:] == ":":
            type_marker = tokens[0][:-1]

            if type_marker == "loc":
                context_home = None
                context_conn = None

                if len(tokens) < 7:
                    _parseerror(i, "ignoring loc definition with too few fields (name, X, Y, original item, difficulty, zone)")
                    continue

                name = tokens[1]
                if name in contents["homes"]:
                    _parsefatal(i, "cannot use the same name `%s` for both a pickup location and a home!" % name)
                    return None

                if name in contents["locs"]:
                    _parseerror(i, "ignoring duplicate loc definition for `%s`" % name)
                    continue

                if len(tokens) > 7:
                    _parsewarn(i, "ignoring extra fields in loc definition for `%s`" % name)

                x = tokens[2]
                y = tokens[3]
                item = tokens[4]
                difficulty = tokens[5]
                zone = tokens[6]

                contents["locs"][name] = OrderedDict([
                    ('x', x),
                    ('y', y),
                    ('item', item),
                    ('difficulty', difficulty),
                    ('zone', zone)
                ])
            elif type_marker == "home":
                context_home = None
                context_conn = None

                if len(tokens) < 2:
                    _parseerror(i, "ignoring home definition with too few fields (name)")
                    continue

                name = tokens[1]
                if name in contents["locs"]:
                    _parsefatal(i, "cannot use the same name `%s` for both a pickup location and a home!" % name)
                    return None

                if name in contents["homes"]:
                    _parseerror(i, "ignoring duplicate home definition for `%s`" % name)
                    continue
                else:
                    contents["homes"][name] = OrderedDict([
                        ('conns', OrderedDict())
                    ])

                if len(tokens) > 2:
                    _parsewarn(i, "ignoring extra fields in home definition for `%s`" % name)

                context_home = name
            elif type_marker == "pickup" or type_marker == "conn":
                if not context_home:
                    _parseerror(i, "ignoring %s connection with no active home" % type_marker)
                    continue

                context_conn = None

                if len(tokens) < 2:
                    _parseerror(i, "ignoring %s connection in home `%s` with too few fields (name)" % (type_marker, context_home))
                    continue

                name = tokens[1]
                if name in contents["homes"][context_home]["conns"]:
                    _parsewarn(i, "combining duplicate %s connection for `%s` in same home `%s`" % (type_marker, name, context_home))
                else:
                    contents["homes"][context_home]["conns"][name] = OrderedDict([
                        ("type", type_marker),
                        ("paths", []),
                        # each path's line up to its comment, single spaced
                        ("words", [])
                    ])

                if len(tokens) > 2:
                    _parsewarn(i, "ignoring extra fields in %s connection for `%s` in home `%s`" % (type_marker, name, context_home))

                context_conn = name
                if enemy_tag:
                    _record_tag(contents, raw_tags, (context_home, name, None), enemy_tag, enemy_draft, i)
        else:
            # no type marker: a logic path
            valid = True

            if tokens[0] not in _DIFFICULTIES:
                _parseerror(i, "ignoring logic path with unknown difficulty %s" % tokens[0])
                valid = False

            if valid and not context_home:
                _parseerror(i, "ignoring logic path with no active home")
                valid = False

            if valid and not context_conn:
                _parseerror(i, "ignoring logic path with no active connection")
                valid = False

            has_health = False
            has_ability = False
            has_mapstone = False
            tags = []
            health = 0
            ability = 0

            if valid:
                output_tokens = []
                for j in range(1, len(tokens)):
                    req = tokens[j]
                    if "=" in req:
                        (req, count) = req.split("=")

                        if int(count) == 0:
                            _parseerror(i, "ignoring logic path with invalid count requirement %s" % tokens[j])
                            valid = False
                            break
                    if (req not in _REQS) and (req not in _TAGS):
                        _parseerror(i, "ignoring logic path with unknown requirement %s" % tokens[j])
                        valid = False
                        break

                    if req == "Health":
                        has_health = True
                        health = int(count);
                    elif req == "Ability":
                        has_ability = True
                        if int(count) > ability:
                            ability = int(count);
                    elif req == "Mapstone":
                        has_mapstone = True
                        output_tokens.append("Mapstone")
                    elif req in _TAGS:
                        bundled_skills = _TAGS_SKILLS[req]
                        for bundled_skill in bundled_skills:
                            if bundled_skill not in output_tokens:
                                output_tokens.append(bundled_skill)
                        bundled_ability = _TAGS_ABILITY[req]
                        if bundled_ability > 0:
                            has_ability = True
                            if bundled_ability > ability:
                                ability = bundled_ability
                    else:
                        if tokens[j] not in output_tokens:
                            output_tokens.append(tokens[j])

                if has_ability:
                    output_tokens.append("Ability=" + str(ability))
                if has_health:
                    output_tokens.append("Health=" + str(health))

            if not valid:
                continue

            path_tags = get_path_tags(tokens)
            
            if (tokens[0] == "casual") and (has_ability == True):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has an ability point count but is in casual" % (tokens[0], context_home, context_conn))
            if (tokens[0] == "standard") and (has_ability == True) and (ability > 3):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has an ability > 3 but is in standard" % (tokens[0], context_home, context_conn))
            if (tokens[0] == "expert") and (has_ability == True) and (ability > 6):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has an ability > 6 but is in expert" % (tokens[0], context_home, context_conn))
            
            if (tokens[0] == "casual") and (has_health == True) and (health > 3):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has a health > 3 but is in casual" % (tokens[0], context_home, context_conn))
            if (tokens[0] == "standard") and (has_health == True) and (health > 4):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has a health > 4 but is in standard" % (tokens[0], context_home, context_conn))
            if (tokens[0] == "expert") and (has_health == True) and (health > 7):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has a health > 7 but is in expert" % (tokens[0], context_home, context_conn))
            
            if (tokens[0] == "casual") and ("Lure" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has Lure." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard"]) and ("DoubleBash" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has DoubleBash." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard"]) and ("GrenadeJump" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has GrenadeJump." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard", "expert"]) and ("ChargeFlameBurn" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has ChargeFlameBurn." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard"]) and ("ChargeDash" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has ChargeDash." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard"]) and ("RocketJump" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has RocketJump." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual"]) and ("AirDash" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has AirDash." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard", "expert"]) and ("TripleJump" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has TripleJump." % (tokens[0], context_home, context_conn))
            if (tokens[0] in ["casual", "standard", "expert"]) and ("UltraDefense" in tokens):
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has UltraDefense." % (tokens[0], context_home, context_conn))

            # FIXME Do we want warnings for cases where Abilities with energy cost are listed but don't have energy values?
            
            # a tag listed alongside a skill it already bundles (GrenadeJump + Grenade)
            for tag in _TAGS_SKILLS.keys():
                if tag in tokens:
                    for skill in _TAGS_SKILLS[tag]:
                        if skill in tokens:
                            _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) has both %s and %s" % (tokens[0], context_home, context_conn, tag, skill))

            if context_conn[-3:] == "Map" and not has_mapstone:
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) is missing a mapstone requirement" % (tokens[0], context_home, context_conn))
            elif context_conn[-3:] != "Map" and has_mapstone:
                _parsewarn(i, "`%s` logic path (from: `%s` to: `%s`) incorrectly has a mapstone requirement" % (tokens[0], context_home, context_conn))

            conn = contents["homes"][context_home]["conns"][context_conn]
            paths = conn["paths"]
            if enemy_tag:
                _record_tag(contents, raw_tags, (context_home, context_conn, len(paths)), enemy_tag, enemy_draft, i)
            paths.append((path_tags, ) + tuple(output_tokens))
            conn["words"].append(" ".join(tokens))

    _attach_tags(contents, _expand_tags(contents, raw_conds, raw_tags))

    connected = {
        "SunkenGladesRunaway": True
    }

    for area in contents["homes"].keys():
        for target in contents["homes"][area]["conns"].keys():
            connected[target] = True
            conn_type = contents["homes"][area]["conns"][target]["type"]
            if conn_type == "pickup" and target in contents["homes"]:
                _parsewarn(0, "home `%s` is connected from home `%s` with type `pickup` (should be `conn`)" % (target, area))
            elif conn_type == "conn" and target in contents["locs"]:
                _parsewarn(0, "pickup location `%s` is connected from `%s` with type `conn` (should be `pickup`)" % (target, area))

    for loc in contents["locs"].keys():
        if loc not in connected:
            _parsewarn(0, "pickup location `%s` is not connected from any home" % loc)

    for home in contents["homes"].keys():
        if home not in connected:
            if not home.endswith("Warp"):
                _parsewarn(0, "home `%s` is not connected from any home!" % home)

    # conns to homes that don't exist
    for area in contents["homes"].keys():
        for target in contents["homes"][area]["conns"].keys():
            conn_type = contents["homes"][area]["conns"][target]["type"]
            if conn_type == "conn":
                if target not in contents["homes"].keys():
                    _parsewarn(0, "Area %s has connection to target %s but that area doesn't exist." % (area, target))


    return contents





if __name__ == "__main__":
    import sys
    fn = sys.argv[1]
    ori_load_file(fn, True)
