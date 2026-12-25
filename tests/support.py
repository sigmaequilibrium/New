"""What several tests share."""
from __future__ import annotations

from functools import cache
from random import Random
from unittest import mock

from shaco_clear import data, search, study
from shaco_clear.rules import Rules
from shaco_clear.setups import WHOLE
from shaco_clear.simulator import Setup, simulate

DOC = data.load()
RULES = Rules(DOC)
# The smallest run that still fills every part of the report.
TINY = study.QUICK._replace(budget=30, train=60, test=40, runs=2, run_budget=40, small_runs=1, small_budget=40)


def rules(changes: dict) -> Rules:
    """The rules with some values of the data file replaced."""
    return Rules(data.with_changes(DOC, changes))


def random_setups(number: int, seed: int = 1) -> list:
    rng = Random(seed)
    return [WHOLE.random(rng) for _ in range(number)]


def one_camp(camp: str, early: int = 0, later: int = 0, smite: bool = False) -> Setup:
    """A plan that ends after its first camp."""
    boxes = tuple(later * (camp == other) for other in data.CAMPS)
    return Setup("blue", (camp,), (early, 0), boxes, "WQE", (camp,) if smite else ())


def times(result, kind: str, camp: str = None) -> list:
    """When something happened in a recorded clear, at one camp or anywhere."""
    return [event.time for event in result.events if event.kind == kind and camp in (None, event.camp)]


PLAYED: dict = {}  # the time of every setup that findings() plays under the normal rules


@cache
def findings() -> study.Findings:
    """With this seed the tiny search misses the best clear, and the checks after it have to find it."""

    def noted(setup, rules):
        result = simulate(setup, rules)
        if rules is RULES:
            PLAYED[setup] = result.time
        return result

    with mock.patch.object(search, "simulate", noted):
        return study.run(RULES, TINY, seed=3)
