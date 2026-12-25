import unittest
from math import fsum
from random import Random

from shaco_clear.trees import BoostedTrees, mean_error, rank_correlation


def table(number, seed):
    """Random rows: two numbers, a yes or no, and a category as three yes or no columns."""
    rng = Random(seed)
    rows = []
    for _ in range(number):
        kind = rng.randrange(3)
        rows.append([rng.uniform(0, 10), rng.uniform(0, 10), rng.randrange(2)] + [int(kind == other) for other in range(3)])
    return rows


def known(row):
    """A bend, a step that depends on another column, and a category without any order."""
    a, b, flag, first, second, _ = row
    return 200 + abs(a - 5) * 4 + (12 if flag and b > 6 else 0) + (7 if second else -9 if first else 0)


class TheLearner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.train, cls.test = table(600, 1), table(200, 2)
        cls.truth = [known(row) for row in cls.test]
        cls.model = BoostedTrees(seed=1).fit(cls.train, [known(row) for row in cls.train])
        cls.guesses = cls.model.predict(cls.test)

    def test_it_learns_a_known_function(self):
        mean = fsum(self.truth) / len(self.truth)
        plain = mean_error([mean] * len(self.truth), self.truth)
        self.assertLess(mean_error(self.guesses, self.truth), plain / 6)
        self.assertGreater(rank_correlation(self.guesses, self.truth), 0.97)

    def test_the_first_guess_is_the_plain_mean(self):
        """The old model pulled its base value towards zero, so every guess was seconds too fast."""
        targets = [known(row) for row in self.train]
        untrained = BoostedTrees(trees=0).fit(self.train, targets).predict(self.test)
        self.assertAlmostEqual(untrained[0], fsum(targets) / len(targets), places=4)
        self.assertLess(abs(fsum(self.guesses) / len(self.guesses) - fsum(self.truth) / len(self.truth)), 1)

    def test_the_same_seed_gives_the_same_model(self):
        targets = [known(row) for row in self.train]
        self.assertEqual(BoostedTrees(seed=1).fit(self.train, targets).predict(self.test), self.guesses)
        self.assertNotEqual(BoostedTrees(seed=2).fit(self.train, targets).predict(self.test), self.guesses)

    def test_a_table_needs_one_target_for_each_row(self):
        for rows, targets in ((self.train, [1.0]), ([], [])):
            with self.assertRaises(ValueError):
                BoostedTrees().fit(rows, targets)

    def test_a_constant_stays_a_constant(self):
        guesses = BoostedTrees().fit(self.train, [42.0] * len(self.train)).predict(self.test[:5])
        self.assertEqual(guesses, [42.0] * 5)


class TheMeasures(unittest.TestCase):
    def test_mean_error(self):
        self.assertAlmostEqual(mean_error([1, 2, 6], [2, 2, 3]), 4 / 3)

    def test_rank_correlation(self):
        self.assertAlmostEqual(rank_correlation([1, 2, 3, 4], [10, 20, 30, 400]), 1)
        self.assertAlmostEqual(rank_correlation([4, 3, 2, 1], [10, 20, 30, 400]), -1)
        # Ranks 1, 2.5, 2.5, 4 against 1, 2, 3, 4: the squared distances add up to 0.5.
        self.assertAlmostEqual(rank_correlation([1, 5, 5, 9], [1, 2, 3, 4]), 0.9486832980505138)


if __name__ == "__main__":
    unittest.main()
