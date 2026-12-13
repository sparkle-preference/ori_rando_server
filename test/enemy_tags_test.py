"""Enemy tags in areas.ori: the parser."""
import contextlib
import io
import os
import re
import unittest

from seedbuilder.oriparse import ori_load, ori_load_file

ROOT = os.path.join(os.path.dirname(__file__), "..")
AREAS = os.path.join(ROOT, "seedbuilder", "areas.ori")
SORROW_FROG = "231932468 1174285858 -1762338914 546944876"      # fastSpitterEnemy under the Sorrow map altar
SORROW_BIRD = "-2027281667 1291259843 -346251342 -1538442279"   # the bird to its right
VALLEY_FRONKEY = "-1646319111 1117944670 -1885352537 39044319"  # Valley entry; a drop slime there hangs


def parse(text):
    """(meta, [ERROR] lines) for areas.ori text."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        meta = ori_load(text.splitlines(True), True)
    return meta, [l for l in out.getvalue().splitlines() if l.startswith("[ERROR]") or l.startswith("[FATAL]")]


TINY = """loc: Cell 0 0 EC1 1 Glades
--@name Fronkey %s
--@name Frog %s
--@name Bird %s
--@cond Wall = Frog:vanilla | Bird:bash
home: SunkenGladesRunaway
	pickup: Cell --@ Fronkey:Fronkeys
	conn: Ledge
		casual Bash --@ Fronkey:bash
		casual Stomp
	conn: Shelf --@ Wall
		casual Climb
		expert Glide --@ Frog:Frogs
home: Ledge
home: Shelf
""" % (VALLEY_FRONKEY, SORROW_FROG, SORROW_BIRD)


class Parser(unittest.TestCase):
    def test_names_conds_and_tags(self):
        meta, errors = parse(TINY)
        self.assertEqual(errors, [])
        enemy = meta["enemy"]
        self.assertEqual(enemy["names"]["Frog"], SORROW_FROG)
        self.assertEqual(enemy["conds"]["Wall"], ((("Frog", ("vanilla",)),), (("Bird", ("bash",)),)))
        conns = meta["homes"]["SunkenGladesRunaway"]["conns"]
        # a pathless pickup keeps no paths; its tag rides beside them
        self.assertEqual(conns["Cell"]["paths"], [])
        self.assertEqual(conns["Cell"]["enemy_free"], ((("Fronkey", ("Fronkeys",)),),))
        self.assertEqual(conns["Ledge"]["enemy"], [((("Fronkey", ("bash",)),),), None])
        # the conn line's tag holds on every path, and a cond stands in for its branches
        self.assertEqual(conns["Shelf"]["enemy"], [
            ((("Frog", ("vanilla",)),), (("Bird", ("bash",)),)),
            ((("Frog", ("vanilla",)), ("Frog", ("Frogs",))), (("Bird", ("bash",)), ("Frog", ("Frogs",)))),
        ])

    def test_old_readers_see_todays_file(self):
        tagged, _ = parse(TINY)
        plain, _ = parse("\n".join(re.sub(r"\s--.*$", "", l) for l in TINY.splitlines() if not l.startswith("--")))
        for home, info in plain["homes"].items():
            for target, conn in info["conns"].items():
                self.assertEqual(tagged["homes"][home]["conns"][target]["paths"], conn["paths"], (home, target))
        self.assertFalse(any("enemy" in c or "enemy_free" in c for h in plain["homes"].values() for c in h["conns"].values()))

    def test_drafts_are_listed(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@? Fronkey:bash"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["enemy"]["drafts"], [(9, "SunkenGladesRunaway", "Ledge")])

    def test_a_note_after_the_tag_stays_a_comment(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:bash -- thrown at the floor"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0], ((("Fronkey", ("bash",)),),))

    def test_mistakes_are_errors_and_leave_the_path_untagged(self):
        for bad, why in (("--@Fronkey:bash", "a tag is --@ then a space"),
                         ("--@ Fronkey:bash|Frog:vanilla", "spaces around |"),
                         ("--@ Nobody:bash", "has no --@name"),
                         ("--@ Fronkey", "needs a set"),
                         ("--@ Wall:vanilla", "takes no set"),
                         ("--@ Fronkey:bash |", "empty"),
                         ("--@ Fronkey:ba-sh", "words joined with +"),
                         ("--@", "empty tag")):
            meta, errors = parse(TINY.replace("--@ Fronkey:bash", bad))
            self.assertEqual(len(errors), 1, (bad, errors))
            self.assertIn(why, errors[0], bad)
            ledge = meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]
            self.assertEqual(len(ledge["paths"]), 2, bad)
            self.assertNotIn("enemy", ledge, bad)

    def test_a_word_may_end_in_a_double_bash_count(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys(3dbash)+Rhinos"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0],
                         ((("Fronkey", ("Fronkeys(3dbash)", "Rhinos")),),))
        for bad in ("Fronkeys(0dbash)", "Fronkeys(dbash)", "Fronkeys(3hp)", "Fronkeys(3dbash)(2dbash)", "(3dbash)",
                    "Fronkeys/db3", "Fronkeys(3dbash", "Fronkeys(3 dbash)"):
            _, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:" + bad))
            self.assertEqual(len(errors), 1, bad)
            self.assertIn("a filter like (3dbash), (45chase), (25sight) or (40range)", errors[0], bad)

    def test_a_word_may_end_in_a_chase_a_sight_a_shooting_range_or_a_hop(self):
        meta, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys(10hop)+Birds(45chase)+Frogs(25sight)+Worms(40range)"))
        self.assertEqual(errors, [])
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0],
                         ((("Fronkey", ("Fronkeys(10hop)", "Birds(45chase)", "Frogs(25sight)", "Worms(40range)")),),))
        for bad in ("Birds(0chase)", "Birds(chase)", "Birds(45chase)(2dbash)", "Birds(2dbash)(45chase)", "Birds(45reach)",
                    "Birds/chase45", "Frogs(25Sight)", "Worms(40range)(25sight)"):
            _, errors = parse(TINY.replace("--@ Fronkey:bash", "--@ Fronkey:" + bad))
            self.assertEqual(len(errors), 1, bad)
            self.assertIn("a filter like (3dbash), (45chase), (25sight) or (40range)", errors[0], bad)

    def test_a_named_set_stands_for_its_words(self):
        sets = "--@set Shooters = Spiders+floatTurretEnemyFire\n--@set Fliers = Birds+Shooters+Fish(3dbash)\n"
        meta, errors = parse(sets + TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Fronkeys+Fliers").replace("Bird:bash", "Bird:Shooters+Birds"))
        self.assertEqual(errors, [])
        fliers = ("Birds", "Spiders", "floatTurretEnemyFire", "Fish(3dbash)")
        self.assertEqual(meta["enemy"]["sets"], {"Shooters": fliers[1:3], "Fliers": fliers})
        self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"]["enemy"][0], ((("Fronkey", ("Fronkeys",) + fliers),),))
        self.assertEqual(meta["enemy"]["conds"]["Wall"][1], (("Bird", fliers[1:3] + ("Birds",)),))
        for bad, why in (("--@set Shooters = Spiders\n--@set Shooters = Birds", "second declaration"),
                         ("--@set Shooters", "words joined with +"), ("--@set Shooters = Spiders Birds", "words joined with +"),
                         ("--@set Shooters = Spi-ders", "words joined with +"), ("--@set Far_shooters = Spiders", "words joined with +"),
                         ("--@set Shooters = Spiders\n--@set Far = Shooters(40range)", "takes no filter")):
            _, errors = parse(bad + "\n" + TINY)
            self.assertEqual(len(errors), 1, (bad, errors))
            self.assertIn(why, errors[0], bad)
        _, errors = parse("--@set Shooters = Spiders\n" + TINY.replace("--@ Fronkey:bash", "--@ Fronkey:Shooters(3dbash)"))
        self.assertIn("takes no filter", errors[0])

    def test_a_second_tag_or_one_after_a_note_is_an_error(self):
        for line, kept in (("--@ Fronkey:bash --@ Frog:vanilla", ((("Fronkey", ("bash",)),),)),
                           ("-- thrown at the floor --@ Frog:vanilla", None)):
            meta, errors = parse(TINY.replace("--@ Fronkey:bash", line))
            self.assertEqual(len(errors), 1, (line, errors))
            self.assertIn("a line takes one tag", errors[0])
            self.assertEqual(meta["homes"]["SunkenGladesRunaway"]["conns"]["Ledge"].get("enemy", [None])[0], kept, line)

    def test_declarations_are_checked(self):
        for line, why in (("--@cond Late = Frog:vanilla --@ Bird:bash", "a line takes one tag"),
                          ("--@name Toad 1 2 3", "four numbers"),
                          ("--@name Toad 1 2 3 x", "four numbers"),
                          ("--@name Wall 1 2 3 4", "second declaration"),
                          ("--@cond Loop = Loop", "refers to itself"),
                          ("--@cond Bare Frog:vanilla", "--@cond Bare = <tag>"),
                          ("--@ Frog:vanilla", "no path, conn or pickup")):
            _, errors = parse(TINY.replace("home: Ledge\n", line + "\nhome: Ledge\n"))
            self.assertTrue(any(why in e for e in errors), (line, errors))

    def test_a_tag_on_a_home_line_is_refused(self):
        _, errors = parse(TINY.replace("home: Ledge", "home: Ledge --@ Frog:vanilla"))
        self.assertIn("on a home: line", errors[0])

    def test_the_real_file_parses_without_errors(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ori_load_file(AREAS, True)
        errors = [l for l in out.getvalue().splitlines() if l.startswith("[ERROR]") or l.startswith("[FATAL]")]
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
