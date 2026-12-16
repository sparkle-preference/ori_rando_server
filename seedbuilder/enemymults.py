"""The //EnemyMults= line: `hp/dmg` per placement in table order; a set side replaces zone scaling and the
//Enemies= range, a blank one keeps them."""
import math

from seedbuilder.enemyroll import table

META_PREFIX = "//EnemyMults="


def value_of(text):
    """A multiplier as the line writes it, or None for a blank; ValueError for anything else."""
    if text == "":
        return None
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(text)
    return value


def mults_of(line):
    """The multipliers on an //EnemyMults= line made against this table, else None."""
    if not isinstance(line, str) or not line.startswith(META_PREFIX):
        return None
    version, _, body = line[len(META_PREFIX):].partition(":")
    t = table()
    entries = body.split(",")
    if version != t["version"] or len(entries) != len(t["placements"]):
        return None
    mults = []
    try:
        for entry in entries:
            if entry == "":
                mults.append(None)
                continue
            hp, slash, dmg = entry.partition("/")
            if not slash:
                return None
            pair = [value_of(hp), value_of(dmg)]
            mults.append(pair if pair != [None, None] else None)
    except ValueError:
        return None
    return mults if any(mults) else None


def meta_line(mults):
    def side(v):
        return "" if v is None else "%g" % v
    return META_PREFIX + table()["version"] + ":" + ",".join("" if m is None else side(m[0]) + "/" + side(m[1]) for m in mults)
