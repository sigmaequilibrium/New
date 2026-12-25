"""The whole study: find the fastest clear, then test how far it can be trusted."""
from __future__ import annotations

import copy
from bisect import bisect_left
from itertools import permutations, product
from math import exp, fsum, log
from random import Random
from typing import NamedTuple

from .data import CAMPS, SIDES, DataError, entry, value, with_changes
from .rules import Rules
from .search import Book, find, improve, local_search, model_search, polish, random_search
from .setups import EARLY, LATER, SKILLS, SMITES, WHOLE, Space, features
from .simulator import Result, Setup, simulate
from .trees import BoostedTrees, mean_error, rank_correlation

METHODS = {"model": model_search, "local": local_search, "random": random_search}
SLOW = 0.1  # seconds that a fairly quick player loses before every attack, box and throw
LONGER = 3  # local search also runs with this many times the clears, which takes about as long as the model


class Plan(NamedTuple):
    """How much work a run does."""

    quick: bool
    budget: int  # simulated clears for the six searches, one from each camp
    train: int  # random clears that the learner is tested on: how many it sees
    test: int  # and how many it has to guess
    runs: int  # how often each method runs in the comparison, with one starting camp after the other
    run_budget: int  # simulated clears for each of those runs
    small: Space  # a space small enough to try everything
    small_runs: int
    small_budget: int


# The brute-force check has to be small: every order, but few choices for the rest.
_SMALL = Space(
    sides=("blue",),
    early=((2, 0), (0, 2)),
    later=(1,),
    skills=("WQW",),
    smites=(("Gromp", "Red Buff"), ("Blue Buff", "Raptors")),
)
FULL = Plan(
    quick=False,
    budget=1200,
    train=1000,
    test=400,
    runs=12,
    run_budget=200,
    small=_SMALL,
    small_runs=5,
    small_budget=200,
)
QUICK = Plan(
    quick=True,
    budget=360,
    train=200,
    test=100,
    runs=2,
    run_budget=80,
    small=_SMALL._replace(early=((2, 0),), smites=(("Gromp", "Red Buff"),)),
    small_runs=2,
    small_budget=50,
)


class Learner(NamedTuple):
    train: int
    test: int
    error: float  # mean distance between guess and simulation, in seconds
    plain_error: float  # the same for always guessing the mean
    correlation: float  # rank correlation on all held-out clears
    fast_correlation: float  # the same on the fastest quarter of them
    points: list  # (simulated time, guess)


class Race(NamedTuple):
    budget: int
    finals: dict  # method -> the best time of each run
    longer: list  # the same for local search with LONGER times the clears
    curves: dict  # method -> the mean best time after each simulated clear


class Rank(NamedTuple):
    what: str
    size: int
    rank: int  # 1 means that nothing in this space is faster
    best: float


class Small(NamedTuple):
    space: Space
    time: float  # the fastest clear in it
    budget: int
    found: list  # (time, rank) of the best clear of each run


class WhatIf(NamedTuple):
    what: str
    changes: dict  # item of the data file -> its new value
    time: float  # the recommended clear under the changed rules
    change: float  # how much slower that is
    better: Setup  # the fastest plan we found for the changed rules. It can be the recommended one.
    gain: float  # what that plan saves on top


class Guide(NamedTuple):
    """The best clear with the opening of the guide, to compare with what the guide says about it."""

    clear: Result
    slow: float  # its time if SLOW seconds are lost before every attack, box and throw
    raptor: float | None  # what the early boxes leave of the big raptor. None if it does not walk to Shaco.
    stronger: int | None  # how many percent more damage boxes need to fit the guide. None if nothing in reach fits.
    fitted: float  # the time of this clear with such boxes


class Wobble(NamedTuple):
    """The best clears from all camps, played again with walks that are wrong by up to one pixel of the map picture."""

    tried: int
    least: float  # how far the time of the best clear moves, down
    most: float  # and up
    first: int  # how often no good clear from another camp is faster


class Walks(NamedTuple):
    """Random clears played again with longer walks."""

    share: float  # how much longer every walk is
    tried: int
    faster: int  # how many clears end earlier all the same
    most: float  # and by how much at most


class Findings(NamedTuple):
    seed: int
    plan: Plan
    rules: Rules
    simulated: int  # different setups played under the normal rules, the checks of the method included
    alone: float  # the best time of the search before those checks
    best: Result
    starts: list  # the best clear found from each camp, fastest first
    other_side: Result
    guide: Guide
    wobble: Wobble
    walks: Walks
    ranks: list
    small: Small
    learner: Learner
    race: Race
    what_ifs: list

    @property
    def good_clears(self) -> list:
        """The best clear from each camp and on the other map side, fastest first. One clear can be both."""
        different = {result.setup: result for result in self.starts + [self.other_side]}
        return sorted(different.values(), key=lambda result: result.time)


def run(rules: Rules, plan: Plan, seed: int, say=lambda text: None) -> Findings:
    book = Book(rules)  # every clear that is played under the normal rules, whatever for
    each = max(1, plan.budget // len(CAMPS))
    say(f"Searching {WHOLE.size:,} setups with {each} simulated clears from each starting camp")
    for camp in CAMPS:
        find(book, Random(f"start at {camp} {seed}"), Space(opening=(camp,)), each, plan.quick)
    find(book, Random(f"guide {seed}"), _guide_space(rules), each, plan.quick)
    (first,) = book.fastest(1)
    alone = book.time(first)
    if alone >= rules.give_up:
        raise DataError(f"With these values no clear gets done. For example, Shaco was {simulate(first, rules).reason}.")

    say(f"Trying all {plan.small.size:,} setups of a small space")
    small = check_small(book, plan, seed)
    say(f"Testing the learner on {plan.test} clears that it has not seen")
    learner = check_learner(book, plan, Random(f"learner {seed}"))
    say(f"Comparing the model with local and random search, {plan.runs} runs of {plan.run_budget} clears each")
    race = compare(book, plan, seed)

    say("Ranking the fastest clear among its neighbours")
    best, starts, other_side, guided, ranks = settle(book, plan)
    walks = check_walks(book, Random(f"learner {seed}"), plan.train)  # the same clears that the learner has seen
    say("Changing the assumptions one at a time")
    guide = follow_guide(rules, guided)
    changes = what_ifs(rules.doc)
    if guide.stronger:
        more = f"{abs(guide.stronger)}% {'more' if guide.stronger > 0 else 'less'}"
        changes.append((f"Boxes deal {more} damage, which fits the guide", box_damage(rules.doc, guide.stronger)))
    changed = change_rules(rules, best, starts + [guided] + by_route(book, 20), changes, plan)

    def play(setup):
        return simulate(setup, rules, record=True)

    return Findings(
        seed=seed,
        plan=plan,
        rules=rules,
        simulated=len(book.times),
        alone=alone,
        best=play(best),
        starts=[play(setup) for setup in sorted(starts, key=book.time)],
        other_side=play(other_side),
        guide=guide,
        wobble=check_pixels(rules, best, starts, Random(f"walks {seed}")),
        walks=walks,
        ranks=ranks,
        small=small,
        learner=learner,
        race=race,
        what_ifs=changed,
    )


def settle(book: Book, plan: Plan) -> tuple:
    """The best clear, the best from each camp, on the other side and with the guide's opening, and the ranks.

    Looking for them plays more clears, and one of those can be faster. So this goes on until a round
    plays no new clear. Then each answer is the fastest of its kind in the whole book.
    """
    played = 0
    while len(book.times) > played:
        played = len(book.times)
        best = _top(book, WHOLE, plan)
        starts = [best if camp == best.order[0] else _top(book, Space(opening=(camp,)), plan) for camp in CAMPS]
        other_side = _top(book, Space(sides=(_mirrored(best).side,)), plan)
        guide = _top(book, _guide_space(book.rules), plan)
        ranks = [_rank(book, what, setups, best) for what, setups in slices(best, plan)]
        for setup in by_route(book, 5 if plan.quick else 10):  # one can be faster with other boxes or another Smite
            polish(book, setup)
    return best, starts, other_side, guide, ranks


def _top(book: Book, space: Space, plan: Plan) -> Setup:
    """The fastest clear played so far in a part of the space, made better as far as that goes inside it.

    The same plan on the other map side is a good start for a second try, because the ways differ only a little.
    """

    def speed(setup: Setup) -> tuple:
        return book.time(setup), setup

    fastest = min(filter(space.holds, book.times), key=speed)
    if plan.quick:
        return polish(book, fastest, space)
    found = improve(book, fastest, space)
    if space.holds(_mirrored(found)):
        found = min(found, improve(book, _mirrored(found), space), key=speed)
    return found


def by_route(book: Book, number: int) -> list:
    """The fastest clear on each of the fastest routes."""
    found: dict = {}
    for setup in book.fastest(len(book.times)):
        if len(found) < number:
            found.setdefault(setup.order, setup)
    return list(found.values())


def _mirrored(setup: Setup) -> Setup:
    """The same plan on the other map side."""
    return setup._replace(side=SIDES[1 - SIDES.index(setup.side)])


def check_pixels(rules: Rules, best: Setup, starts: list, rng: Random, tries: int = 200) -> Wobble:
    """Play the best clears from all camps again with every way wrong by up to one pixel of the map picture.

    First all ways are a pixel too short, then all are a pixel too long. After that each has its own random error.
    """
    off, time = rules.doc["map"]["pixel"], simulate(best, rules).time
    moved, first = [], 0
    for error in [lambda: -off, lambda: off] + [lambda: rng.uniform(-off, off)] * tries:
        other = copy.copy(rules)
        other.base = {way: walk + error() for way, walk in rules.base.items()}
        other.legs = {way: tuple(max(0.0, part + error()) for part in leg) for way, leg in rules.legs.items()}
        now = simulate(best, other).time
        moved.append(now - time)
        first += all(simulate(setup, other).time >= now for setup in starts if setup.order[0] != best.order[0])
    return Wobble(len(moved), min(moved), max(moved), first)


def check_walks(book: Book, rng: Random, tries: int, share: float = 0.01) -> Walks:
    """Play random clears with longer walks. A few end earlier, because a box or a hit then comes at a better moment."""
    scale = value(book.rules.doc, "model", "walk_scale") * (1 + share)
    longer = Book(Rules(with_changes(book.rules.doc, {"model.walk_scale": scale})))
    setups = {WHOLE.random(rng): None for _ in range(tries)}
    saved = [book.time(setup) - longer.time(setup) for setup in setups]
    return Walks(share, len(saved), sum(less > 0 for less in saved), max(0.0, *saved))


# ---- the rank of the best clear ----------------------------------------------------------------------


def slices(best: Setup, plan: Plan) -> list:
    """Parts of the space around a clear that are small enough to try in full."""
    sides = (best.side,) if plan.quick else SIDES
    found = [
        (
            "every order of the camps" + ("" if plan.quick else ", on both map sides"),
            [best._replace(side=side, order=order) for side in sides for order in permutations(CAMPS)],
        ),
        (
            "every number of boxes at every camp",
            [best._replace(later=later) for later in product(LATER, repeat=len(CAMPS))],
        ),
    ]
    if not plan.quick:
        mixes = product(EARLY, SKILLS, SMITES)
        once = WHOLE.changes(best)
        near = dict.fromkeys(once + [other for change in once for other in WHOLE.changes(change)])
        found += [
            (
                "every mix of early boxes, skills and Smite camps",
                [best._replace(early=early, skills=skills, smite=smite) for early, skills, smite in mixes],
            ),
            ("every plan with one or two changes", list(near)),
        ]
    if plan.small.holds(best):
        found.append(("the small test space", list(plan.small.all())))
    return found


def _rank(book: Book, what: str, space: list, best: Setup) -> Rank:
    times = [book.time(setup) for setup in {**dict.fromkeys(space), best: None}]
    return Rank(what, len(times), 1 + sum(time < book.time(best) for time in times), min(times))


def _guide_space(rules: Rules) -> Space:
    """Every setup with the opening that the guide describes."""
    opening = rules.doc["guide_check"]["opening"]
    return Space(
        opening=(opening["first"], opening["second"]),
        early=tuple(early for early in EARLY if early[1] == opening["early"][1]),
        smites=tuple(marked for marked in SMITES if opening["smite"] in marked),
    )


# ---- does the method work --------------------------------------------------------------------------


def check_small(book: Book, plan: Plan, seed: int) -> Small:
    """Try everything in a small space, then see how close the model comes with a fraction of it."""
    times = [book.time(setup) for setup in plan.small.all()]
    found = []
    for number in range(1, plan.small_runs + 1):
        trial = Book(book.rules, plan.small_budget)  # the model starts from nothing
        model_search(trial, Random(f"small {seed} {number}"), plan.small)
        time = trial.times[trial.best]
        found.append((time, 1 + sum(other < time for other in times)))
    return Small(plan.small, min(times), plan.small_budget, found)


def check_learner(book: Book, plan: Plan, rng: Random) -> Learner:
    """Train on random clears and test on other random clears."""
    trial = Book(book.rules, plan.train + plan.test)
    random_search(trial, rng)
    book.times.update(trial.times)
    table = [features(setup, book.rules) for setup in trial.times]
    times = list(trial.times.values())
    known, truth = times[: plan.train], times[plan.train :]
    offset = min(known) - 4
    model = BoostedTrees(seed=1).fit(table[: plan.train], [log(time - offset) for time in known])
    guesses = [exp(guess) + offset for guess in model.predict(table[plan.train :])]
    mean = fsum(known) / len(known)
    fast = sorted(range(plan.test), key=truth.__getitem__)[: plan.test // 4]
    return Learner(
        plan.train,
        plan.test,
        mean_error(guesses, truth),
        mean_error([mean] * plan.test, truth),
        rank_correlation(guesses, truth),
        rank_correlation([guesses[i] for i in fast], [truth[i] for i in fast]),
        list(zip(truth, guesses)),
    )


def compare(book: Book, plan: Plan, seed: int) -> Race:
    """The same number of simulated clears for each method, over several runs.

    Each run starts from nothing and keeps to one starting camp, like the searches at the top of `run`.
    """
    budget, paths = plan.run_budget, {}
    for name, method in METHODS.items():
        paths[name] = []
        for number in range(plan.runs):
            trial = Book(book.rules, budget * LONGER if name == "local" else budget)
            method(trial, Random(f"compare {seed} {number}"), Space(opening=(CAMPS[number % len(CAMPS)],)))
            book.times.update(trial.times)
            paths[name].append(_path(trial.curve, trial.budget))
    return Race(
        budget,
        {name: [path[budget - 1] for path in found] for name, found in paths.items()},
        [path[-1] for path in paths["local"]],
        {name: [fsum(times) / len(times) for times in list(zip(*found))[:budget]] for name, found in paths.items()},
    )


def _path(curve: list, budget: int) -> list:
    """The best time so far after each simulated clear."""
    path, steps, best = [], dict(curve), curve[0][1]
    for number in range(1, budget + 1):
        best = steps.get(number, best)
        path.append(best)
    return path


# ---- how much depends on the assumptions -------------------------------------------------------------


def what_ifs(doc: dict) -> list:
    """Other values for what is assumed or disputed, as (what, {item: new value}). What the data already say is left out."""
    disputed = (
        ("Fear lasts {:,g} s, as the wiki says", "box.fear"),
        ("The Ancient Krug has {:,g} health, as the wiki says", "ancient_krug.health"),
        ("Shaco gains {:,g} attack damage per level, as Data Dragon says", "shaco.attack_damage_per_level"),
    )
    found = []
    for text, name in disputed:
        disagreement = entry(doc, *name.split(".")).get("disagreement")
        if disagreement and not isinstance(disagreement["other"], str):  # what is only said in words cannot be played
            found.append((text.format(disagreement["other"]), {name: disagreement["other"]}))
    first_box, shots = value(doc, "opening", "first_box_at"), value(doc, "model", "shots")
    scale, pause = value(doc, "model", "walk_scale"), value(doc, "model", "mana_regen_seconds")
    found += [
        ("The first box shot comes at once, so there is one more", {"model.first_shot_delay": 0.0, "model.shots": shots + 1}),
        ("Two shots of every box miss", {"model.shots": shots - 2}),
        ("Boxes do not get the companion's damage bonus", {"model.boxes_get_companion_bonus": False}),
        ("The companion hits as soon as the fight starts", {"model.companion_first_hit": 0.0}),
        ("The companion skips feared monsters", {"model.companion_hits_feared": False}),
        ("The companion stops with Shaco's last hit", {"companion.last_hits": 0}),
        (f"The companion's mana comes every second, not every {pause:g} s", {"model.mana_regen_seconds": 1.0}),
        ("Monsters hit halfway into their attack", {"model.monster_windup": 0.5}),
        ("Mini Krugs appear at once", {"model.mini_spawn_delay": 0.0}),
        ("Monsters stay angry for 6 s without Shaco", {"model.patience": 6.0}),
        ("The raptors never follow Shaco to Red Buff", {"model.raptors_walk_to_red": False}),
        ("Shaco ends each fight in the middle of the camp", {"model.stand_towards_next": 0.0}),
        ("All walks are 5% longer", {"model.walk_scale": 1.05 * scale}),
        ("The first box goes down 3 s later", {"opening.first_box_at": first_box + 3}),
        ("0.1 s is lost before every attack, box and throw", {"model.reaction": 0.1}),
        ("0.25 s is lost before every attack, box and throw", {"model.reaction": 0.25}),
    ]
    adaptive = value(doc, "build", "adaptive_shards")
    for name, item in (("An attack speed", "attack_speed"), ("An ability haste", "haste"), ("A movement speed", "speed")):
        if adaptive and not value(doc, "build", f"{item}_shards"):
            shards = {"build.adaptive_shards": adaptive - 1, f"build.{item}_shards": 1}
            found.append((f"{name} shard replaces an adaptive one", shards))
    return [(what, changes) for what, changes in found if all(value(doc, *name.split(".")) != changes[name] for name in changes)]


def change_rules(rules: Rules, best: Setup, others: list, changes: list, plan: Plan) -> list:
    """Play the best clear under other assumptions, and look for a faster plan on the same map side.

    The other plans are played too. A normal run also polishes the best one and the fastest that starts elsewhere.
    Then each plan that wins under one assumption is tried under all of them.
    """
    here = Space(sides=(best.side,))
    known = list(dict.fromkeys(setup._replace(side=best.side) for setup in [best] + others))
    elsewhere = [setup for setup in known if setup.order[0] != best.order[0]]
    books = [Book(Rules(with_changes(rules.doc, change))) for _, change in changes]
    for book in books:
        for setup in known:
            book.time(setup)
        if not plan.quick:
            polish(book, best, here)
            polish(book, min(elsewhere, key=lambda setup: (book.time(setup), setup)), here)
    winners = [book.fastest(1)[0] for book in books]
    normal, found = Book(rules).time(best), []
    for (what, change), book in zip(changes, books):
        before = book.fastest(1)[0]
        after = min(winners, key=lambda setup: (book.time(setup), setup))
        if after != before and not plan.quick:
            polish(book, after, here)
        time, better = book.time(best), book.fastest(1)[0]
        found.append(WhatIf(what, change, time, time - normal, better, time - book.time(better)))
    return found


# ---- what the guide says --------------------------------------------------------------------------------


def follow_guide(rules: Rules, setup: Setup) -> Guide:
    """Play a clear with the guide's opening and compare the big raptor after the early boxes with the guide."""

    def played(changes: dict) -> Result:
        return simulate(setup, Rules(with_changes(rules.doc, changes)), record=True)

    def raptor(clear: Result) -> float | None:
        walkers = next((event.detail for event in clear.events if event.kind == "pulled"), ())
        return dict(walkers).get(rules.monsters["Raptors"][0].title)

    def left(percent: int) -> float:
        return raptor(played(box_damage(rules.doc, percent))) or 0

    clear, wanted, tried = simulate(setup, rules, record=True), rules.doc["guide_check"]["value"], range(-50, 101)
    stronger = None
    if raptor(clear) is not None and left(tried[0]) > wanted > left(tried[-1]):
        place = bisect_left(tried, -wanted, key=lambda percent: -left(percent))  # the first with no more health than that
        stronger = min(tried[place - 1 : place + 1], key=lambda percent: abs(left(percent) - wanted))
    slow, fitted = played({"model.reaction": SLOW}).time, played(box_damage(rules.doc, stronger or 0)).time
    return Guide(clear, slow, raptor(clear), stronger, fitted)


def box_damage(doc: dict, percent: int) -> dict:
    """The changes that make every shot of a box this much stronger."""
    names = ("area_damage", "single_damage", "monster_bonus")
    return {f"box.{name}": [part * (100 + percent) / 100 for part in value(doc, "box", name)] for name in names}
