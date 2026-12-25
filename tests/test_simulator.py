import copy
import unittest
from heapq import heappop
from statistics import fmean

from shaco_clear import simulator
from shaco_clear.data import CAMPS, SIDES
from shaco_clear.rules import Rules
from shaco_clear.simulator import Setup, simulate
from shaco_clear.study import box_damage, what_ifs

from .support import DOC, RULES, one_camp, random_setups, rules, times

GOOD = Setup("blue", ("Red Buff", "Krugs", "Raptors", "Wolves", "Blue Buff", "Gromp"), (2, 0), (1,) * 6, "WQW", ("Gromp", "Red Buff"))


class Restless(simulator._Clear):
    """A Shaco who thinks again after every event and all the time in between, and not only when it can matter."""

    def _run(self, until):
        soon = min(until, self.now + 0.1)
        if self.queue and self.queue[0][0] <= soon:
            self.now, _, what, about = heappop(self.queue)
            what(about)
            return False
        self.now = soon
        return soon == until


class Decisions(unittest.TestCase):
    def test_shaco_misses_no_moment(self):
        """He leaves, casts and throws as soon as he can. At first he noticed some things only after his next attack."""
        slow, picky, brief = {"model.reaction": 0.25}, {"model.companion_hits_feared": False}, {"companion.last_hits": 0}
        for changes in ({}, slow, picky, brief, {"shaco.mana": 200}):
            game = rules(changes)
            for setup in random_setups(150, seed=31):
                usual, restless = simulate(setup, game, record=True), Restless(setup, game, True).play()
                did, would = (
                    # The restless one remarks on missing mana each time he looks, but that is no act.
                    sorted((round(event.time, 5), event.kind, event.camp) for event in clear.events if event.kind != "no mana")
                    for clear in (usual, restless)
                )
                self.assertEqual(did, would)
                self.assertAlmostEqual(usual.mana, restless.mana, places=5)


class Boxes(unittest.TestCase):
    def test_a_box_that_never_arms_does_nothing(self):
        for setup in [GOOD] + random_setups(20):
            result = simulate(setup, rules({"box.arm_time": 1000}), record=True)
            self.assertEqual(result.damage["boxes"], 0)
            self.assertEqual(times(result, "springs"), [])

    def test_no_box_springs_before_it_is_armed(self):
        for setup in random_setups(60):
            result = simulate(setup, RULES, record=True)
            for camp in CAMPS:
                placed = times(result, "box", camp)
                for number, sprung in enumerate(times(result, "springs", camp)):
                    self.assertGreaterEqual(sprung - placed[number], RULES.box_arm - 1e-9)

    def test_cooldown_and_mana_limit_the_boxes(self):
        for setup in random_setups(120, seed=2):
            result = simulate(setup, RULES, record=True)
            boxes = [event for event in result.events if event.kind == "box"]
            self.assertLessEqual(len(boxes), sum(setup.early) + sum(setup.later))
            blue = (times(result, "cleared", "Blue Buff") + [999])[0]  # from here on the buff shortens cooldowns
            for before, after in zip(boxes, boxes[1:]):
                haste = RULES.blue_haste if before.time >= blue else 0
                self.assertGreaterEqual(after.time - before.time, RULES.box_cooldown * 100 / (100 + haste) - 1e-9)
            self.assertTrue(all(event.mana >= 0 for event in boxes))

    def test_without_mana_there_is_no_box(self):
        poor = rules({"shaco.mana": min(RULES.box_mana) - 1, "shaco.mana_per_level": 0})
        result = simulate(GOOD, poor, record=True)
        self.assertEqual(times(result, "box"), [])
        self.assertTrue(times(result, "no mana"))

    def test_early_boxes_wait_for_their_moment(self):
        result = simulate(GOOD, RULES, record=True)
        first, second = times(result, "box", "Red Buff")[:2]
        self.assertGreater(first, 25)
        self.assertAlmostEqual(second - first, RULES.box_cooldown + RULES.box_cast)
        self.assertLess(second + RULES.box_arm, RULES.spawn["Red Buff"])
        self.assertGreater(first + RULES.box_life, RULES.spawn["Red Buff"])


class Walks(unittest.TestCase):
    def longer(self, start, end, units):
        doc = copy.deepcopy(DOC)
        for side in SIDES:
            legs = doc["map"]["sides"][side]["legs"]
            way = legs.get(f"{start} - {end}") or legs[f"{end} - {start}"]
            way["walk"] += units
            way["hop"][0] += units
        return Rules(doc)

    def test_a_longer_walk_never_arrives_earlier(self):
        for number, setup in enumerate(random_setups(60, seed=3)):
            start, end = setup.order[number % 5 : number % 5 + 2]
            # Early boxes at the second camp would make him walk the first way before the fights, too, and change those.
            setup = setup._replace(early=(setup.early[0], 0))
            for units in (50, 800):
                before = simulate(setup, RULES, record=True)
                after = simulate(setup, self.longer(start, end, units), record=True)
                self.assertGreaterEqual(times(after, "arrive", end)[0] + 1e-9, times(before, "arrive", end)[0])

    def test_longer_walks_make_the_clear_slower(self):
        longer = rules({"model.walk_scale": 1.3})
        for setup in [GOOD] + random_setups(100, seed=4):
            self.assertGreater(simulate(setup, longer).time, simulate(setup, RULES).time)

    def test_a_faster_shaco_arrives_earlier(self):
        plan = one_camp("Krugs")
        slow, fast = (simulate(plan, rules({"shaco.move_speed": speed}), record=True) for speed in (325, 365))
        gone = [times(result, "arrive")[0] - times(result, "leave base")[0] for result in (slow, fast)]
        self.assertGreater(gone[0], gone[1])

    def test_a_little_longer_walks_rarely_help_and_never_much(self):
        """A box, a hit or a cooldown can then fall into a better moment. The report says how often that happens."""
        setups = random_setups(600, seed=10)
        usual = [simulate(setup, RULES).time for setup in setups]
        for scale, often, on_average in ((1.01, 0.05, 0.4), (1.05, 0.02, 2.5)):
            longer = rules({"model.walk_scale": scale})
            saved = [time - simulate(setup, longer).time for setup, time in zip(setups, usual)]
            self.assertLessEqual(sum(less > 1e-6 for less in saved), often * len(setups))
            self.assertLessEqual(max(saved), 8)
            self.assertLess(fmean(saved), -on_average)


class Leaving(unittest.TestCase):
    def left_alone(self, played_by, setups) -> int:
        """How many camps Shaco leaves to his boxes and the companion. Each of them has to die, and none may heal."""
        left = 0
        for setup in setups:
            result = simulate(setup, played_by, record=True)
            for event in result.events:
                if event.kind == "leave":
                    left += 1
                    self.assertEqual([other for other in times(result, "resets", event.camp) if other > event.time], [], setup)
                    self.assertGreaterEqual(times(result, "cleared", event.camp), [event.time], setup)
        return left

    def test_every_camp_that_shaco_leaves_dies_without_him(self):
        self.assertGreater(self.left_alone(RULES, random_setups(300, seed=12)), 100)

    def test_and_so_it_does_under_every_other_assumption(self):
        for number, (what, changes) in enumerate(what_ifs(RULES.doc)):
            with self.subTest(what):
                self.assertGreater(self.left_alone(rules(changes), random_setups(40, seed=number)), 10)

    def test_he_counts_on_the_boxes_for_mini_krugs_that_are_still_to_appear(self):
        plan = Setup("blue", ("Krugs", "Gromp"), (2, 0), (0,) * 6, "WQW", ())
        clear = simulate(plan, rules(box_damage(DOC, 900)), record=True)
        self.assertEqual(times(clear, "leave", "Krugs"), times(clear, "appear", "Krugs"))
        self.assertGreater(times(clear, "cleared", "Krugs")[0], times(clear, "leave", "Krugs")[0] + RULES.mini_delay)
        self.assertEqual(times(clear, "resets"), [])

    def test_a_shot_does_not_hit_mini_krugs_that_appear_at_the_same_moment(self):
        """The companion or a first box kills a Krug, a shot follows at once, and only then the Mini Krugs appear."""
        at_once = rules({"model.mini_spawn_delay": 0.0})
        setups = [setup for setup in random_setups(1500, seed=3) if setup.later[CAMPS.index("Krugs")] == 2]
        self.assertGreater(self.left_alone(at_once, setups), 100)


class HealthManaAndLevels(unittest.TestCase):
    MONSTERS = ("blue_sentinel", "gromp", "greater_murk_wolf", "crimson_raptor", "red_brambleback", "ancient_krug")

    def test_health_and_mana_stay_above_zero_or_the_clear_fails(self):
        hits = {name: DOC["groups"][name]["items"]["attack_damage"]["value"] for name in self.MONSTERS}
        harder = rules({f"{name}.attack_damage": 4 * damage for name, damage in hits.items()})
        deaths = 0
        for setup in random_setups(120, seed=5):
            for monsters in (RULES, harder):
                result = simulate(setup, monsters, record=True)
                for time, health, most, mana, most_mana in result.samples:
                    self.assertGreaterEqual(mana, 0)
                    self.assertLessEqual(mana, most_mana + 1e-9)
                    self.assertLessEqual(health, most + 1e-9)
                    self.assertTrue(health > 0 or (not result.ok and time == result.events[-1].time))
                if not result.ok:
                    deaths += 1
                    self.assertEqual(result.health, 0)
                    self.assertTrue(result.reason.startswith("killed by the "))
                    self.assertEqual(result.events[-1].kind, "failed")
                    self.assertEqual(result.time, RULES.give_up)  # an early death is no fast clear
        self.assertGreater(deaths, 10)

    def test_a_clear_that_takes_too_long_fails(self):
        result = simulate(GOOD, rules({"model.give_up_after": 100}))
        self.assertFalse(result.ok)
        self.assertEqual((result.time, result.reason), (100, "not done in time"))

    def test_random_plans_finish_long_before_the_limit(self):
        """The data file says that the limit only stops a plan that cannot finish."""
        clears = [simulate(setup, RULES) for setup in random_setups(300, seed=21)]
        self.assertEqual([clear.reason for clear in clears if not clear.ok], [])

    def test_levels_follow_experience(self):
        steps = DOC["groups"]["experience"]["items"]["for_level"]["value"]
        treat = DOC["groups"]["companion"]["items"]
        for setup in random_setups(40, seed=6):
            result = simulate(setup, RULES, record=True)
            total, first = 0, treat["first_experience"]["value"]
            cleared = sorted((time, camp) for camp in CAMPS for time in times(result, "cleared", camp))
            for time, camp in cleared:
                for kind, number in DOC["camps"]["items"][camp]["monsters"]:
                    total += number * self.worth(kind)
                total += treat["experience"]["value"] + first
                first = 0
                level = 1 + sum(total >= step for step in steps)
                self.assertEqual([event.level for event in result.events if event.time <= time][-1], level)
            self.assertEqual(result.level, level)

    def worth(self, kind):
        """The experience of a monster and of everything it splits into."""
        items = DOC["groups"][kind]["items"]
        parts = items.get("splits_into", {"value": 0})["value"]
        return items["experience"]["value"] + (parts * self.worth("mini_krug") if parts else 0)

    def test_skills_are_taken_in_the_planned_order(self):
        result = simulate(GOOD._replace(skills="WEQ"), RULES, record=True)
        self.assertEqual([event.detail for event in result.events if event.kind == "level"][:2], [(2, "E"), (3, "Q")])


class TheWholeClear(unittest.TestCase):
    def test_every_monster_loses_all_its_health_and_no_more(self):
        def health(kind):
            items = DOC["groups"][kind]["items"]
            return items["health"]["value"] + items.get("splits_into", {"value": 0})["value"] * RULES.mini.health

        total = sum(number * health(kind) for camp in CAMPS for kind, number in DOC["camps"]["items"][camp]["monsters"])
        for setup in random_setups(40, seed=7):
            result = simulate(setup, RULES)
            if not any(event.kind == "resets" for event in simulate(setup, RULES, record=True).events):
                self.assertAlmostEqual(sum(result.damage.values()), total, places=6)

    def test_the_timeline_does_not_change_the_clear(self):
        for setup in random_setups(100, seed=8):
            plain, recorded = simulate(setup, RULES), simulate(setup, RULES, record=True)
            self.assertEqual((plain.ok, plain.reason, plain.level), (recorded.ok, recorded.reason, recorded.level))
            for name in ("time", "health", "mana"):
                self.assertAlmostEqual(getattr(plain, name), getattr(recorded, name), places=8)
            self.assertEqual((plain.events, plain.samples), ((), ()))
            self.assertEqual([event.time for event in recorded.events], sorted(event.time for event in recorded.events))

    def test_camps_die_and_the_last_kill_ends_the_clock(self):
        result = simulate(GOOD, RULES, record=True)
        self.assertTrue(result.ok)
        self.assertEqual({event.camp for event in result.events if event.kind == "cleared"}, set(CAMPS))
        self.assertEqual(max(times(result, "cleared")), result.time)

    def test_map_side_and_first_camp_are_two_choices(self):
        for side in SIDES:
            for first in CAMPS:
                order = (first,) + tuple(camp for camp in CAMPS if camp != first)
                result = simulate(GOOD._replace(side=side, order=order), RULES, record=True)
                self.assertTrue(result.ok)
                self.assertEqual(next(event.camp for event in result.events if event.kind == "arrive"), first)

    def test_smite_follows_the_plan_and_the_charges(self):
        damage = DOC["groups"]["smite"]["items"]["damage"]["value"]
        for setup in random_setups(60, seed=9):
            result = simulate(setup, RULES, record=True)
            used = [event for event in result.events if event.kind == "smite"]
            self.assertLessEqual({event.camp for event in used}, set(setup.smite))
            self.assertLessEqual(result.damage["Smite"], damage * len(used))
            recharged = RULES.smite_clock + RULES.smite_recharge
            for number, event in enumerate(used):
                self.assertGreaterEqual(event.time, 0 if number < RULES.smite_start else recharged)

    def test_impossible_plans_are_refused(self):
        for wrong, words in (
            ({"side": "Red Buff"}, "side must be blue or red"),
            ({"order": ("Gromp",) * 6}, "order must name different camps"),
            ({"order": ("Dragon",) + GOOD.order[1:]}, "order must name different camps"),
            ({"order": ()}, "order must name different camps"),
            ({"early": (-1, 0)}, "early needs"),
            ({"early": (1,)}, "early needs"),
            ({"later": (1,) * 5}, "later needs"),
            ({"later": (1, 1, 1, 1, 1, -1)}, "later needs"),
            ({"skills": "QWE"}, "levels 1 to 3 cannot be"),
            ({"skills": "WWE"}, "levels 1 to 3 cannot be"),
            ({"smite": ("Baron",)}, "Smite needs camps from the order"),
        ):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, words):
                simulate(GOOD._replace(**wrong), RULES)
        with self.assertRaisesRegex(ValueError, "Smite needs"):
            simulate(one_camp("Gromp")._replace(smite=("Krugs",)), RULES)


if __name__ == "__main__":
    unittest.main()
