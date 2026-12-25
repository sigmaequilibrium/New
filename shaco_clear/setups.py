"""The search space: every way to plan the clear, how to change a plan, and how to describe it in numbers."""
from __future__ import annotations

from itertools import combinations, permutations, product
from math import factorial
from typing import NamedTuple

from .data import CAMPS, SIDES
from .simulator import Setup

# Boxes placed before the camps appear: (at the first camp, at the second camp). The first box is
# possible at 0:25 and the cooldown is 15 s, so three is the most that can matter.
EARLY = tuple((first, second) for second in range(3) for first in range(4 - second))
# Boxes placed at a camp once you get there. A third one would come 30 s into the fight.
LATER = (0, 1, 2)
# Jack in the Box always comes first, because only it can be used before the camps appear.
SKILLS = ("WQE", "WQW", "WQQ", "WEQ", "WEW", "WEE")
# The second charge of Smite comes at 2:18 and the third at 3:48, so two camps at most.
SMITES = tuple(marked for number in range(3) for marked in combinations(CAMPS, number))


class Space(NamedTuple):
    """The choices for each decision."""

    sides: tuple = SIDES
    opening: tuple = ()  # the camps that have to come first. The order of the others is free.
    early: tuple = EARLY
    later: tuple = LATER
    skills: tuple = SKILLS
    smites: tuple = SMITES

    @property
    def size(self) -> int:
        orders = factorial(len(self._free()))
        boxes = len(self.early) * len(self.later) ** len(CAMPS)
        return len(self.sides) * orders * boxes * len(self.skills) * len(self.smites)

    def all(self):
        """Every setup. Only sensible for a small space."""
        orders = [self.opening + rest for rest in permutations(self._free())]
        plans = product(self.later, repeat=len(CAMPS))
        for parts in product(self.sides, orders, self.early, plans, self.skills, self.smites):
            yield Setup(*parts)

    def holds(self, setup: Setup) -> bool:
        return (
            setup.order[: len(self.opening)] == self.opening
            and set(setup.later) <= set(self.later)
            and all(getattr(setup, kind) in self._choices(kind) for kind in ("side", "early", "skills", "smite"))
        )

    def random(self, rng) -> Setup:
        """Any setup, each with the same chance."""
        order = self._free()
        rng.shuffle(order)
        return Setup(
            rng.choice(self.sides),
            self.opening + tuple(order),
            rng.choice(self.early),
            tuple(rng.choice(self.later) for _ in CAMPS),
            rng.choice(self.skills),
            rng.choice(self.smites),
        )

    def change(self, setup: Setup, rng) -> Setup:
        """The same setup with one decision changed at random."""
        kinds = ["order", "order"]
        kinds += ["later"] * 2 if len(self.later) > 1 else []
        kinds += [name for name in ("early", "skills", "smite") if len(self._choices(name)) > 1]
        kinds += ["side"] if len(self.sides) > 1 and rng.random() < 0.3 else []
        kind = rng.choice(kinds)
        if kind == "order":
            i, j = rng.sample(range(len(self.opening), len(CAMPS)), 2)
            return setup._replace(order=(_swapped if rng.random() < 0.5 else _moved)(setup.order, i, j))
        if kind == "later":
            i = rng.randrange(len(CAMPS))
            return _with_later(setup, i, rng.choice([number for number in self.later if number != setup.later[i]]))
        return setup._replace(**{kind: rng.choice([c for c in self._choices(kind) if c != getattr(setup, kind)])})

    def changes(self, setup: Setup) -> list:
        """Every setup that differs in one decision."""
        found = {}
        for i, j in permutations(range(len(self.opening), len(CAMPS)), 2):
            found[setup._replace(order=_swapped(setup.order, i, j))] = None
            found[setup._replace(order=_moved(setup.order, i, j))] = None
        for i, number in product(range(len(CAMPS)), self.later):
            found[_with_later(setup, i, number)] = None
        for i, j in permutations(range(len(CAMPS)), 2):  # one box less here, one more there
            less, more = setup.later[i] - 1, setup.later[j] + 1
            if less in self.later and more in self.later:
                found[_with_later(_with_later(setup, i, less), j, more)] = None
        for kind in ("early", "skills", "smite", "side"):
            for choice in self._choices(kind):
                found[setup._replace(**{kind: choice})] = None
        found.pop(setup, None)
        return list(found)

    def _free(self) -> list:
        return [camp for camp in CAMPS if camp not in self.opening]

    def _choices(self, kind: str) -> tuple:
        return {"side": self.sides, "early": self.early, "skills": self.skills, "smite": self.smites}[kind]


WHOLE = Space()


def _swapped(order: tuple, i: int, j: int) -> tuple:
    changed = list(order)
    changed[i], changed[j] = changed[j], changed[i]
    return tuple(changed)


def _moved(order: tuple, i: int, j: int) -> tuple:
    changed = list(order)
    changed.insert(j, changed.pop(i))
    return tuple(changed)


def _with_later(setup: Setup, i: int, number: int) -> Setup:
    return setup._replace(later=setup.later[:i] + (number,) + setup.later[i + 1 :])


# ---- what the learner sees ---------------------------------------------------------------------

_PAIRS = tuple(combinations(range(len(CAMPS)), 2))
_NUMBER = {camp: number for number, camp in enumerate(CAMPS)}
FEATURES = (
    ["red map side", "walk between the camps", "walk between the camps with Deceive"]
    + [f"place of {camp} in the order" for camp in CAMPS]
    + [f"{CAMPS[a]} next to {CAMPS[b]}" for a, b in _PAIRS]
    + ["early boxes at the first camp", "early boxes at the second camp"]
    + [f"early boxes at {camp}" for camp in CAMPS]
    + [f"later boxes at {camp}" for camp in CAMPS]
    + [f"later boxes at camp number {place + 1}" for place in range(len(CAMPS))]
    + ["later boxes in total"]
    + ["Deceive at level 2", "Deceive by level 3", "Two-Shiv Poison by level 3", "two ranks of Jack in the Box"]
    + [f"Smite at {camp}" for camp in CAMPS]
    + ["number of Smite camps", "place of the first Smite camp", "place of the last Smite camp"]
)


def features(setup: Setup, rules) -> list:
    """A setup as numbers. Camps and skills become yes or no columns, never a made-up order."""
    order = [_NUMBER[camp] for camp in setup.order]
    place = [0] * len(CAMPS)
    for position, camp in enumerate(order):
        place[camp] = position
    legs = [rules.legs[setup.side, a, b] for a, b in zip(setup.order, setup.order[1:])]
    early = [0] * len(CAMPS)
    early[order[0]], early[order[1]] = setup.early
    smites = sorted(place[_NUMBER[camp]] for camp in setup.smite)
    return (
        [int(setup.side == "red"), sum(leg[0] for leg in legs), sum(min(leg[0], leg[1] + leg[2]) for leg in legs)]
        + place
        + [int(abs(place[a] - place[b]) == 1) for a, b in _PAIRS]
        + list(setup.early)
        + early
        + list(setup.later)
        + [setup.later[camp] for camp in order]
        + [sum(setup.later)]
        + [int(setup.skills[1] == "Q"), int("Q" in setup.skills), int("E" in setup.skills), int(setup.skills[2] == "W")]
        + [int(camp in setup.smite) for camp in CAMPS]
        + [len(smites), smites[0] if smites else -1, smites[-1] if smites else -1]
    )
