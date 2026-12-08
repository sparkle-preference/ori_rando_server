"""Corners, Neighbors and Balance: how a report settles them, and where a dealt board puts them.

Run from the repo root:  python -m unittest test.bingo_meta_squares_test -v
"""
import random
import unittest

from bingo import BingoGenerator
from models import CORNERS, SYMMETRY_PAIRS, BingoCard, lines_by_index, touching
from test.ndb_base import NdbTestCase
from test.strategies.bingo import UpdateGame, quiet_logs, stub_player_txns

SOLO = {"roster": [[1]], "lockout": False, "goal": ("squares", 25), "metas": {}}
DIFFICULTIES = ("easy", "normal", "hard")


def count_card(name, square, target):
    return BingoCard(name=name, goal_type="multi", goal_method="count", target=target, square=square, meta=True)


def balance(square, *lines):
    return BingoCard(name="Balance", goal_type="bool", square=square, meta=True, lines=list(lines))


def game_with(*cards):
    game = UpdateGame(SOLO)
    for card in cards:
        game.bgd.board[card.square] = card
    return game


def held(game):
    return {c.square for c in game.bgd.board if c.completed_by}


def ruled(board, held):
    """The meta squares whose own rule holds on a board held like this."""
    out = set()
    for c in board:
        if c.name == "Corners":
            ok = sum(i in held for i in CORNERS) >= c.target
        elif c.name == "Neighbors":
            ok = sum(i in held for i in touching(c.square)) >= c.target
        elif c.name == "Activate Squares":
            ok = (any if c.goal_method == "or" else all)(int(s["name"]) in held for s in c.subgoals)
        elif c.name == "Balance":
            ok = len({sum(i in held for i in lines_by_index[line]) for line in c.lines}) == 1
        elif c.name in SYMMETRY_PAIRS:
            ok = all((a in held) == (b in held) for a, b in SYMMETRY_PAIRS[c.name])
        else:
            continue
        if ok:
            out.add(c.square)
    return out


def dealt_game(seed, difficulty, discovery=0):
    """A dealt meta board's meta squares where it put them, over bool squares a report can fill."""
    cards = BingoGenerator.get_cards(random.Random(seed), 25, rando=seed % 2 == 0, difficulty=difficulty,
                                     meta=True, discovery=discovery)
    return game_with(*[c for c in cards if c.meta])


class MetaUpdateTestCase(NdbTestCase):
    def setUp(self):
        super().setUp()
        quiet_logs(self)
        stub_player_txns(self)

    def test_corners_wants_its_count_of_corners(self):
        game = game_with(count_card("Corners", 12, 3))
        game.report(1, {0, 4, 6, 7})
        self.assertEqual(held(game), {0, 4, 6, 7})
        self.assertEqual(game.players[1].bingo_prog[12].count, 2)
        game.report(1, {0, 4, 6, 7, 24})
        self.assertEqual(held(game), {0, 4, 6, 7, 24, 12})
        self.assertEqual(game.bgd.teams[0].score, 6)

    def test_neighbors_counts_only_the_squares_beside_it(self):
        game = game_with(count_card("Neighbors", 2, 2))
        game.report(1, {1, 6, 8, 12})
        self.assertEqual(held(game), {1, 6, 8, 12})
        game.report(1, {1, 6, 8, 12, 7})
        self.assertEqual(held(game), {1, 6, 8, 12, 7, 2})

    def test_balance_holds_while_its_lines_match(self):
        game = game_with(balance(12, "Row 1", "Row 5"))
        game.report(1, set())
        self.assertEqual(held(game), {12})
        game.report(1, {0})
        self.assertEqual(held(game), {0})
        game.report(1, {0, 23})
        self.assertEqual(held(game), {0, 23, 12})

    def test_balance_settles_before_a_symmetry_square_reads_it(self):
        game = game_with(balance(10, "Row 1", "Row 5"), BingoCard(name="VertSym", goal_type="bool", square=12, meta=True))
        game.report(1, {0, 4})
        self.assertEqual(held(game), {0, 4, 12})
        game.report(1, {0, 4, 20, 24})
        self.assertEqual(held(game), {0, 4, 20, 24, 10})

    def test_a_dealt_board_follows_its_rules_as_it_fills(self):
        for seed in range(60):
            game = dealt_game(seed, DIFFICULTIES[seed % 3], discovery=3 * (seed % 2))
            metas = {c.square for c in game.bgd.board if c.meta}
            order = [i for i in range(25) if i not in metas]
            random.Random(seed).shuffle(order)
            for n in range(0, len(order) + 1, 3):
                game.report(1, set(order[:n]))
                self.assertEqual(held(game) & metas, ruled(game.bgd.board, held(game)), (seed, n))

    def test_a_dealt_board_can_be_blacked_out(self):
        for seed in range(300):
            game = dealt_game(seed, DIFFICULTIES[seed % 3], discovery=3 * (seed % 2))
            game.report(1, {c.square for c in game.bgd.board if not c.meta})
            self.assertEqual(held(game), set(range(25)), seed)
            self.assertEqual(game.bgd.teams[0].blackout_place, 1, seed)


if __name__ == "__main__":
    unittest.main()
