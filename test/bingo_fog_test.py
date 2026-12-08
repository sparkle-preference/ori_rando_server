"""Fog: which squares a board starts with hidden.

Run from the repo root:  python -m unittest test.bingo_fog_test -v
"""
import unittest

from models import BingoCard, pick_fog_squares, touching


class FogTestCase(unittest.TestCase):
    def board(self, early=(), names=None):
        names = names or {}
        return [BingoCard(name=names.get(i, "S%d" % i), square=i, early=i in early) for i in range(25)]

    def test_a_pick_is_the_count_asked_for_and_the_same_every_time(self):
        board = self.board(early={0, 12})
        for count in (1, 5, 24):
            picks = pick_fog_squares(board, "seed", count)
            self.assertEqual((len(picks), len(set(picks))), (count, count))
            self.assertEqual(pick_fog_squares(board, "seed", count), picks)
        self.assertNotEqual(pick_fog_squares(board, "seed", 5), pick_fog_squares(board, "other", 5))

    def test_fog_keeps_off_the_squares_beside_an_early_one(self):
        early = {0, 4, 12}
        beside = {i for e in early for i in touching(e)}
        for seed in range(50):
            self.assertFalse(set(pick_fog_squares(self.board(early), seed, 8)) & beside, seed)

    def test_fog_goes_beside_the_fewest_early_squares_it_can(self):
        early = {6, 8, 16, 18}
        beside = {i: len(early & set(touching(i))) for i in range(25)}
        free = {i for i in range(25) if not beside[i]}
        picks = set(pick_fog_squares(self.board(early), "seed", len(free) + 2))
        self.assertTrue(free <= picks)
        self.assertEqual({beside[i] for i in picks - free}, {1})

    def test_a_square_held_from_the_start_is_never_fogged_and_keeps_fog_off_its_sides(self):
        board = self.board(names={7: "VertSym", 11: "HorizSym", 3: "Balance"})
        self.assertEqual(pick_fog_squares(board, "seed", 25), [i for i in range(25) if i not in (3, 7, 11)])
        sides = {i for held in (3, 7, 11) for i in touching(held)}
        self.assertFalse(set(pick_fog_squares(board, "seed", 6)) & sides)


if __name__ == "__main__":
    unittest.main()
