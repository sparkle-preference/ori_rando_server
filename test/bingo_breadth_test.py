"""Breadth: a count over the zone pickup counters, read from the int goals the client already posts.

Run from the repo root:  python -m unittest test.bingo_breadth_test -v
"""
import random
import unittest

from bingo import BREADTH_ZONES, ZONE_NEEDS, BingoGenerator, BreadthGoal
from models import BingoCard
from test.ndb_base import NdbTestCase
from test.strategies.bingo import UPDATE_GID, UpdateGame, quiet_logs, stub_player_txns

SOLO = {"roster": [[1]], "lockout": False, "goal": ("squares", 25), "metas": {}}
SQUARE = 12


def fixed(n):
    func = lambda: n
    func.min = func.max = n
    return func


def breadth(each, zones, square=SQUARE):
    card = BreadthGoal(fixed(each), fixed(zones)).to_card(random.Random(1))
    card.square = square
    return card


def game_with(*cards):
    game = UpdateGame(SOLO)
    for card in cards:
        game.bgd.board[card.square] = card
    return game


def post(game, **zones):
    """Player 1 reports these pickup counts by zone, and no bool square done."""
    data = {"S%d" % i: {"value": False} for i in range(25)}
    data.update({"PickupsIn%s" % zone: {"value": count} for zone, count in zones.items()})
    game.bgd.update(data, 1, UPDATE_GID)


def goals(game):
    """{group: its names} as the goals line deals them; the lone goals are under ""."""
    line = game.bgd.goals_line(1)
    assert line.startswith("Goals") and line.endswith("\n"), line
    return {name: set(subs.split(",")) for name, _, subs in (part.partition(":") for part in line[len("Goals"):-1].split("/"))}


class BreadthCardTestCase(unittest.TestCase):
    def test_the_card_counts_every_zone_at_the_same_number(self):
        card = breadth(3, 7)
        self.assertEqual((card.goal_type, card.goal_method, card.target), ("multi", "count", 7))
        self.assertEqual([(s["name"], s["disp_name"], s["target"]) for s in card.subgoals],
                         [("PickupsIn%s" % zone, zone, 3) for zone in BREADTH_ZONES])
        self.assertTrue(card.counts_ints())

    def test_the_heading_says_how_many_in_how_many(self):
        self.assertEqual(breadth(3, 7).disp_name, "Collect 3 pickups in 7 different zones")
        self.assertEqual(breadth(1, 8).disp_name, "Collect a pickup in 8 different zones")

    def test_few_pickups_take_at_least_seven_zones(self):
        self.assertEqual([breadth(each, 6).target for each in (1, 2, 3)], [7, 7, 6])
        self.assertEqual(breadth(2, 9).target, 9)

    def test_more_zones_than_are_free_owe_the_dungeons(self):
        free = len([zone for zone in BREADTH_ZONES if zone not in ZONE_NEEDS])
        self.assertEqual(breadth(4, free).needs, set())
        self.assertEqual(breadth(4, free + 1).needs, set(ZONE_NEEDS.values()))

    def test_boards_deal_it_inside_their_ranges(self):
        ranges = {"easy": ((1, 3), (6, 8)), "normal": ((2, 5), (7, 10)), "hard": ((4, 8), (9, 11))}
        for difficulty, ((low, high), (fewest, most)) in ranges.items():
            seen = set()
            for seed in range(120):
                cards = BingoGenerator.get_cards(random.Random("%s%s" % (difficulty, seed)), 25, rando=True, difficulty=difficulty)
                dealt = [c for c in cards if c.name == "Breadth"]
                self.assertLessEqual(len(dealt), 1)
                for card in dealt:
                    (each,) = {s["target"] for s in card.subgoals}
                    seen.add((each, card.target))
                    self.assertTrue(low <= each <= high and fewest <= card.target <= most, (difficulty, each, card.target))
                    self.assertTrue(each > 2 or card.target >= 7, (difficulty, each, card.target))
            self.assertEqual({each for each, _ in seen}, set(range(low, high + 1)), difficulty)

    def test_other_count_cards_are_not_read_as_int_counters(self):
        plain = BingoCard(name="G", goal_type="multi", goal_method="count", target=2)
        named = BingoCard(name="G", goal_type="multi", goal_method="and", subgoals=[{"name": "a", "target": 3}])
        self.assertFalse(plain.counts_ints())
        self.assertFalse(named.counts_ints())


class BreadthUpdateTestCase(NdbTestCase):
    def setUp(self):
        super().setUp()
        quiet_logs(self)
        stub_player_txns(self)

    def progress(self, game):
        return game.players[1].bingo_prog[SQUARE]

    def test_a_zone_counts_once_it_reaches_the_number(self):
        game = game_with(breadth(3, 2))
        post(game, Glades=3, Grove=2)
        self.assertEqual((self.progress(game).count, self.progress(game).completed), (1, False))
        self.assertEqual(self.progress(game).completed_subgoals, ["PickupsInGlades"])
        post(game, Glades=3, Grove=5)
        self.assertEqual((self.progress(game).count, self.progress(game).completed), (2, True))
        self.assertEqual(game.bgd.board[SQUARE].completed_by, [1])

    def test_a_zone_never_counts_past_its_number(self):
        game = game_with(breadth(3, 2))
        post(game, Glades=40)
        self.assertEqual(self.progress(game).sub_counts[:2], [3, 0])
        self.assertEqual(self.progress(game).count, 1)

    def test_a_zone_the_game_never_reported_counts_nothing(self):
        game = game_with(breadth(1, 7))
        post(game)
        self.assertEqual(self.progress(game).sub_counts, [0] * len(BREADTH_ZONES))
        self.assertEqual((self.progress(game).count, self.progress(game).completed), (0, False))

    def test_the_board_shows_each_zones_count(self):
        game = game_with(breadth(3, 2))
        post(game, Glades=1, Horu=7)
        shown = game.payload()["cards"][SQUARE]["progress"][1]
        self.assertEqual(shown["sub_counts"], dict({"PickupsIn%s" % zone: 0 for zone in BREADTH_ZONES},
                                                   PickupsInGlades=1, PickupsInHoru=3))
        self.assertEqual((shown["count"], shown["subgoals"]), (1, ["PickupsInHoru"]))

    def test_no_other_square_shows_zone_counts(self):
        game = game_with(breadth(3, 2))
        post(game, Glades=1)
        self.assertNotIn("sub_counts", game.payload()["cards"][0]["progress"][1])

    def test_a_lower_count_takes_the_square_back_on_its_second_report(self):
        game = game_with(breadth(3, 2))
        post(game, Glades=3, Grove=3)
        post(game, Glades=3, Grove=2)
        self.assertEqual(game.bgd.board[SQUARE].completed_by, [1])
        post(game, Glades=3, Grove=2)
        self.assertEqual(game.bgd.board[SQUARE].completed_by, [])


class BreadthGoalsLineTestCase(NdbTestCase):
    def setUp(self):
        super().setUp()
        quiet_logs(self)

    def test_the_zones_are_dealt_as_int_goals(self):
        dealt = goals(game_with(breadth(3, 7)))
        self.assertNotIn("Breadth", dealt)
        self.assertLessEqual({"PickupsIn%s-3" % zone for zone in BREADTH_ZONES}, dealt[""])

    def test_a_zone_card_on_the_board_keeps_the_higher_target(self):
        grotto = BingoCard(name="PickupsInGrotto", goal_type="int", target=24, square=3)
        swamp = BingoCard(name="PickupsInSwamp", goal_type="int", target=2, square=4)
        for cards in ([breadth(3, 7, square=0), grotto, swamp], [grotto, swamp, breadth(3, 7, square=20)]):
            lone = goals(game_with(*cards))[""]
            self.assertEqual({goal for goal in lone if goal.startswith("PickupsIn")},
                             {"PickupsIn%s-3" % zone for zone in BREADTH_ZONES if zone != "Grotto"} | {"PickupsInGrotto-24"})


if __name__ == "__main__":
    unittest.main()
