import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from html import escape, unescape
from pathlib import Path

from shaco_clear import report, study, wording
from shaco_clear.charts import CHARTS
from shaco_clear.data import CAMPS, SIDES, assumptions, disagreements
from shaco_clear.rules import Rules
from shaco_clear.simulator import Setup, simulate
from shaco_clear.wording import apart, box_plan, clock, counted

from .support import DOC, RULES, findings, random_setups, rules, times

ROOT = Path(__file__).parent.parent
POOR = rules({"shaco.mana": min(RULES.box_mana) - 1, "shaco.mana_per_level": 0})  # here Shaco cannot pay for a box
NUMBERS = {counted(number, "box"): number for number in range(1, 7)} | {"none": 0}


def words(**changes) -> str:
    """The report about the same findings, except for some changes."""
    return report.markdown(findings()._replace(**changes))


def page(**changes) -> str:
    """What a reader sees of the page about them, with ordinary spaces."""
    shown = re.sub(r"(?s)<(style|script|svg|title).*?</\1>|<[^>]+>", "\n", report.page(findings()._replace(**changes)))
    return " ".join(unescape(shown).split())


def table(text: str, *head) -> list:
    """The rows of the table with these column names."""
    lines = text.splitlines()
    rows = lines[lines.index(f"| {' | '.join(head)} |") + 2 :]
    return [tuple(row[2:-2].split(" | ")) for row in rows[: rows.index("")]]


def names(words: str) -> list:
    """The parts of "a, b and c"."""
    return [] if words == "none" else re.split(", | and ", words)


class ThePlan(unittest.TestCase):
    """A reader has nothing but the words. So the words of a plan are turned back into the plan."""

    def read(self, plan: dict) -> Setup:
        order = (plan["Start on"], *names(plan["Then"]))
        early = re.findall(r"(\w+ box(?:es)?) at ([^,]+)", plan["Boxes before the camps appear"])
        early = {camp: NUMBERS[boxes] for boxes, camp in early}
        later = dict.fromkeys(CAMPS, 0)
        for part in plan["Boxes once you are there"].split("; "):
            boxes, _, camps = part.partition(" at ")
            later |= dict.fromkeys(CAMPS if camps in ("every camp", "") else names(camps), NUMBERS[boxes])
        return Setup(
            side=plan["Map side"],
            order=order,
            early=(early.get(order[0], 0), early.get(order[1], 0)),
            later=tuple(later[camp] for camp in CAMPS),
            skills="".join(re.findall(r"\((.)\)", plan["Levels 1 to 3"])),
            smite=tuple(camp for camp in CAMPS if camp in names(plan["Smite"])),
        )

    def test_the_words_give_the_setup_back(self):
        for setup in random_setups(300, seed=20) + [findings().best.setup._replace(later=(number,) * 6) for number in range(3)]:
            self.assertEqual(self.read(dict(wording.plan(setup))), setup)

    def test_both_reports_print_the_best_setup(self):
        best = findings().best.setup
        head = words().split("\n## ")[0]
        self.assertEqual(self.read(dict(re.findall(r"^- ([^:\n]+): (.+)$", head, re.M))), best)
        facts = re.findall(r"<div><dt>(.+?)</dt><dd>(.+?)</dd></div>", report.page(findings()).split("</header>")[0])
        self.assertEqual(self.read({name: how.replace("\u00a0", " ") for name, how in facts}), best)

    def test_the_first_box_stands_first(self):
        """A box at the second camp is placed on the way to the first one."""
        plan = dict(wording.plan(findings().best.setup._replace(order=CAMPS, early=(1, 2))))
        self.assertEqual(plan["Boxes before the camps appear"], "two boxes at Gromp, then one box at Blue Buff")

    def test_boxes_are_numbered_in_the_order_of_the_route(self):
        order = ("Krugs", "Raptors", "Blue Buff", "Gromp", "Wolves", "Red Buff")
        setup = Setup("red", order, early=(2, 1), later=(1, 2, 3, 0, 1, 2), skills="WQW", smite=())
        self.assertEqual(box_plan(setup), "2+2, 1+0, 1, 2, 3, 1")

    def test_differences_name_what_is_different_and_nothing_else(self):
        best = Setup("red", CAMPS, (2, 0), (1, 2, 1, 1, 1, 1), "WQW", ("Wolves", "Red Buff"))
        route = ("Gromp", "Blue Buff", *CAMPS[2:])
        for other, expected in (
            (best, ""),
            (best._replace(side="blue"), "on the blue side"),
            (best._replace(order=route), "Gromp, Blue Buff, Wolves, Raptors, Red Buff, Krugs; boxes 2+2, 1, 1, 1, 1, 1"),
            (best._replace(early=(0, 2)), "boxes 1, 2+2, 1, 1, 1, 1"),
            (best._replace(later=(1,) * 6), "boxes 2+1, 1, 1, 1, 1, 1"),
            (best._replace(skills="WEQ", smite=("Krugs",)), "skills W E Q; Smite at Krugs"),
            (best._replace(smite=()), "no Smite"),
        ):
            self.assertEqual(wording.differences(best, other), expected)


class TheSteps(unittest.TestCase):
    def test_they_follow_the_clear(self):
        best = findings().best
        blocks = re.findall(r"^\d\. \*\*(.+)\*\*, (\S+) to (\S+)\n((?:   - .+\n)+)", words(), re.M)
        self.assertEqual([camp for camp, *_ in blocks], list(best.setup.order))
        self.assertTrue(blocks[0][3].startswith(f"   - {clock(times(best, 'leave base')[0])} Leave the base.\n"))
        for camp, start, end, lines in blocks:
            self.assertEqual(start, clock(max(times(best, "arrive", camp) + times(best, "appear", camp))))
            self.assertEqual(end, clock(times(best, "cleared", camp)[0]))
            for kind, said in (("box", "Place a"), ("leave", r"Leave\."), ("hop", "Use Deceive")):
                self.assertEqual(re.findall(rf"- (\S+) {said}", lines), list(map(clock, times(best, kind, camp))), (camp, said))
            boxes = re.findall(r"Place (a|another) box", lines)
            self.assertEqual(boxes[1:], ["another"] * len(boxes[1:]))
            self.assertEqual(boxes[:1], ["a"] * bool(times(best, "box", camp)))
            kills = [event for event in best.events if event.kind in ("cleared", "level")]
            last = [event for event in kills if event.time == times(best, "cleared", camp)[0]][-1]
            self.assertIn(f"   - Now: {last.health:.0f} health, {last.mana:.0f} mana, level {last.level}\n", lines)
        for kind, said in (("smite", r"Smite .+ at ([\d,]+) health\."), ("level", r"Level (\d): take")):
            events = [event for event in best.events if event.kind == kind]
            facts = [(clock(event.time), f"{event.detail[kind == 'smite']:,.0f}") for event in events]
            self.assertEqual(re.findall(rf"- (\S+) {said}", words()), facts)

    def test_every_clear_can_be_told(self):
        """Also one in which a box has no mana, a camp gives up the chase or raptors walk to Red Buff."""
        kinds, said, left, setups = set(), set(), set(), random_setups(300, seed=21)
        finish = {(0, True): "companion finishes", (1, False): "box finishes", (1, True): "box and the companion finish"}
        finish |= {(2, False): "boxes finish", (2, True): "boxes and the companion finish"}  # by the boxes that still fire
        strong = rules(study.box_damage(DOC, 900))  # then the early boxes finish the first camp alone, even a single one
        alone = setups[0]._replace(order=("Raptors", "Blue Buff", "Gromp", "Krugs", "Wolves", "Red Buff"))
        clears = [simulate(alone._replace(early=(boxes, 0)), strong, record=True) for boxes in (1, 2)]
        clears.append(simulate(setups[0], POOR, record=True))
        for boxes, armed in ((2, 1), (3, 1), (3, 2)):  # the others are not armed yet when the camp appears
            quick = {"box.cooldown": 5}
            down = times(simulate(alone._replace(early=(boxes, 0)), rules(quick), record=True), "box", "Raptors")
            quick["box.arm_time"] = RULES.spawn["Raptors"] - (down[armed - 1] + down[armed]) / 2
            clears.append(simulate(alone._replace(early=(boxes, 0)), rules(quick), record=True))
        spring = {(1, 1): "The box springs.", (2, 2): "Both boxes spring.", (3, 3): "All three boxes spring."}
        spring |= {(1, 2): "One of the two boxes springs.", (1, 3): "One of the three boxes springs."}
        spring |= {(2, 3): "Two of the three boxes spring."}
        sprung = set()
        for clear in clears + [simulate(setup, RULES, record=True) for setup in setups]:
            kinds |= {event.kind for event in clear.events}
            blocks = wording.steps(clear)
            for event in clear.events:
                if event.kind == "leave":
                    helpers = min(event.detail[0], 2), event.detail[1] > 0
                    left.add(helpers)
                    lines = next(block["lines"] for block in blocks if block["camp"] == event.camp)
                    self.assertIn((event.time, f"Leave. The {finish[helpers]} this camp."), lines)
                elif event.kind == "appear":
                    there = [time for time in times(clear, "box", event.camp) if time <= event.time]
                    boxes = times(clear, "springs", event.camp).count(event.time), len(there)
                    sprung.add(boxes)
                    lines = next(block["lines"] for block in blocks if block["camp"] == event.camp)
                    about = [text.partition(". ")[2] for time, text in lines if " appear" in text]
                    self.assertEqual(about, [spring[boxes]] if boxes[0] else [])
            for kind, sentence in (
                ("potion", "Drink the potion."),
                ("pulled", "The wounded Raptors walk after you."),
                ("joined", "The wounded Raptors reach you."),
            ):
                self.assertEqual([time for block in blocks for time, text in block["lines"] if text == sentence], times(clear, kind))
            for block in blocks:
                for kind, sentence in (
                    ("shiv", "Throw Two-Shiv Poison whenever it is ready."),
                    ("no mana", "Too little mana for the planned box, so it has to wait."),
                ):  # once for each camp is enough
                    said_at = [time for time, text in block["lines"] if text == sentence]
                    self.assertEqual(said_at, times(clear, kind, block["camp"])[:1])
                self.assertEqual([time for time, _ in block["lines"]], sorted(time for time, _ in block["lines"]))
                self.assertIsNotNone(block["start"])
                self.assertEqual(block["end"], times(clear, "cleared", block["camp"])[0])
                self.assertTrue(any(re.search(r" dies?\.$", text) for _, text in block["lines"]))
                for (time, text), (later, after) in zip(block["lines"], block["lines"][1:]):  # the kill comes before its level
                    self.assertFalse(later - time < 1e-6 and text.startswith("Level") and re.search(r" dies?\.$", after))
                said |= {text.split(".")[0] for _, text in block["lines"] if text.startswith(block["camp"])}
        self.assertLessEqual({"no mana", "potion", "resets", "pulled", "joined", "leave", "hop"}, kinds)
        self.assertEqual(left, set(finish))
        self.assertLessEqual(set(spring), sprung)
        for camp in CAMPS:  # Gromp dies, but the Wolves die
            s = "" if camp in ("Wolves", "Raptors", "Krugs") else "s"
            about = {words for words in said if words.startswith(camp)}
            self.assertLessEqual({f"{camp} appear{s}", f"{camp} die{s}"}, about)
            self.assertLessEqual(about, {f"{camp} appear{s}", f"{camp} die{s}", f"{camp} give{s} up the chase and heal{s}"})
        self.assertGreater(sum("chase" in words for words in said), 3)


class Numbers(unittest.TestCase):
    """The numbers in sentences and tables, compared with the findings."""

    @classmethod
    def setUpClass(cls):
        cls.text = words()

    def said(self, pattern: str) -> tuple:
        """What stands in the brackets of the pattern."""
        found = re.search(pattern, self.text)
        self.assertIsNotNone(found, pattern)
        return found.groups()

    def test_the_headline_is_a_simulated_time(self):
        best = findings().best
        time = clock(simulate(best.setup, RULES).time)
        self.assertTrue(self.text.startswith(f"# {time} is the fastest first clear"))
        self.assertIn(f"Start on {best.setup.order[0]} and finish with {best.setup.order[-1]} at {time} on the game clock. ", self.text)
        self.assertIn("This is the time of a simulated clear, not a prediction.", self.text)
        self.assertIn(f"patch {DOC['patch_notes_name']}, which the game files call {DOC['patch']}.", self.text)

    def test_the_time_of_a_real_player(self):
        slow = simulate(findings().best.setup, rules({"model.reaction": 0.1})).time
        self.assertIn(f"With 0.1 s lost before every attack, box and throw, the same plan takes {clock(slow)}.", self.text)

    def test_slower_hands_in_the_data_are_not_called_perfect(self):
        perfect = ("The simulator has perfect hands.", "the simulator never hesitates.")
        lost, slow = "The simulator loses 0.25 s before every attack, box and throw.\n", rules({"model.reaction": 0.25})
        published = DOC["real_clears"][0]["time"]
        guide = findings().guide._replace(clear=findings().guide.clear._replace(time=published - 3))
        for some, said in ((RULES, (True, True, False)), (slow, (False, False, True))):
            text = words(rules=some, guide=guide)
            self.assertEqual(tuple(sentence in text for sentence in (*perfect, lost)), said)

    def test_who_does_the_damage(self):
        dealt = findings().best.damage
        shares = dict(share.rsplit(" ", 1) for share in names(*self.said(r"Who does the damage: (.+)\.")))
        parts = {name: health / sum(dealt.values()) for name, health in dealt.items()}
        self.assertEqual(shares, {name: f"{part:.0%}" for name, part in parts.items() if part >= 0.005})
        self.assertEqual([dealt[name] for name in shares], sorted((dealt[name] for name in shares), reverse=True))
        few = findings().best._replace(damage={"red burn": 4.0, "boxes": 700.0, "Smite": 296.0, "attacks": 0.0})
        self.assertIn("Who does the damage: boxes 70% and Smite 30%.\n", words(best=few))

    def test_the_lowest_health_and_mana(self):
        samples = findings().best.samples
        for name, column in (("Health", 1), ("Mana", 3)):
            when, points, most = self.said(rf"{name} is lowest at (\S+), with (\d+) of (\d+) points\.")
            lowest = min(sample[column] for sample in samples)
            self.assertEqual(points, f"{lowest:.0f}")
            self.assertIn((when, most), [(clock(s[0]), f"{s[column + 1]:.0f}") for s in samples if s[column] == lowest])

    def test_potion_and_missing_mana_are_told_when_they_happen(self):
        clears = [simulate(setup, some, record=True) for setup in random_setups(20, seed=22) for some in (RULES, POOR)]
        few = clears[0].setup._replace(early=(0, 0), later=(1, 0, 0, 0, 0, 0))  # Shaco is too poor for any box
        clears += [simulate(few._replace(later=later), POOR, record=True) for later in (few.later, (0, 1, 0, 1, 0, 0))]
        waits = " has to wait for mana."
        for kind, camps, sentence in (
            ("potion", 0, "Shaco does not need his potion."),
            ("potion", 1, "Shaco drinks his potion on the way."),
            ("no mana", 0, f"No box{waits}"),
            ("no mana", 1, f"At one camp a box{waits}"),
            ("no mana", 2, f"At two camps a box{waits}"),
        ):
            clear = next(clear for clear in clears if len({event.camp for event in clear.events if event.kind == kind}) == camps)
            text = words(best=clear)
            self.assertIn(sentence, text)
            self.assertEqual((text.count("potion."), text.count(waits)), (1, 1))

    def test_the_readout_and_the_table_of_the_clear(self):
        best = findings().best
        rows = json.loads(re.search(r'id="readouts">(.*?)</script>', report.page(findings())).group(1))["clear_timeline"]
        self.assertEqual(len(rows), int(best.time) + 1)
        self.assertTrue(rows[0].startswith("0:00.0, in the base: health "))
        for time, row in enumerate(rows):
            when, where, health, mana = re.fullmatch(r"(\S+), (.+): health (\d+), mana (\d+)", row).groups()
            self.assertEqual(when, clock(time))
            before = [sample for sample in best.samples if sample[0] <= time][-1]
            after = next(sample for sample in best.samples if sample[0] > time or sample[0] == best.time)
            for column, points in ((1, health), (3, mana)):
                low, high = sorted((before[column], after[column]))
                self.assertTrue(low - 0.5 <= int(points) <= high + 0.5, row)
            camp = next((camp for camp in CAMPS if where.endswith(camp)), None)
            arrive, appear = (times(best, kind, camp)[0] for kind in ("arrive", "appear"))
            span = {
                "in the base": (0, times(best, "leave base")[0]),
                f"on the way to {camp}": (times(best, "leave base")[0], arrive),
                f"waiting at {camp}": (arrive, appear),
                camp: (max(arrive, appear), min(times(best, "leave", camp) + times(best, "cleared", camp))),
            }[where]
            self.assertTrue(span[0] <= time < span[1], row)
        tens = [(row.split(", ")[0], *re.findall(r"\d+", row.split(": ")[1])) for row in rows[::10]]
        self.assertEqual([row[:1] + row[2:] for row in table(self.text, "Clock", "Where", "Health", "Mana")], tens)

    def test_the_other_good_clears(self):
        """The old chart had eight equal rows, because the Smite camp and the map side were missing."""
        best, clears = findings().best, findings().good_clears
        rows = table(self.text, "Time", "Behind", "Map side", "Route", "Boxes", "Skills", "Smite")
        self.assertEqual(len({row[2:] for row in rows}), len(clears))
        for row, clear in zip(rows, clears):
            setup, late = clear.setup, clear.time - best.time
            self.assertEqual(row[:3], (clock(clear.time), apart(late) if late else "fastest", setup.side))
            self.assertEqual(row[3:6], (", ".join(setup.order), box_plan(setup), " ".join(setup.skills)))
            self.assertEqual(names(row[6]), [camp for camp in setup.order if camp in setup.smite])
        others = [clear for clear in findings().starts if clear.setup.order[0] != best.setup.order[0]]
        costs = [(clear.setup.order[0], f"{clear.time - best.time:.1f}") for clear in others]
        self.assertEqual(re.findall(r"Starting on (.+?) costs (\S+) s\.", self.text), [costs[0], costs[-1]])
        self.assertEqual(costs, sorted(costs, key=lambda cost: float(cost[1])))

    def test_a_clear_that_is_the_best_in_two_ways_is_listed_once(self):
        starts = findings().starts
        both = findings()._replace(other_side=starts[2])  # the best start at a camp can also be the best on the other side
        self.assertEqual(both.good_clears, starts)

    def test_the_checks_of_the_answer(self):
        f = findings()
        ranks = table(self.text, "Part of the space", "Setups", "Rank", "Fastest")
        self.assertEqual(ranks, [(rank.what, f"{rank.size:,}", f"{rank.rank:,}", clock(rank.best)) for rank in f.ranks])
        for sentence in (
            f"This run played {f.simulated:,} different clears, and none is faster.",
            f"All {f.small.space.size:,} setups in it were played, and the fastest takes {clock(f.small.time)}.",
            f"and with {f.wobble.tried - 2} random errors of up to one pixel. "
            f"The time of this clear moved by {apart(f.wobble.least)} to {apart(f.wobble.most)}. "
            f"In {f.wobble.first} of {f.wobble.tried} cases no good clear from another camp was faster.",
        ):
            self.assertIn(sentence, self.text)

    def test_the_comparison_with_the_guide(self):
        guide, published = findings().guide, DOC["real_clears"][0]["time"]
        for time, compared in ((published - 2.8, "2.8 s faster"), (published + 1.3, "1.3 s slower")):
            text = words(guide=guide._replace(clear=guide.clear._replace(time=time), slow=published + 9))
            self.assertIn(f"gives {wording.minutes(published)} as the fastest route for patch ", text)
            self.assertIn(f" takes {clock(time)} here, so the simulator is {compared}.", text)
            hesitates = "One likely reason: the simulator never hesitates. With 0.1 s lost before every attack, box and throw, "
            self.assertEqual(hesitates + f"the same clear takes {clock(published + 9)}." in text, "faster" in compared)
        self.assertIn(f" takes {clock(guide.clear.time)} here, so the simulator is ", self.text)

    def test_the_raptor_of_the_guide(self):
        clear, raptor = findings().guide.clear, RULES.monsters["Raptors"][0]
        left = next((dict(event.detail).get(raptor.title) for event in clear.events if event.kind == "pulled"), None)
        sentence = f"down to about {DOC['guide_check']['value']} health. Here {left or 0:,.0f} of {raptor.health:,} are left."
        self.assertEqual(sentence in self.text, left is not None)

    def test_the_table_of_the_assumptions(self):
        rows = findings().what_ifs
        said = table(self.text, "Change", "Time", "Difference", "Better plan")
        self.assertEqual(sorted(row[:3] for row in said), sorted((row.what, clock(row.time), apart(row.change)) for row in rows))
        order = [next(row.change for row in rows if row.what == line[0]) for line in said]
        self.assertEqual(order, sorted(order))
        for line in said:
            row = next(row for row in rows if row.what == line[0])
            plan = f"{row.gain:.1f} s faster: {wording.differences(findings().best.setup, row.better)}"
            self.assertEqual(line[3], plan if row.gain >= 0.05 else "none found")
        least, most, none, tried = self.said(r"takes between (\S+) and (\S+)\. In (\d+) of (\d+) cases we find no better plan ")
        changed = sorted(row.time for row in rows)
        self.assertEqual((least, most), (clock(changed[0]), clock(changed[-1])))
        self.assertEqual((int(none), int(tried)), (sum(line[3] == "none found" for line in said), len(rows)))

    def test_the_tables_about_the_model(self):
        race, learner = findings().race, findings().learner
        rows = {row[:2]: row[2:] for row in table(self.text, "Method", "Clears", "Mean best", "Best run", "Worst run")}
        runs = {("Model-guided search", "40"): race.finals["model"], ("Local search", "40"): race.finals["local"]}
        runs |= {("Random search", "40"): race.finals["random"], ("Local search", "120"): race.longer}
        self.assertEqual(rows, {name: (clock(sum(t) / len(t)), clock(min(t)), clock(max(t))) for name, t in runs.items()})
        quarters = table(self.text, "Held-out clears", "Mean simulated", "Mean guess", "Mean error")
        points = sorted(learner.points)
        for number, row in enumerate(quarters):
            part = points[10 * number : 10 * number + 10]
            truth, guess, error = (sum(column) / 10 for column in zip(*((a, b, abs(a - b)) for a, b in part)))
            self.assertEqual(row[1:], (clock(truth), clock(guess), f"{error:.1f} s"))
        self.assertEqual(len(quarters), 4)
        self.assertIn(
            f"learned from 60 random clears and guessed 40 others. The mean error is {learner.error:.1f} s. "
            f"Always guessing the mean gives {learner.plain_error:.1f} s. The rank correlation is {learner.correlation:.2f}, "
            f"and {learner.fast_correlation:.2f} within the fastest quarter.",
            self.text,
        )

    def test_all_assumptions_and_disagreements_are_listed_with_their_value(self):
        said = dict(re.findall(r"^- \*\*(.+?): (.+)\.\*\* ", self.text, re.M))
        listed = [item for _, _, item in assumptions(DOC) + disagreements(DOC)]
        self.assertEqual(list(said), list(dict.fromkeys(item["title"] for item in listed)))
        for item in listed:
            value, shown = item["value"], said[item["title"]]
            if isinstance(value, bool):
                self.assertEqual(shown, "yes" if value else "no")
            elif isinstance(value, str):
                self.assertEqual(shown, value)
            else:
                share = 100 if item["unit"].startswith("share ") else 1
                number = re.match(r"[\d.,]+", shown).group().replace(",", "")
                self.assertAlmostEqual(float(number), share * value, msg=item["title"])
        for _, _, item in disagreements(DOC):
            other = item["disagreement"]["other"]
            self.assertIn(f"Other value: {other if isinstance(other, str) else f'{other:,g}'} (", self.text)


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page, cls.visible, cls.text = report.page(findings()), page(), words()

    def test_the_page_says_all_that_the_text_says(self):
        for line in self.text.splitlines():  # without the signs of Markdown, and without the colon after a name
            for part in re.split(r"^ *(?:[#\-]+|\d\.) |!\[.*|\*\*|\]\(.*|\[| ?\|(?: ?---)* ?|: ", line):
                self.assertIn(part.strip(" .,:"), self.visible)

    def test_camps_are_named_and_never_numbered(self):
        for text in (self.visible, self.text):
            self.assertNotRegex(text, r"(?i)\bindex\b")

    def test_side_and_first_camp_have_their_own_names(self):
        plan = dict(re.findall(r"^- ([^:\n]+): (.+)$", self.text.split("##")[0], re.M))
        self.assertIn(plan["Map side"], SIDES)
        self.assertIn(plan["Start on"], CAMPS)

    def test_all_sources_are_linked(self):
        for source in DOC["sources"].values():
            self.assertIn(f"]({source['url']})", self.text)
            self.assertIn(f'href="{escape(source["url"])}"', self.page)

    def test_the_page_needs_nothing_else(self):
        self.assertNotRegex(self.page, r"<(link|img|iframe|object|embed)\b|\bsrc=|@import|url\((?!\"?data:)")
        links = set(re.findall(r'href="([^"]+)"', self.page))
        self.assertEqual(links, {source["url"] for source in DOC["sources"].values()})

    def test_each_chart_is_drawn_for_wide_and_for_narrow_screens(self):
        for name, draw in CHARTS.items():
            figure = self.page.split(f'<figure class="{name}" data-chart="{name}">')[1].split("</figure>")[0]
            self.assertIn(draw(findings(), True).svg("wide"), figure)
            self.assertIn(draw(findings(), False).svg("narrow"), figure)

    def test_the_readouts_match_the_charts(self):
        rows = json.loads(re.search(r'id="readouts">(.*?)</script>', self.page).group(1))
        self.assertEqual(set(rows), {"clear_timeline", "search_comparison"})
        tracks = re.findall(r'viewBox="0 0 (\S+) (\S+)"[^>]* data-track="(\S+) (\S+) (\S+) (\S+)"', self.page)
        self.assertEqual(len(tracks), 4)  # two charts, each for wide and for narrow screens
        for width, height, left, right, top, bottom in (map(float, track) for track in tracks):
            self.assertTrue(0 < left < right < width and 0 < top < bottom < height)
        curves = findings().race.curves
        self.assertEqual(len(rows["search_comparison"]), findings().race.budget - 19)
        for number, row in enumerate(rows["search_comparison"], 20):
            model, local, luck = (clock(curves[name][number - 1]) for name in ("model", "local", "random"))
            self.assertEqual(row, f"After {number} clears: model-guided search {model}, local search {local}, random search {luck}")

    def test_both_reports_name_the_publisher_line(self):
        for text in (self.visible, self.text):
            self.assertIn("This project is not endorsed by Riot Games and uses no Riot artwork.", text)


class Lines(unittest.TestCase):
    def test_short_parts_stay_with_the_word_before_them(self):
        """A space that does not break a line is marked with _ here."""
        for text, expected in (
            ("The share comes every: 5 s", "The share comes every:_5_s"),
            ("Mini Krugs appear after: 1 s", "Mini Krugs appear after:_1_s"),
            ("Level 2: take Deceive (Q).", "Level 2: take Deceive_(Q)."),
            ("Potion below: 50% of maximum health", "Potion below: 50% of maximum health"),
            ("From Red Buff to Krugs", "From Red_Buff to Krugs"),
            ("a < b", "a &lt; b"),
        ):
            self.assertEqual(report._html(text), expected.replace("_", "\u00a0"))


class HonestWords(unittest.TestCase):
    """The text follows the numbers, also when they are bad."""

    def race(self, model, local, longer, runs=6):
        curves = {"model": [200.0] * 39 + [model], "local": [200.0] * 39 + [local], "random": [200.0] * 40}
        return study.Race(40, {"model": [model] * runs, "local": [local] * runs, "random": [200.0] * runs}, [longer] * runs, curves)

    def test_does_the_model_help(self):
        for model, local, runs, verdict in (
            (160.0, 170.0, 6, "Yes, for the same number of clears. After 40 simulated clears the model is 10.0 s ahead of local search"),
            (170.0, 160.0, 6, "No. After 40 simulated clears the model is 10.0 s behind local search"),
            (160.0, 170.0, 2, "This run cannot tell. After 40 simulated clears the model is 10.0 s ahead of local search"),
        ):  # two runs prove nothing, however far they are apart
            text = words(race=self.race(model, local, 158.0, runs))
            self.assertIn(f"{verdict} and {200 - model:.1f} s ahead of random search. These are means of {runs} runs. Each run ", text)
            self.assertIn(f"In {runs * (model < local)} of {runs} runs the model did at least as well as local search. ", text)
            self.assertIn(f"Luck alone would give such a difference between the two in {2 / 2**runs:.0%} of all cases.\n", text)
        self.assertIn("such a difference between the two in less than 1% of all cases.\n", words(race=self.race(160.0, 170.0, 158.0, 12)))
        self.assertIn("In 6 of 6 runs the model did at least as well", words(race=self.race(170.0, 170.0, 158.0)))
        self.assertIn("and 20.0 s behind random search.", words(race=self.race(220.0, 170.0, 158.0)))

    def test_what_the_model_costs(self):
        unclear = "Luck alone can explain this difference. So this run cannot tell which one gets further in the same time.\n"
        for longer, runs, verdict in (
            (159.0, 6, "So in the same time, local search gets further.\n"),
            (161.0, 6, "So the model is worth its time, too.\n"),
            (161.0, 2, unclear),
            (160.0, 6, unclear),
        ):
            race = self.race(160.0, 170.0, longer, runs)
            self.assertIn(f"Then its mean is {clock(longer)}, against 2:40.0 for the model. {verdict}", words(race=race))
        mixed = [150.0, 151.0, 152.0, 170.0, 171.0, 172.0]  # half a second behind on average, but by turns far ahead and far behind
        self.assertIn(unclear, words(race=self.race(160.0, 170.0, 161.0)._replace(longer=mixed)))

    def test_what_luck_can_do(self):
        """Three leads of 1, 1 and 4 s. Of the eight ways to give them signs, two are as far from zero."""
        self.assertEqual(report.chance([1.0, 1.0, 4.0]), 2 / 8)
        self.assertEqual(report.chance([1.0, -1.0, 4.0]), 6 / 8)  # the sum is 4, and only -1, -1, 4 and its mirror give less
        self.assertEqual(report.chance([0.0, 0.0]), 1)

    def test_a_late_lead_of_the_model_is_told(self):
        race = self.race(160.0, 195.0, 158.0)
        for first, behind, told in ((0, 30, True), (25, 5, True), (0, 19, False)):  # the chart starts at clear 20
            slower = [190.0] * first + [200.0] * behind
            curves = race.curves | {"model": slower + [160.0] * (40 - len(slower)), "local": [195.0] * 40}
            sentence = f"The model leads for good only after clear {len(slower)}."
            self.assertEqual(sentence in words(race=race._replace(curves=curves)), told)

    def test_changes_without_a_difference_are_listed(self):
        rows = [row._replace(change=0.05) for row in findings().what_ifs]
        self.assertNotIn("difference to this plan: ", words(what_ifs=rows))
        for less, little in ((0.0, "no difference"), (0.04, "less than 0.1 s of difference")):
            rows[0] = rows[0]._replace(what="Fear lasts longer", change=less)
            rows[2] = rows[2]._replace(what="Shaco is slower", change=-less)
            self.assertIn(f"These changes make {little} to this plan: fear lasts longer; Shaco is slower.\n", words(what_ifs=rows))

    def test_a_search_that_misses_says_so(self):
        small = findings().small
        text = words(small=small._replace(found=[(small.time, 1), (small.time + 1.5, 7)]))
        self.assertIn("found that clear in 1 of 2 runs. The worst run ended 1.5 s behind.", text)

    def test_it_says_whether_the_search_or_a_check_found_the_answer(self):
        best = findings().best.time
        late = f"The model-guided search ended at {clock(best + 2)}, and a check after it found this one."
        self.assertIn(late, words(alone=best + 2))
        self.assertIn("The model-guided search found this one, and the checks after it found nothing better.", words(alone=best))

    def test_a_worse_rank_is_printed(self):
        self.assertIn("| 4,800 | 85 |", words(ranks=[findings().ranks[0]._replace(size=4800, rank=85)]))

    def test_a_better_plan_for_a_real_player_stands_at_the_top(self):
        """The first report hid that another plan was better for everybody with ordinary hands."""
        best = findings().best.setup
        other = best._replace(smite=("Gromp",))
        self.assertNotEqual(other, best)
        rows = findings().what_ifs
        place = next(place for place, row in enumerate(rows) if row.changes == {"model.reaction": 0.1})
        for gain, sentence in (
            (1.24, "A better plan for that case is 1.2 s faster: Smite at Gromp."),
            (0, "We find no better plan for that case."),
        ):
            rows = rows[:place] + [rows[place]._replace(better=other, gain=gain)] + rows[place + 1 :]
            for text in (words(what_ifs=rows), page(what_ifs=rows)):
                self.assertIn(sentence, text[: text.index("The clear step by step")])

    def test_the_plan_for_the_other_map_side_stands_at_the_top(self):
        """The side is given by the team, so every second player needs it."""
        f = findings()
        plan, other = f.best.setup, "blue" if f.best.setup.side == "red" else "red"
        same = f.best._replace(setup=plan._replace(side=other), time=161.0)
        different = same._replace(setup=same.setup._replace(smite=("Gromp",), skills="WEQ"))
        start = f"This plan is for the {plan.side} side of the map. On the {other} side, "
        for clear, rest in (
            (same, "the same plan takes 2:41.0."),
            (different, "the best plan takes 2:41.0. It differs in this: skills W E Q; Smite at Gromp."),
        ):
            for text in (words(other_side=clear), page(other_side=clear)):
                self.assertIn(start + rest, text[: text.index("The clear step by step")])

    def test_better_plans_are_counted_and_shown(self):
        f = findings()
        route = f.best.setup._replace(order=f.best.setup.order[::-1])
        rows = [row._replace(better=f.best.setup, gain=0.0) for row in f.what_ifs]
        self.assertIn(f"In {len(rows)} of {len(rows)} cases we find no better plan for the {f.best.setup.side} side.", words(what_ifs=rows))
        rows[3] = rows[3]._replace(better=f.best.setup._replace(smite=()), gain=0.4)
        text = words(what_ifs=rows)
        self.assertIn(f"In {len(rows) - 1} of {len(rows)} cases we find no better plan for the {f.best.setup.side} side.", text)
        self.assertIn(f"Another plan gains most, 0.4 s, in this case: {rows[3].what[0].lower()}{rows[3].what[1:]}.", text)
        self.assertIn("The better plan keeps the route.", text)
        self.assertIn("| 0.4 s faster: no Smite |", text)
        for others, sentence in (
            ((rows[3].better,), "All better plans keep the route."),
            ((route,), "1 of the 2 better plans keeps the route."),
            ((route, rows[3].better), "2 of the 3 better plans keep the route."),
        ):
            rows[4 : 4 + len(others)] = [rows[4]._replace(better=other, gain=3.0) for other in others]
            self.assertIn(sentence, words(what_ifs=rows))
        rows[3:6] = [rows[3]._replace(better=route)] * 3
        self.assertIn("None of the 3 better plans keep the route.", words(what_ifs=rows))
        rows[4:6] = [rows[4]._replace(gain=0.0)] * 2
        self.assertIn("The better plan changes the route.", words(what_ifs=rows))

    def test_the_boxes_of_the_guide(self):
        """What the report says if the guide is right, if it fits, and if no raptor walks."""
        f = findings()
        others = [row for row in f.what_ifs if "box.area_damage" not in row.changes]
        guided = f.guide.clear.setup
        ours = guided._replace(order=guided.order[::-1], early=(2, 0))
        best = simulate(ours, RULES, record=True)
        theirs, alike = ". So the opening of the guide would be the fastest.", " and has the same opening"
        for better, time, winner in (
            (guided, 155 - 1e-7, alike + theirs),  # the same clear twice, but only one of the times is rounded
            (guided, 155 + 1e-7, alike + theirs),
            (guided._replace(later=(0,) * 6, smite=()), 170, alike + theirs),
            (ours, 140, theirs),  # their clear is on the other map side
            (ours._replace(later=(0,) * 6), 170, ". So our route would still be the fastest."),
            (ours._replace(order=CAMPS), 170, ". So neither our route nor the opening of the guide would be the fastest."),
        ):
            row = others[0]._replace(changes=study.box_damage(DOC, -8), time=156.0, better=better, gain=1.0)
            text = words(best=best, guide=f.guide._replace(stronger=-8, fitted=time), what_ifs=others + [row])
            self.assertIn("If the guide is right, boxes do 8% less damage than here. ", text)
            self.assertIn(f"Then the clear with its opening takes {clock(time)}, on the {guided.side} side. ", text)
            self.assertIn(f"takes {clock(155)}{winner}", text)
        box, said, health = DOC["groups"]["box"]["items"], DOC["guide_check"], RULES.monsters["Raptors"][0].health
        shots, each = said["opening"]["early"][1] * RULES.shots, box["area_damage"]["value"][0] + box["monster_bonus"]["value"][0]
        ignored = f"Without magic resistance, {shots} shots of {each:g} would leave exactly {said['value']}, so the guide may have ignored it."
        self.assertEqual(ignored in text, health - shots * each == said["value"])
        self.assertIn("are left. That is close enough.", words(guide=f.guide._replace(raptor=601.0, stronger=0), what_ifs=others))
        never = words(guide=f.guide._replace(raptor=1100.0, stronger=None), what_ifs=others)
        self.assertIn(f"Here 1,100 of {health:,g} are left. No box damage from half to double of what we use fits that.", never)
        self.assertNotIn("The guide also says", words(guide=f.guide._replace(raptor=None, stronger=None), what_ifs=others))

    def test_sources_that_agree_are_not_said_to_disagree(self):
        doc = copy.deepcopy(DOC)
        for _, _, item in disagreements(doc):
            del item["disagreement"]
        for some in (DOC, doc):
            text, disputed = words(rules=Rules(some)), bool(disagreements(some))
            self.assertEqual("Here two sources give different numbers." in text, disputed)
            self.assertEqual("They agree on every number that we use." in text, not disputed)

    def test_longer_walks_that_help_are_admitted(self):
        for walks, sentence in (
            ((0.01, 1000, 10, 1.7), "all walks 1% longer in 1,000 random clears. Even so, ten clears ended earlier, by up to 1.7 s."),
            ((0.02, 60, 1, 0.2), "all walks 2% longer in 60 random clears. Even so, one clear ended earlier, by up to 0.2 s."),
            ((0.01, 60, 0, 0.0), "all walks 1% longer in 60 random clears. None of them ended earlier."),
        ):
            self.assertIn(sentence, words(walks=study.Walks(*walks)))

    def test_a_quick_run_says_what_it_skips(self):
        self.assertIn("This is a quick run.", words())
        self.assertIn("This quick run only looks among the good clears that it knows.", words())
        self.assertNotIn("quick run", words(plan=findings().plan._replace(quick=False)))


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            report.write(findings(), Path(folder, "new", "folder"))
            cls.files = {path.name: path.read_bytes() for path in Path(folder, "new", "folder").iterdir()}

    def test_all_files_are_written(self):
        self.assertEqual(set(self.files), {f"{name}.svg" for name in CHARTS} | {"report.html", "report.md"})
        self.assertEqual(sorted(report.FILES), sorted(self.files))
        for name, content in self.files.items():
            self.assertNotIn(b"\r", content, name)
        self.assertEqual(self.files["report.md"].decode(), words())
        self.assertEqual(self.files["report.html"].decode(), report.page(findings()))
        pictures = re.findall(r"!\[([^\]]+)\]\(([^)]+)\)", words())
        self.assertEqual(sorted(name for _, name in pictures), sorted(f"{name}.svg" for name in CHARTS))
        for title, name in pictures:
            self.assertIn(f'aria-label="{title}. ', self.files[name].decode())

    def test_the_page_and_the_markdown_say_the_same(self):
        """Every sentence, table and link stands in both, in the same order."""
        text, shown, raw = words(), page(), report.page(findings())

        def texts(part) -> list:
            if isinstance(part, (list, tuple)):
                return sum(map(texts, part), [])
            return [] if isinstance(part, dict) else [str(part)]

        at_text = at_shown = 0
        for heading, blocks in report.sections(findings()):
            for kind, *content in blocks:
                for said in texts(content[1:] if kind == "chart" else content):
                    if said.startswith("https://"):
                        self.assertIn(f'href="{escape(said)}"', raw)
                        self.assertIn(f"]({said})", text)
                        continue
                    at_text, at_shown = text.find(said, at_text), shown.find(said, at_shown)
                    self.assertGreaterEqual(min(at_text, at_shown), 0, (heading, said))
            for version in (text, shown):
                self.assertIn(heading, version)

    def test_the_parts_of_the_markdown_are_kept_apart(self):
        """Without an empty line between them, GitHub joins a table with the sentence after it."""

        def kind(line: str) -> str:
            return "list" if re.match(r" *(-|\d\.) ", line) else "table" if line.startswith("|") else "text"

        lines = words().splitlines()
        for line, after in zip(lines, lines[1:]):
            if line and after:
                self.assertEqual(kind(line), kind(after), (line, after))
                self.assertNotEqual(kind(line), "text", (line, after))

    def test_the_same_seed_gives_the_same_bytes(self):
        """In a fresh process, where Python sorts its sets in another way."""
        script = (
            "import sys; from pathlib import Path; from shaco_clear import report; from tests.support import findings;"
            "report.write(findings(), Path(sys.argv[1]))"
        )
        with tempfile.TemporaryDirectory() as folder:
            environment = {**os.environ, "PYTHONHASHSEED": "7"}
            subprocess.run([sys.executable, "-B", "-c", script, folder], cwd=ROOT, env=environment, check=True, timeout=300)
            again = {path.name: path.read_bytes() for path in Path(folder).iterdir()}
        self.assertEqual(again, self.files)


if __name__ == "__main__":
    unittest.main()
