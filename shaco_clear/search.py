"""Three ways to look for the fastest clear, and the steps that polish what they find."""
from __future__ import annotations

from heapq import nsmallest
from math import log
from random import Random

from .data import CAMPS
from .rules import Rules
from .setups import WHOLE, Space, features
from .simulator import Setup, simulate
from .trees import BoostedTrees


class Book:
    """Simulates clears, remembers them, and stops when the budget is used up."""

    def __init__(self, rules: Rules, budget: float = float("inf")):
        self.rules = rules
        self.budget = budget
        self.times: dict = {}
        self.curve: list = []  # (simulations so far, best time so far), one entry per improvement
        self.best = None

    @property
    def open(self) -> bool:
        return len(self.times) < self.budget

    def time(self, setup: Setup) -> float:
        """The time of a simulated clear."""
        if setup not in self.times:
            if not self.open:
                raise RuntimeError("the budget is used up")
            # Rounded, so that two ways to play the same clear also have exactly the same time.
            self.times[setup] = time = round(simulate(setup, self.rules).time, 6)
            if self.best is None or time < self.times[self.best]:
                self.best = setup
                self.curve.append((len(self.times), time))
        return self.times[setup]

    def fastest(self, number: int) -> list:
        return nsmallest(number, self.times, key=lambda setup: (self.times[setup], setup))


def random_search(book: Book, rng: Random, space: Space = WHOLE) -> None:
    while book.open:
        book.time(space.random(rng))


def local_search(book: Book, rng: Random, space: Space = WHOLE, patience: int = 80) -> None:
    """Change one decision at a time and keep what is not slower. Start again after too many failures."""
    while book.open:
        here = space.random(rng)
        time, failures = book.time(here), 0
        while book.open and failures < patience:
            there = space.change(here, rng)
            new = there not in book.times
            other = book.time(there)
            failures = 0 if other < time else failures + 1
            if other <= time and (new or other < time):
                here, time = there, other


def model_search(book: Book, rng: Random, space: Space = WHOLE, rounds: int = 6, choice: int = 25) -> None:
    """Learn from the clears so far, guess the time of many new setups, and simulate the most promising.

    Each round simulates one in `choice` of the setups that the model looked at.
    """
    first = min(space.size, max(20, int(book.budget * 0.15)))
    while book.open and len(book.times) < first:
        book.time(space.random(rng))
    size = max(1, -(-(int(book.budget) - len(book.times)) // rounds))
    while book.open:
        candidates = _candidates(book, rng, space, choice * size)
        if not candidates:
            return
        guesses = learn(book, rng).predict([features(setup, book.rules) for setup in candidates])
        for setup in _promising(candidates, guesses, size):
            if book.open:
                book.time(setup)


def learn(book: Book, rng: Random) -> BoostedTrees:
    """Fit the trees to every clear in the book. The logarithm makes them careful where clears are fast."""
    fastest = book.times[book.best]
    table = [features(setup, book.rules) for setup in book.times]
    return BoostedTrees(seed=rng.randrange(2**32)).fit(table, [log(time - fastest + 4) for time in book.times.values()])


def distinct(book: Book, number: int) -> list:
    """The fastest clears with different times. Setups with the same time are the same clear in practice."""
    found: dict = {}
    for setup in book.fastest(10 * number):
        found.setdefault(book.times[setup], setup)
    return list(found.values())[:number]


def _candidates(book: Book, rng: Random, space: Space, pool: int) -> list:
    """New setups to guess: most are small changes of the fastest clears so far, the rest are random."""
    parents = distinct(book, 25)
    found: dict = {}
    for _ in range(4 * pool):
        if len(found) >= pool:
            break
        if rng.random() < 0.2:
            setup = space.random(rng)
        else:
            setup = rng.choice(parents)
            for _ in range(rng.choice((1, 1, 2, 3))):
                setup = space.change(setup, rng)
        if setup not in book.times:
            found[setup] = None
    return list(found)


def _promising(candidates: list, guesses: list, size: int) -> list:
    """The best guesses, but spread out: few with the same order, and none that the model cannot tell apart."""
    limit = max(1, size // 7)
    picked, orders, seen = [], {}, set()
    for i in sorted(range(len(candidates)), key=lambda i: (guesses[i], i)):
        order = (candidates[i].side, candidates[i].order)
        if len(picked) < size and guesses[i] not in seen and orders.get(order, 0) < limit:
            picked.append(candidates[i])
            seen.add(guesses[i])
            orders[order] = orders.get(order, 0) + 1
    return picked


def polish(book: Book, setup: Setup, space: Space = WHOLE) -> Setup:
    """Take the best single change again and again, until none of them helps. Then drop what is useless."""
    while True:
        best = min(space.changes(setup), key=lambda other: (book.time(other), other))
        if book.time(best) < book.time(setup):
            setup = best
            continue
        shorter = tidy(book, setup, space)
        if shorter == setup:
            return setup
        setup = shorter


def tidy(book: Book, setup: Setup, space: Space = WHOLE) -> Setup:
    """Drop every box and every Smite camp that does not make the clear faster, and plan no box early in vain."""

    def with_boxes(camp: str, change: int) -> tuple:
        return tuple(number + change * (camp == other) for other, number in zip(CAMPS, setup.later))

    simpler = [setup._replace(smite=tuple(camp for camp in setup.smite if camp != out)) for out in setup.smite]
    simpler += [setup._replace(later=with_boxes(camp, -1)) for camp in CAMPS]
    first, second = setup.early
    for camp, early in zip(setup.order, ((first - 1, second), (first, second - 1))):
        simpler.append(setup._replace(early=early))
        simpler.append(setup._replace(early=early, later=with_boxes(camp, 1)))
    for other in simpler:
        if space.holds(other) and book.time(other) <= book.time(setup):
            return tidy(book, other, space)
    return setup


def improve(book: Book, setup: Setup, space: Space = WHOLE) -> Setup:
    """Polish a clear, and then once more for every other choice of two or three early boxes.

    A polish changes one decision at a time. It rarely gets to other early boxes, because those only pay if the
    later boxes and Smite change with them. So here each choice first gets the plan around it that suits it.
    With one early box or none, nothing else has to change, so a polish gets there on its own.
    """
    found = [polish(book, setup, space)]
    for early in space.early:
        if early != found[0].early and sum(early) > 1:
            found.append(polish(book, found[0]._replace(early=early), space._replace(early=(early,))))
    return polish(book, min(found, key=lambda setup: (book.time(setup), setup)), space)


def find(book: Book, rng: Random, space: Space, budget: int, quick: bool = False) -> Setup:
    """The whole method: a search with the model, then a polish of what it found.

    A quick one only polishes the fastest clear. A normal one takes the fastest clears of two different orders,
    and improves the better one of them.
    """
    search = Book(book.rules, budget)
    model_search(search, rng, space)
    book.times.update(search.times)
    if quick:
        return polish(book, search.best, space)
    orders: dict = {}
    for setup in search.fastest(len(search.times)):
        orders.setdefault(setup.order, setup)
    polished = [polish(book, setup, space) for setup in list(orders.values())[:2]]
    return improve(book, min(polished, key=lambda setup: (book.time(setup), setup)), space)
