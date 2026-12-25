import copy
import re
import unittest
from itertools import permutations, product
from random import Random
from unittest import mock

from shaco_clear import study
from shaco_clear.data import CAMPS, SIDES, disagreements, with_changes
from shaco_clear.rules import Rules
from shaco_clear.search import (
    Book,
    _candidates,
    _promising,
    find,
    improve,
    local_search,
    model_search,
    polish,
    random_search,
    tidy,
)
from shaco_clear.setups import EARLY, FEATURES, SKILLS, SMITES, WHOLE, Space, features
from shaco_clear.simulator import simulate
from shaco_clear.trees import BoostedTrees

from .support import DOC, PLAYED, RULES, TINY, findings, random_setups, rules

SMALL = study.QUICK.small  # every order on one map side, 720 plans


class MadeUp(Book):
    """Times that follow a simple rule, so that the right answer is known without the game."""

    def __init__(self, rule):
        super().__init__(RULES)
        self.rule = rule

    def time(self, setup):
        return self.times.setdefault(setup, self.rule(setup))


class TheSpace(unittest.TestCase):
    def test_its_size(self):
        self.assertEqual(WHOLE.size, 2 * 720 * 9 * 3**6 * 6 * 22)
        for space in (SMALL, SMALL._replace(opening=("Krugs",), later=(0, 1)), study.FULL.small):
            setups = list(space.all())
            self.assertEqual(len(setups), space.size)
            self.assertEqual(len(set(setups)), space.size)
            self.assertTrue(all(space.holds(setup) for setup in setups))

    def test_no_choice_is_missing(self):
        self.assertEqual(len(EARLY), len(set(EARLY)))
        self.assertEqual({skills[1] for skills in SKILLS}, {"Q", "E"})
        self.assertEqual(len(SMITES), 1 + 6 + 15)

    def test_random_plans_and_changes_stay_inside(self):
        rng = Random(1)
        for space in (WHOLE, Space(opening=("Raptors", "Red Buff"), sides=("red",)), SMALL):
            for _ in range(100):
                setup = space.random(rng)
                self.assertTrue(space.holds(setup))
                other = space.change(setup, rng)
                self.assertTrue(space.holds(other))
                self.assertNotEqual(setup, other)
            changes = space.changes(setup)
            self.assertNotIn(setup, changes)
            self.assertEqual(len(changes), len(set(changes)))
            self.assertTrue(all(space.holds(change) for change in changes))

    def test_one_change_is_one_decision(self):
        """Every neighbour of a plan, worked out again in another way. The report says how many there are."""
        setup = random_setups(1)[0]._replace(later=(0, 1, 2, 1, 0, 2))

        def without(order, camp):
            return [other for other in order if other != camp]

        def one_step(order):  # one camp has moved, or two have changed places
            moved = any(without(order, camp) == without(setup.order, camp) for camp in CAMPS)
            return moved or sum(a != b for a, b in zip(order, setup.order)) == 2

        def one_box(later):  # another number at one camp, or one box has moved to another camp
            changes = sorted(a - b for a, b in zip(later, setup.later) if a != b)
            return len(changes) == 1 or changes == [-1, 1]

        near = {setup._replace(order=order) for order in filter(one_step, permutations(CAMPS))}
        near |= {setup._replace(later=later) for later in filter(one_box, product((0, 1, 2), repeat=6))}
        near |= {setup._replace(early=early) for early in EARLY} | {setup._replace(skills=skills) for skills in SKILLS}
        near |= {setup._replace(smite=smite) for smite in SMITES} | {setup._replace(side=side) for side in SIDES}
        self.assertEqual(set(WHOLE.changes(setup)), near - {setup})
        rng = Random(1)
        drawn = {WHOLE.change(setup, rng) for _ in range(500)}
        self.assertLessEqual(drawn, near)
        for kind in setup._fields:
            self.assertTrue(any(getattr(other, kind) != getattr(setup, kind) for other in drawn), kind)


class WhatTheLearnerSees(unittest.TestCase):
    def test_each_plan_has_its_own_row(self):
        for setup in random_setups(12, seed=2):
            rows = {tuple(features(other, RULES)) for other in WHOLE.changes(setup)} | {tuple(features(setup, RULES))}
            self.assertEqual(len(rows), len(WHOLE.changes(setup)) + 1)
            self.assertEqual(len(features(setup, RULES)), len(FEATURES))

    def test_camps_and_skills_are_yes_or_no_columns(self):
        setup = random_setups(1)[0]
        for camp in CAMPS:
            row = dict(zip(FEATURES, features(setup._replace(smite=(camp,)), RULES)))
            self.assertEqual([other for other in CAMPS if row[f"Smite at {other}"]], [camp])

    def test_each_column_says_what_its_name_says(self):
        """Neighbours, boxes, skills and Smite, worked out again from the plan alone."""
        for setup in random_setups(60, seed=6):
            order, later = list(setup.order), dict(zip(CAMPS, setup.later))
            row = dict(zip(FEATURES, features(setup, RULES)))
            legs = [RULES.legs[setup.side, start, end] for start, end in zip(order, order[1:])]
            said = {
                "red map side": setup.side == "red",
                "walk between the camps": sum(leg[0] for leg in legs),
                "walk between the camps with Deceive": sum(min(leg[0], leg[1] + leg[2]) for leg in legs),
                "early boxes at the first camp": setup.early[0],
                "early boxes at the second camp": setup.early[1],
                "later boxes in total": sum(setup.later),
                "Deceive at level 2": setup.skills[1] == "Q",
                "Deceive by level 3": "Q" in setup.skills,
                "Two-Shiv Poison by level 3": "E" in setup.skills,
                "two ranks of Jack in the Box": setup.skills.count("W") == 2,
                "number of Smite camps": len(setup.smite),
                "place of the first Smite camp": min(map(order.index, setup.smite), default=-1),
                "place of the last Smite camp": max(map(order.index, setup.smite), default=-1),
            }
            for number, camp in enumerate(CAMPS):
                said |= {
                    f"place of {camp} in the order": order.index(camp),
                    f"early boxes at {camp}": dict(zip(order, setup.early)).get(camp, 0),
                    f"later boxes at {camp}": later[camp],
                    f"later boxes at camp number {number + 1}": later[order[number]],
                    f"Smite at {camp}": camp in setup.smite,
                }
                for other in CAMPS[number + 1 :]:
                    said[f"{camp} next to {other}"] = {camp, other} in [set(pair) for pair in zip(order, order[1:])]
            self.assertEqual(row, said)

    def test_map_side_and_first_camp_are_separate(self):
        setup = random_setups(1)[0]
        rows = [dict(zip(FEATURES, features(setup._replace(side=side), RULES))) for side in SIDES]
        self.assertEqual([row["red map side"] for row in rows], [0, 1])
        for camp in CAMPS:
            self.assertEqual(rows[0][f"place of {camp} in the order"], rows[1][f"place of {camp} in the order"])


class TheSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.everything = Book(RULES)
        for setup in SMALL.all():
            cls.everything.time(setup)

    def test_the_model_finds_the_true_best_of_a_small_space(self):
        """At most 1 s behind the true best, with a seventh of the simulations."""
        best = self.everything.times[self.everything.best]
        for seed in range(1, 6):
            book = Book(RULES, 100)
            model_search(book, Random(seed), SMALL)
            self.assertLessEqual(len(book.times), 100)
            self.assertLess(book.times[book.best] - best, 1.0)

    def test_the_whole_method_finds_it_exactly(self):
        best = self.everything.times[self.everything.best]
        for seed in range(1, 4):
            book = Book(RULES)
            self.assertEqual(book.time(find(book, Random(seed), SMALL, 60)), best)

    def test_each_method_uses_its_budget_and_no_more(self):
        for method in (random_search, local_search, model_search):
            book = Book(RULES, 70)
            method(book, Random(3))
            self.assertEqual(len(book.times), 70)
            self.assertEqual(book.curve[-1][1], min(book.times.values()))
            with self.assertRaises(RuntimeError):
                book.time(next(setup for setup in random_setups(99) if setup not in book.times))

    def test_the_model_looks_at_as_many_new_plans_as_it_should(self):
        book = Book(RULES, 30)
        random_search(book, Random(1))
        found = _candidates(book, Random(2), WHOLE, 50)
        self.assertEqual((len(found), len(set(found))), (50, 50))
        self.assertFalse(set(found) & set(book.times))

    def test_the_plans_to_play_are_spread_out(self):
        """Few with the same order of the camps, and only one of those for which the model guesses the same time."""
        first, *others = random_setups(40, seed=13)
        alike = [first._replace(later=(boxes,) * 6) for boxes in range(3)]
        guesses = [1, 2, 3] + [4] * 5 + list(range(5, 39))
        # Of 14 plans, two may have the same order. The five plans with a guess of 4 count as one.
        self.assertEqual(_promising(alike + others, guesses, 14), alike[:2] + others[:1] + others[5:16])

    def test_local_search_starts_again_when_nothing_helps(self):
        """No clear is done after 60 s, so all of them count the same."""
        book = Book(rules({"model.give_up_after": 60}), 200)
        local_search(book, Random(1), patience=20)
        self.assertEqual(set(book.times.values()), {60})
        plans = list(book.times)
        jumps = sum(after not in WHOLE.changes(before) for before, after in zip(plans, plans[1:]))
        self.assertGreater(jumps, 5)
        self.assertLess(jumps, 15)

    def test_the_same_seed_gives_the_same_search(self):
        books = [Book(RULES, 60) for _ in range(2)]
        for book in books:
            model_search(book, Random("seed"))
        self.assertEqual(books[0].times, books[1].times)

    def test_polish_ends_where_no_single_change_helps(self):
        book = Book(RULES)
        start = random_setups(1, seed=4)[0]
        end = polish(book, start)
        self.assertLess(book.time(end), book.time(start))
        self.assertGreaterEqual(min(book.time(change) for change in WHOLE.changes(end)), book.time(end))

    def test_tidy_drops_what_is_useless(self):
        """Afterwards every box and every Smite makes the clear faster."""
        book, dropped = Book(RULES), 0
        for setup in random_setups(5, seed=5):
            simple = tidy(book, setup)
            self.assertLessEqual(book.time(simple), book.time(setup))
            boxes = [sum(plan.early) + sum(plan.later) for plan in (setup, simple)]
            dropped += boxes[0] - boxes[1] + len(setup.smite) - len(simple.smite)
            less = [simple._replace(smite=tuple(camp for camp in simple.smite if camp != out)) for out in simple.smite]
            for name in ("early", "later"):
                numbers = getattr(simple, name)
                less += [simple._replace(**{name: numbers[:i] + (numbers[i] - 1,) + numbers[i + 1 :]}) for i in range(len(numbers))]
            for other in filter(WHOLE.holds, less):
                self.assertGreater(book.time(other), book.time(simple), (simple, other))
        self.assertGreater(dropped, 3)

    def test_tidy_plans_no_box_early_in_vain(self):
        """Here each box saves one second, no matter when it is placed. Smite saves nothing."""
        book = MadeUp(lambda setup: 180 - sum(setup.early) - sum(setup.later))
        start = random_setups(1)[0]._replace(early=(2, 1), later=(0,) * 6)
        boxes = tuple({start.order[0]: 2, start.order[1]: 1}.get(camp, 0) for camp in CAMPS)
        self.assertEqual(tidy(book, start), start._replace(early=(0, 0), later=boxes, smite=()))

    def test_early_boxes_that_need_other_later_boxes_are_found(self):
        """Here three early boxes are best, but only without the later ones that all other plans need."""

        def rule(setup):
            return 160 + 2 * sum(setup.later) if setup.early == (2, 1) else 180 - sum(setup.later)

        start = random_setups(1)[0]._replace(early=(1, 0), later=(2,) * 6)
        self.assertEqual(polish(MadeUp(rule), start), start._replace(early=(0, 0), smite=()))
        self.assertEqual(improve(MadeUp(rule), start), start._replace(early=(2, 1), later=(0,) * 6, smite=()))

    def test_every_choice_of_early_boxes_gets_its_own_polish(self):
        book, space = Book(RULES), Space(opening=("Wolves",))
        start = space.random(Random(8))
        end = improve(book, start, space)
        self.assertTrue(space.holds(end))
        self.assertEqual(polish(book, end, space), end)
        polished = polish(book, start, space)
        for early in EARLY:
            other = polished._replace(early=early)
            if sum(early) > 1:
                other = polish(book, other, space._replace(early=(early,)))
                self.assertEqual(other.early, early)
            self.assertLessEqual(book.time(end), book.time(other))

    def test_a_quick_search_does_less(self):
        space, normal, quick = Space(opening=("Krugs",)), Book(RULES), Book(RULES)
        slower, faster = quick.time(find(quick, Random(1), space, 60, True)), normal.time(find(normal, Random(1), space, 60))
        self.assertLessEqual(faster, slower)
        self.assertLess(len(quick.times), len(normal.times))


class TheStudy(unittest.TestCase):
    def test_the_answer_is_the_time_of_a_simulated_clear(self):
        best = findings().best
        self.assertTrue(best.ok)
        self.assertAlmostEqual(best.time, simulate(best.setup, RULES).time, places=6)

    def test_it_is_the_fastest_of_all_clears_and_each_one_is_counted(self):
        """Also those of the checks, which start from nothing."""
        best = findings().best
        self.assertAlmostEqual(best.time, min(PLAYED.values()))
        self.assertEqual(findings().simulated, len(PLAYED))

    def test_the_answer_ranks_first_wherever_everything_was_tried(self):
        found = findings()
        small = [SMALL.size] * SMALL.holds(found.best.setup)  # this space is only ranked if it holds the answer
        self.assertEqual([rank.size for rank in found.ranks], [720, 729] + small)
        for rank in found.ranks:
            self.assertEqual(rank.rank, 1)
            self.assertAlmostEqual(rank.best, found.best.time, places=5)

    def test_the_plans_with_one_or_two_changes_are_all_there(self):
        best = findings().best.setup
        near = dict(study.slices(best, study.FULL))["every plan with one or two changes"]
        self.assertEqual(len(near), len(set(near)))
        self.assertEqual([setup for setup in WHOLE.changes(best) if setup not in near], [])
        rng, known = Random(5), {best, *near}
        for _ in range(300):
            setup = WHOLE.change(WHOLE.change(best, rng), rng)
            self.assertTrue(setup in known, setup)

    def test_a_worse_plan_gets_its_true_rank(self):
        book = Book(RULES)
        plan = findings().best.setup._replace(skills="WEE")
        space = [plan._replace(skills=skills) for skills in SKILLS]
        rank = study._rank(book, "skills", space, plan)
        self.assertEqual(rank.size, 6)
        self.assertEqual(rank.rank, 1 + sum(book.time(other) < book.time(plan) for other in space))
        self.assertGreater(rank.rank, 1)

    def test_each_camp_gets_its_own_search(self):
        """The same number of clears for each, and as many for the opening of the guide."""
        searches, opening = [], DOC["guide_check"]["opening"]

        class Enough(Exception):
            """The rest of the run is not needed here."""

        def noted(book, rng, space, budget, quick):
            searches.append((space.opening, budget, quick))
            book.time(space.random(rng))

        with mock.patch.object(study, "find", noted), mock.patch.object(study, "check_small", side_effect=Enough):
            with self.assertRaises(Enough):
                study.run(RULES, study.FULL, seed=1)
        starts = [(camp,) for camp in CAMPS] + [(opening["first"], opening["second"])]
        self.assertEqual(searches, [(start, study.FULL.budget // 6, False) for start in starts])

    def test_the_same_plan_is_always_tried_on_the_other_map_side(self):
        """Here all other plans take the same time, so no search would find it there."""
        plan = random_setups(1)[0]
        mirrored = plan._replace(side="blue" if plan.side == "red" else "red")
        book, rng = MadeUp(lambda setup: {plan: 150, mirrored: 151}.get(setup, 170)), Random(1)
        for space in [Space(opening=(camp,)) for camp in CAMPS] + [study._guide_space(RULES)]:
            book.time(space.random(rng))
        book.time(plan)
        best, _, other_side, *_ = study.settle(book, TINY)
        self.assertEqual((best, other_side), (plan, mirrored))

    def test_other_fast_routes_get_a_polish_of_their_own(self):
        """Here the best plan has another route from the same camp, and other skills. One of these changes alone does not help."""
        start, rng = random_setups(1)[0]._replace(skills="WQW"), Random(1)
        far = start.order[:1] + start.order[:0:-1]
        times = {(start.order, "WQW"): 150, (far, "WQW"): 151, (far, "WEE"): 149}
        book = MadeUp(lambda setup: times.get((setup.order, setup.skills), 160))
        for space in [Space(opening=(camp,)) for camp in CAMPS] + [study._guide_space(RULES)]:
            book.time(space.random(rng))
        book.time(start)
        best = study.settle(book, TINY)[0]
        self.assertEqual((best.order, best.skills), (far, "WEE"))

    def test_the_other_map_side_gets_a_try_of_its_own(self):
        """Here the best plan has another side and other skills. With only one of these changes, a plan is slower."""
        times = {("red", "WQW"): 150, ("blue", "WEE"): 149}
        start = random_setups(1)[0]._replace(side="red", skills="WQW")
        for size, space, found in (
            (study.FULL, WHOLE, ("blue", "WEE")),
            (study.QUICK, WHOLE, ("red", "WQW")),
            (study.FULL, Space(sides=("red",)), ("red", "WQW")),
        ):
            book = MadeUp(lambda setup: times.get((setup.side, setup.skills), 160))
            book.time(start)
            best = study._top(book, space, size)
            self.assertEqual((best.side, best.skills), found)

    def test_nothing_in_the_report_is_faster_than_the_answer(self):
        found = findings()
        times = [result.time for result in found.starts + [found.other_side, found.guide.clear]] + [found.alone]
        times += [rank.best for rank in found.ranks] + [found.small.time] + [time for time, _ in found.small.found]
        times += found.race.longer + sum(found.race.finals.values(), []) + [time for time, _ in found.learner.points]
        self.assertGreaterEqual(min(times) + 1e-6, found.best.time)

    def test_a_clear_that_answers_two_questions_is_listed_once(self):
        """The best clear on the other side can also be the best one from its camp. It was then drawn twice."""
        found = findings()
        other = simulate(study._mirrored(found.starts[1].setup), RULES)
        for other_side, many in ((found.starts[1], 6), (other, 7)):
            clears = found._replace(other_side=other_side).good_clears
            self.assertEqual(len({clear.setup for clear in clears}), many)
            self.assertEqual([clear.time for clear in clears], sorted(clear.time for clear in clears))
            self.assertEqual({clear.setup for clear in clears}, {clear.setup for clear in found.starts + [other_side]})

    def test_every_check_adds_its_clears_to_the_book(self):
        book = Book(RULES)
        race = study.compare(book, TINY, 1)
        self.assertEqual(min(race.longer + sum(race.finals.values(), [])), min(book.times.values()))
        learner = study.check_learner(book, TINY, Random(1))
        self.assertLessEqual({time for time, _ in learner.points}, set(book.times.values()))
        study.check_small(book, TINY, 1)
        self.assertLessEqual(set(TINY.small.all()), set(book.times))

    def test_each_answer_is_the_fastest_of_its_kind_even_after_a_poor_start(self):
        """From this start, the first round leaves the best clear and two others behind clears that it plays itself."""
        book, guide, rng = Book(RULES), study._guide_space(RULES), Random(7)
        for space in [Space(opening=(camp,)) for camp in CAMPS] + [guide]:
            book.time(space.random(rng))
        best, starts, other_side, guided, ranks = study.settle(book, TINY)

        def fastest(space):
            return min(time for setup, time in book.times.items() if space.holds(setup))

        self.assertEqual(book.time(best), fastest(WHOLE))
        self.assertEqual([setup.order[0] for setup in starts], list(CAMPS))
        self.assertEqual([book.time(setup) for setup in starts], [fastest(Space(opening=(camp,))) for camp in CAMPS])
        self.assertIn(best, starts)
        self.assertNotEqual(other_side.side, best.side)
        self.assertEqual(book.time(other_side), fastest(Space(sides=(other_side.side,))))
        self.assertTrue(guide.holds(guided))
        self.assertEqual(book.time(guided), fastest(guide))
        self.assertEqual({rank.rank for rank in ranks}, {1})

    def test_the_small_space_only_ranks_what_it_holds(self):
        names = [
            [what for what, _ in study.slices(next(TINY.small.all())._replace(skills=skills), TINY)] for skills in ("WQW", "WEE")
        ]
        self.assertIn("the small test space", names[0])
        self.assertNotIn("the small test space", names[1])

    def test_every_search_in_a_check_starts_from_nothing_and_keeps_to_its_budget(self):
        """Only the longer local search gets more clears, as many times as the report says."""
        searches = []

        def watched(name, method):
            def search(book, *more):
                known = len(book.times)
                method(book, *more)
                searches.append((name, known, len(book.times)))

            return search

        book = Book(RULES)
        book.time(findings().best.setup)  # whoever finds this in his book has an easy win
        with mock.patch.dict(study.METHODS, {name: watched(name, method) for name, method in study.METHODS.items()}):
            study.compare(book, TINY, 1)
        clears = {"model": TINY.run_budget, "local": study.LONGER * TINY.run_budget, "random": TINY.run_budget}
        self.assertEqual(sorted(searches), sorted((name, 0, number) for name, number in clears.items() for _ in range(TINY.runs)))
        searches.clear()
        with mock.patch.object(study, "model_search", watched("small", study.model_search)):
            study.check_small(book, TINY, 1)
        self.assertEqual(searches, [("small", 0, TINY.small_budget)] * TINY.small_runs)

    def test_the_starting_camps_take_turns_in_the_comparison(self):
        """The search of a run also looks from each camp on its own."""
        openings = []

        def noted(book, rng, space):
            openings.append(space.opening)
            book.time(space.random(rng))

        with mock.patch.dict(study.METHODS, dict.fromkeys(study.METHODS, noted)):
            study.compare(Book(RULES), TINY._replace(runs=8), 1)
        self.assertEqual(openings, [(camp,) for camp in CAMPS + CAMPS[:2]] * 3)

    def test_all_methods_get_the_same_number_of_clears(self):
        race = findings().race
        self.assertEqual({len(curve) for curve in race.curves.values()}, {race.budget})
        self.assertEqual({len(finals) for finals in race.finals.values()}, {findings().plan.runs})
        for curve in race.curves.values():
            self.assertEqual(curve, sorted(curve, reverse=True))

    def test_the_curves_end_at_the_mean_of_the_runs(self):
        race = findings().race
        for name, curve in race.curves.items():
            self.assertAlmostEqual(curve[-1], sum(race.finals[name]) / len(race.finals[name]))
        self.assertTrue(all(longer <= short for longer, short in zip(race.longer, race.finals["local"])))

    def test_the_rank_in_the_small_space_is_counted(self):
        everything, small = sorted(simulate(setup, RULES).time for setup in SMALL.all()), findings().small
        self.assertAlmostEqual(small.time, everything[0], places=5)
        for time, rank in small.found:
            self.assertAlmostEqual(time, everything[rank - 1], places=5)

    def test_the_learner_is_measured_on_clears_it_has_not_seen(self):
        tables = {}

        class Watched(BoostedTrees):
            def fit(self, table, targets):
                tables["seen"] = list(map(tuple, table))
                return super().fit(table, targets)

            def predict(self, table):
                tables["guessed"] = list(map(tuple, table))
                return super().predict(table)

        book = Book(RULES)
        with mock.patch.object(study, "BoostedTrees", Watched):
            learner = study.check_learner(book, TINY, Random(1))
        self.assertEqual((learner.train, learner.test), (60, 40))
        self.assertEqual((len(set(tables["seen"])), len(set(tables["guessed"]))), (60, 40))
        self.assertFalse(set(tables["seen"]) & set(tables["guessed"]))
        real = {tuple(features(setup, RULES)): time for setup, time in book.times.items()}
        self.assertEqual([truth for truth, _ in learner.points], [real[row] for row in tables["guessed"]])
        mean = sum(real[row] for row in tables["seen"]) / 60
        self.assertAlmostEqual(learner.error, sum(abs(truth - guess) for truth, guess in learner.points) / 40)
        self.assertAlmostEqual(learner.plain_error, sum(abs(truth - mean) for truth, _ in learner.points) / 40)
        self.assertLess(learner.error, learner.plain_error)


class WalksThatAreALittleWrong(unittest.TestCase):
    PIXEL = DOC["map"]["pixel"]

    def off_by(self, units: float) -> Rules:
        """The rules with every way on the map changed by hand."""
        doc = copy.deepcopy(DOC)
        for side in doc["map"]["sides"].values():
            for way in side["from_base"].values():
                way["walk"] += units
            for way in side["legs"].values():
                way["walk"] += units
                way["hop"] = [max(0, part + units) for part in way["hop"]]
        other = Rules(doc)
        other.leave_base = RULES.leave_base  # he leaves at the same moment
        return other

    def test_every_walk_is_tried_a_pixel_shorter_and_a_pixel_longer(self):
        best, starts = findings().best, findings().starts
        wobble = study.check_pixels(RULES, best.setup, [start.setup for start in starts], Random(1), tries=0)
        moved, first = [], 0
        for units in (-self.PIXEL, self.PIXEL):
            other = self.off_by(units)
            moved.append(simulate(best.setup, other).time - best.time)
            rivals = [start.setup for start in starts if start.setup.order[0] != best.setup.order[0]]
            first += min(simulate(setup, other).time for setup in rivals) >= best.time + moved[-1]
        self.assertAlmostEqual(wobble.least, min(moved))
        self.assertAlmostEqual(wobble.most, max(moved))
        self.assertEqual((wobble.tried, wobble.first), (2, first))
        self.assertNotEqual(moved[0], moved[1])
        whole = findings().wobble
        self.assertEqual(whole.tried, 202)
        self.assertTrue(whole.least <= wobble.least and wobble.most <= whole.most, (whole, wobble))
        self.assertTrue(wobble.first <= whole.first <= wobble.first + 200)

    def test_the_other_errors_are_random_and_up_to_a_pixel(self):
        asked = []

        class Watched(Random):
            def uniform(self, low, high):
                asked.append((low, high))
                return super().uniform(low, high)

        study.check_pixels(RULES, findings().best.setup, [], Watched(1), tries=1)
        self.assertEqual(set(asked), {(-self.PIXEL, self.PIXEL)})
        self.assertEqual(len(asked), len(RULES.base) + 3 * len(RULES.legs))

    def test_a_rival_that_wins_is_counted(self):
        fast = findings().best.setup
        slow = next(setup for setup in random_setups(9) if setup.order[0] != fast.order[0])
        self.assertEqual(study.check_pixels(RULES, slow, [fast], Random(1), tries=4).first, 0)
        self.assertEqual(study.check_pixels(RULES, fast, [slow], Random(1), tries=4).first, 6)

    def test_longer_walks_that_help_are_counted(self):
        rng, longer = Random(5), rules({"model.walk_scale": 1.02})
        setups = [WHOLE.random(rng) for _ in range(400)]
        saved = [simulate(setup, RULES).time - simulate(setup, longer).time for setup in setups]
        walks = study.check_walks(Book(RULES), Random(5), 400, 0.02)
        self.assertEqual((walks.share, walks.tried, walks.faster), (0.02, 400, sum(less > 1e-5 for less in saved)))
        self.assertAlmostEqual(walks.most, max(0, *saved), places=5)


class OtherAssumptions(unittest.TestCase):
    def test_they_are_changed_one_at_a_time(self):
        rows = findings().what_ifs
        self.assertEqual(len({row.what for row in rows}), len(rows))
        for row in rows:
            self.assertTrue(row.changes)
            self.assertAlmostEqual(row.time, simulate(findings().best.setup, rules(row.changes)).time, places=5)
            self.assertAlmostEqual(row.time - row.change, findings().best.time, places=5)

    def test_the_words_name_the_change(self):
        said = {row.what: row.changes for row in findings().what_ifs}
        first_box = DOC["groups"]["opening"]["items"]["first_box_at"]["value"]
        for words, change in (
            ("Monsters stay angry for 6 s without Shaco", {"model.patience": 6}),
            ("All walks are 5% longer", {"model.walk_scale": 1.05}),
            ("The first box goes down 3 s later", {"opening.first_box_at": first_box + 3}),
            ("0.1 s is lost before every attack, box and throw", {"model.reaction": 0.1}),
            ("0.25 s is lost before every attack, box and throw", {"model.reaction": 0.25}),
            ("The companion's mana comes every second, not every 5 s", {"model.mana_regen_seconds": 1}),
            ("The companion stops with Shaco's last hit", {"companion.last_hits": 0}),
        ):
            self.assertEqual(said[words], change)
        others = {f"{group}.{name}": item["disagreement"]["other"] for group, name, item in disagreements(DOC)}
        for name, words in (
            ("box.fear", "Fear lasts {:,g} s, as the wiki says"),
            ("ancient_krug.health", "The Ancient Krug has {:,g} health, as the wiki says"),
            ("shaco.attack_damage_per_level", "Shaco gains {:,g} attack damage per level, as Data Dragon says"),
        ):
            if name in others:  # a later patch may settle it
                self.assertEqual(said[words.format(others[name])], {name: others[name]})

    def test_what_is_already_assumed_is_no_change(self):
        """Somebody may have written other assumptions into the data file, for example another rune page."""
        usual = dict(study.what_ifs(DOC))
        for now, gone in (
            ({"model.reaction": 0.1}, {"0.1 s is lost before every attack, box and throw"}),
            ({"model.boxes_get_companion_bonus": False}, {"Boxes do not get the companion's damage bonus"}),
            ({"model.first_shot_delay": 0}, {"The first box shot comes at once, so there is one more"}),
            ({"build.attack_speed_shards": 1}, {"An attack speed shard replaces an adaptive one"}),
            ({"build.haste_shards": 2}, {"An ability haste shard replaces an adaptive one"}),
            ({"build.adaptive_shards": 0}, {words for words in usual if words.endswith(" shard replaces an adaptive one")}),
        ):
            self.assertLessEqual(gone, set(usual))
            self.assertEqual(set(dict(study.what_ifs(with_changes(DOC, now)))), set(usual) - gone)
        others = dict(study.what_ifs(with_changes(DOC, {"model.walk_scale": 2, "model.mana_regen_seconds": 2.5})))
        self.assertAlmostEqual(others["All walks are 5% longer"]["model.walk_scale"], 2.1)
        self.assertIn("The companion's mana comes every second, not every 2.5 s", others)

    def test_a_value_that_is_only_given_in_words_is_not_played(self):
        """The check of the data allows "6 to 36, rising every level", but no simulator can use that."""
        doc = copy.deepcopy(DOC)
        for _, _, item in disagreements(doc):
            item["disagreement"]["other"] = "a little more"
        disputed = {f"{group}.{name}" for group, name, _ in disagreements(doc)}
        changes = [change for _, change in study.what_ifs(doc)]
        self.assertEqual(changes, [change for _, change in study.what_ifs(DOC) if not disputed.issuperset(change)])
        self.assertGreater(len(changes), 15)
        for change in changes:
            Rules(with_changes(doc, change))

    def test_a_better_plan_is_played_under_the_changed_rules(self):
        found = findings()
        side = found.best.setup.side
        routes = {}  # the fastest clear on each route, the fastest route first
        for setup in sorted(PLAYED, key=lambda setup: (PLAYED[setup], setup)):
            routes.setdefault(setup.order, setup)
        known = [clear.setup for clear in found.starts + [found.guide.clear]] + list(routes.values())[:20]
        known = {setup._replace(side=side) for setup in known}
        for row in found.what_ifs:
            other = rules(row.changes)
            self.assertEqual(row.better.side, side)
            self.assertAlmostEqual(row.time - row.gain, simulate(row.better, other).time, places=5)
            self.assertLessEqual(row.time - row.gain, min(simulate(setup, other).time for setup in known) + 1e-5, row.what)

    def test_a_normal_run_finds_the_better_plan_itself(self):
        """The first version only looked at single changes of the best clear, and promised too little to slower players."""
        best = findings().best.setup
        others = [clear.setup for clear in findings().starts + [findings().guide.clear]]
        # These boxes never arm and take ten seconds each. Nothing hurts Shaco, so he can do without them.
        useless = {"box.arm_time": 5000, "box.cast_time": 10, "companion.taken_factor": 0, "model.give_up_after": 2000}
        strong = study.box_damage(DOC, 40)
        rows = study.change_rules(RULES, best, others, [("no box works", useless), ("strong boxes", strong)], study.FULL)
        self.assertEqual(sum(rows[0].better.later), 0)
        self.assertGreater(rows[0].gain, 1)
        here = Space(sides=(best.side,))
        for row in rows:
            other = Book(rules(row.changes))
            self.assertAlmostEqual(other.time(row.better), row.time - row.gain, places=5)
            known = [setup._replace(side=best.side) for setup in others]
            least = min(other.time(setup) for setup in here.changes(row.better) + known)
            self.assertGreaterEqual(least, other.time(row.better) - 1e-5, row.what)

    def test_a_normal_run_polishes_two_plans_under_each_assumption(self):
        """The best one, and the fastest of those that start at another camp."""
        best, *others = [clear.setup for clear in findings().starts]
        polished, expected = [], []

        def noted(book, setup, space):
            polished.append((book.rules.reaction, setup))
            self.assertEqual(space, Space(sides=(best.side,)))

        for reaction in (0.25, 0.0):
            there = [setup._replace(side=best.side) for setup in others if setup.order[0] != best.order[0]]
            fastest = min(there, key=lambda setup: simulate(setup, rules({"model.reaction": reaction})).time)
            expected += [(reaction, best), (reaction, fastest)]
        with mock.patch.object(study, "polish", noted):
            changes = [("slow hands", {"model.reaction": 0.25}), ("as usual", {"model.reaction": 0.0})]
            study.change_rules(RULES, best, others, changes, study.FULL)
        self.assertEqual(polished[:4], expected)  # after that, a plan that wins under one is tried under all

    def test_a_plan_that_wins_under_one_assumption_is_tried_under_all(self):
        good = findings().best.setup
        poor, other = (setup._replace(side=good.side) for setup in random_setups(2))
        poor, other = poor._replace(order=good.order[::-1]), other._replace(order=good.order)
        polished = []

        def polish_only_finds_it_for_slow_hands(book, setup, space):
            polished.append((book.rules.reaction, setup))
            if book.rules.reaction:
                book.time(good)

        changes = [("slow hands", {"model.reaction": 0.25}), ("as usual", {})]
        with mock.patch.object(study, "polish", polish_only_finds_it_for_slow_hands):
            rows = study.change_rules(RULES, poor, [other], changes, study.FULL)
        self.assertEqual([row.better for row in rows], [good, good])
        self.assertEqual(polished[4:], [(0.0, good)])  # there it is new, so it gets its own polish


class TheGuide(unittest.TestCase):
    def raptor(self, percent: int) -> float:
        """What the early boxes leave of the big raptor if every shot is this much stronger."""
        clear = simulate(findings().guide.clear.setup, Rules(with_changes(DOC, study.box_damage(DOC, percent))), record=True)
        walkers = next((event.detail for event in clear.events if event.kind == "pulled"), ())  # nobody walks if all are dead
        return dict(walkers).get(RULES.monsters["Raptors"][0].title, 0)

    def test_it_has_the_opening_that_the_guide_describes(self):
        said, setup = DOC["guide_check"]["opening"], findings().guide.clear.setup
        self.assertEqual((setup.order[:2], setup.early[1]), ((said["first"], said["second"]), said["early"][1]))
        self.assertIn(said["smite"], setup.smite)

    def test_the_boxes_that_would_fit_the_guide(self):
        """A guide that saw what we would see with other boxes has to lead back to those boxes."""
        doc, setup = copy.deepcopy(DOC), findings().guide.clear.setup
        for percent in (-20, 0, 15):
            doc["guide_check"]["value"] = self.raptor(percent) + 0.1
            guide = study.follow_guide(Rules(doc), setup)
            self.assertAlmostEqual(guide.raptor, self.raptor(0))
            self.assertEqual(guide.stronger, percent)
            self.assertAlmostEqual(guide.fitted, simulate(setup, rules(study.box_damage(DOC, percent))).time)
            self.assertAlmostEqual(guide.slow, simulate(setup, rules({"model.reaction": 0.1})).time)
        for never in (self.raptor(100) - 1, self.raptor(-50) + 1):
            doc["guide_check"]["value"] = never
            guide = study.follow_guide(Rules(doc), setup)
            self.assertEqual((guide.stronger, guide.fitted), (None, guide.clear.time))

    def test_they_are_one_of_the_changed_assumptions(self):
        fitting = [(row.what, row.changes) for row in findings().what_ifs if row.what.startswith("Boxes deal")]
        percent, wanted = findings().guide.stronger, []
        if percent:
            words = f"Boxes deal {abs(percent)}% {'more' if percent > 0 else 'less'} damage, which fits the guide"
            wanted.append((words, study.box_damage(DOC, percent)))
        self.assertEqual(fitting, wanted)

    def test_box_damage_changes_every_shot(self):
        items = DOC["groups"]["box"]["items"]
        for name, numbers in study.box_damage(DOC, -10).items():
            for number, usual in zip(numbers, items[name.removeprefix("box.")]["value"], strict=True):
                self.assertAlmostEqual(number, 0.9 * usual)
        self.assertEqual(len(study.box_damage(DOC, 5)), sum(bool(re.search("damage|bonus", name)) for name in items))

    def test_without_raptors_there_is_nothing_to_compare(self):
        guide = study.follow_guide(rules({"model.raptors_walk_to_red": False}), findings().guide.clear.setup)
        self.assertEqual((guide.raptor, guide.stronger, guide.fitted), (None, None, guide.clear.time))


if __name__ == "__main__":
    unittest.main()
