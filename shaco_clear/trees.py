"""Gradient-boosted regression trees, written from scratch with the standard library.

Each tree is small and is fitted to what the trees before it still get wrong. The first guess is the
plain mean of the targets and is never shrunk, so the model cannot drift away from the data.

Inside, every target is a whole number of small units. Sums of whole numbers are exact, so the same
data give the same trees on every computer.
"""
from __future__ import annotations

from bisect import bisect_left
from itertools import compress
from math import fsum, sqrt
from operator import itemgetter
from random import Random

UNITS = 2**20  # in 1


class BoostedTrees:
    def __init__(self, trees=80, rate=0.18, depth=3, smallest=4, columns=0.35, rows=0.7, bins=24, seed=0):
        self.trees, self.rate, self.depth, self.smallest = trees, rate, depth, smallest
        self.columns, self.rows, self.bins, self.seed = columns, rows, bins, seed
        self.start = 0
        self.forest: list = []

    def fit(self, table: list, targets: list) -> BoostedTrees:
        if not table or len(table) != len(targets):
            raise ValueError("the table and the targets must have the same number of rows, at least one")
        rng = Random(self.seed)
        width = len(table[0])
        units = [round(target * UNITS) for target in targets]
        self.start = round(sum(units) / len(units))
        self.forest = []
        left = [unit - self.start for unit in units]
        cuts = [self._cuts(sorted({row[c] for row in table})) for c in range(width)]
        # In a coded column every value is replaced by the number of cuts below it.
        coded = [[bisect_left(cuts[c], row[c]) for row in table] for c in range(width)]
        usable = [c for c in range(width) if cuts[c]]
        if not usable:
            return self
        some_rows = max(min(len(table), 2 * self.smallest), round(self.rows * len(table)))
        some_columns = max(1, round(self.columns * len(usable)))
        for _ in range(self.trees):
            chosen = rng.sample(range(len(table)), some_rows)
            tree = self._grow(chosen, left, coded, cuts, rng.sample(usable, some_columns), self.depth)
            self.forest.append(tree)
            left = [rest - step for rest, step in zip(left, self._steps(tree, table))]
        return self

    def predict(self, table: list) -> list:
        guesses = [self.start] * len(table)
        for tree in self.forest:
            guesses = [guess + step for guess, step in zip(guesses, self._steps(tree, table))]
        return [guess / UNITS for guess in guesses]

    def _cuts(self, values: list) -> list:
        """Places to split a column: between neighbouring values, or evenly spread if there are many."""
        between = [(a + b) / 2 for a, b in zip(values, values[1:])]
        if len(between) <= self.bins:
            return between
        return [between[len(between) * number // self.bins] for number in range(self.bins)]

    def _grow(self, chosen, left, coded, cuts, columns, depth):
        """A tree is a whole number (a leaf) or (column, cut, tree for smaller values, tree for the rest)."""
        rest = [left[i] for i in chosen]
        total, size = sum(rest), len(rest)
        best = (0.0, None, None)
        if depth and size >= 2 * self.smallest:
            pick = itemgetter(*chosen)
            for column in columns:
                gain, code = self._best_cut(pick(coded[column]), len(cuts[column]) + 1, rest, total, size)
                if gain > best[0]:
                    best = (gain, column, code)
        _, column, code = best
        if column is None:
            return round(self.rate * total / (size + 1))
        codes = coded[column]
        low = [i for i in chosen if codes[i] <= code]
        high = [i for i in chosen if codes[i] > code]
        return (
            column,
            cuts[column][code],
            self._grow(low, left, coded, cuts, columns, depth - 1),
            self._grow(high, left, coded, cuts, columns, depth - 1),
        )

    def _best_cut(self, codes, groups, rest, total, size) -> tuple:
        """The cut of one column that lowers the squared error most, as (gain, code)."""
        if groups == 2:
            count = sum(codes)
            if not self.smallest <= count <= size - self.smallest:
                return 0.0, None
            high = sum(compress(rest, codes))
            low = total - high
            return high * high / count + low * low / (size - count) - total * total / size, 0
        sums, counts = [0] * groups, [0] * groups
        for code, value in zip(codes, rest):
            sums[code] += value
            counts[code] += 1
        best, low, count = (0.0, None), 0, 0
        for code in range(groups - 1):
            low += sums[code]
            count += counts[code]
            if self.smallest <= count <= size - self.smallest and counts[code]:
                high = total - low
                gain = low * low / count + high * high / (size - count) - total * total / size
                if gain > best[0]:
                    best = (gain, code)
        return best

    @staticmethod
    def _steps(tree, table) -> list:
        steps = []
        for row in table:
            node = tree
            while node.__class__ is tuple:
                node = node[2] if row[node[0]] <= node[1] else node[3]
            steps.append(node)
        return steps


# ---- how good are the guesses ---------------------------------------------------------------------


def mean_error(guesses: list, truth: list) -> float:
    """The mean distance between guess and truth."""
    return fsum(abs(a - b) for a, b in zip(guesses, truth)) / len(truth)


def ranks(values: list) -> list:
    """The rank of each value, where equal values share the mean of their ranks."""
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for i in range(start, end + 1):
            result[order[i]] = (start + end) / 2 + 1
        start = end + 1
    return result


def rank_correlation(first: list, second: list) -> float:
    """Spearman's rank correlation: 1 means the same order, 0 means no relation."""
    a, b = ranks(first), ranks(second)
    middle = (len(a) + 1) / 2
    above = fsum((x - middle) * (y - middle) for x, y in zip(a, b))
    below = sqrt(fsum((x - middle) ** 2 for x in a) * fsum((y - middle) ** 2 for y in b))
    return above / below if below else 0.0
