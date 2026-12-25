"""The drawings. Every label has its place, and every mark stands at the value that the study found."""
import re
import unittest
from collections import Counter
from math import ceil, hypot, inf
from xml.etree import ElementTree

from shaco_clear.charts import CHARTS, METHOD_NAMES, moments, style, text_width
from shaco_clear.data import SIDES
from shaco_clear.simulator import Setup, simulate
from shaco_clear.study import box_damage
from shaco_clear.wording import apart, box_plan, clock

from .support import DOC, RULES, findings, random_setups, rules, times

SIZE = 13  # of every text, in pixels
BARS = {"second", "third"}
HALO = {"value", "place"}  # labels that may stand on lines
TICK = re.compile(r"[+−]?[\d,]+(:\d\d)?")  # the label of a tick: 5, +2, −1, 1,000 or 2:30


def number(words: str) -> float:
    """The value of a tick label."""
    minutes, _, rest = words.replace("−", "-").replace(",", "").rpartition(":")
    return 60 * int(minutes or 0) + float(rest)


class Scale:
    """Turns places in a drawing back into values. The labels of the ticks are the only clue, as for a reader."""

    def __init__(self, ticks: list):
        ticks = sorted((place, number(words)) for place, words in ticks)
        (self.start, self.low), (end, high) = ticks[0], ticks[-1]
        self.per_unit = (high - self.low) / (end - self.start)
        self.step = 0.2 * abs(self.per_unit)  # coordinates have one decimal, so a value can be off by this much
        assert len(ticks) > 2 and all(abs(self(place) - value) < self.step for place, value in ticks), ticks

    def __call__(self, place: float) -> float:
        return self.low + (place - self.start) * self.per_unit


class Picture:
    """An SVG drawing, taken apart."""

    def __init__(self, svg: str):
        root = ElementTree.fromstring(svg)
        self.width, self.height = map(float, root.get("viewBox").split()[2:])
        self.track = tuple(map(float, root.get("data-track", "").split()))
        self.parts = [(part.tag.rpartition("}")[2], set(part.get("class", "").split()), part) for part in root.iter()]

    def of(self, tag: str, *kinds) -> list:
        return [part for name, kind, part in self.parts if name == tag and (not kinds or kind & set(kinds))]

    def dots(self, *kinds) -> list:
        return [(float(part.get("cx")), float(part.get("cy"))) for part in self.of("circle", *kinds)]

    def paths(self, *kinds) -> list:
        """The corners of each path."""
        shapes = [part.get("d") for part in self.of("path", *kinds)]
        return [[tuple(map(float, corner.split())) for corner in re.findall(r"[-\d.]+ [-\d.]+", shape)] for shape in shapes]

    def bars(self, *kinds) -> list:
        """(left, top, right, bottom) of each bar."""
        found = [[float(part.get(name)) for name in ("x", "y", "width", "height")] for part in self.of("rect", *kinds)]
        return [(x, y, x + width, y + height) for x, y, width, height in found]

    def texts(self, *kinds) -> list:
        """(x, y, words) of each text, from top to bottom."""
        parts = self.of("text", *kinds)
        found = [(float(part.get("x")), float(part.get("y")), part.text.replace("\u00a0", " ")) for part in parts]
        return sorted(found, key=lambda text: (text[1], text[0]))

    def labels(self) -> list:
        """(words, kinds, box) of each text. A box is left, top, right, bottom."""
        found = []
        for _, kinds, part in (entry for entry in self.parts if entry[0] == "text"):
            width = text_width(part.text, SIZE, bool(kinds & {"strong", "on", "on-camp"}))
            x, y = float(part.get("x")), float(part.get("y"))
            left = x - {"start": 0, "middle": width / 2, "end": width}[part.get("text-anchor", "start")]
            found.append((part.text, kinds, (left, y - 0.8 * SIZE, left + width, y + 0.22 * SIZE)))
        return found

    def across(self) -> Scale:
        """The scale from left to right. Its ticks are the numbers that stand in one line, and each has its own mark."""
        ticks = [(x, y, words) for x, y, words in self.texts("soft") if TICK.fullmatch(words)]
        line = Counter(y for _, y, _ in ticks).most_common(1)[0][0]
        marks = [float(mark.get("x1")) for mark in self.of("line", "grid", "axis") if mark.get("x1") == mark.get("x2")]
        ticks = [(x, words) for x, y, words in ticks if y == line]
        assert {x for x, _ in ticks} <= set(marks), (ticks, marks)
        return Scale(ticks)

    def up(self, top: float = -inf, bottom: float = inf) -> Scale:
        """The scale from bottom to top, of the panel between two heights. Each number has its own line."""
        ends = [part for part in self.of("text", "soft") if part.get("text-anchor") == "end" and TICK.fullmatch(part.text)]
        ticks = [(float(part.get("y")) - 4.5, part.text) for part in ends if top < float(part.get("y")) < bottom]
        marks = [float(mark.get("y1")) for mark in self.of("line", "grid", "axis") if mark.get("y1") == mark.get("y2")]
        assert all(min(abs(y - mark) for mark in marks) < 0.11 for y, _ in ticks), (ticks, marks)
        return Scale(ticks)


def meet(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def pictures():
    for name, draw in CHARTS.items():
        for wide in (True, False):
            yield name, wide, Picture(draw(findings(), wide).svg(alone=wide))


class Labels(unittest.TestCase):
    def test_every_label_is_inside_the_drawing(self):
        for name, wide, picture in pictures():
            self.assertLessEqual(picture.width, 700 if wide else 320)  # or else the words would shrink on the page
            self.assertTrue(picture.labels())
            for words, _, (left, top, right, bottom) in picture.labels():
                with self.subTest(chart=name, wide=wide, words=words):
                    self.assertGreaterEqual(min(left, top), 0)
                    self.assertLessEqual(right, picture.width)
                    self.assertLessEqual(bottom, picture.height)

    def test_no_label_overlaps_another(self):
        for name, wide, picture in pictures():
            labels = picture.labels()
            for number, (words, _, box) in enumerate(labels):
                for other, _, second in labels[number + 1 :]:
                    self.assertFalse(meet(box, second), f"{name}, wide {wide}: {words} and {other}")

    def test_no_line_of_the_grid_runs_through_a_label(self):
        for kind in HALO:  # these labels hide what is right behind them
            self.assertEqual(len(re.findall(rf"\.{kind}\{{paint-order:stroke;stroke:#\w+;stroke-width:[34]px", style())), 2)
        for name, wide, picture in pictures():
            labels, lines = iter(picture.labels()), []
            for tag, kinds, part in picture.parts:
                if tag == "line" and kinds & {"grid", "axis"}:
                    lines.append([float(part.get(key)) for key in ("x1", "y1", "x2", "y2")])
                elif "back" in kinds:  # it hides what is behind it
                    left, top = float(part.get("x", 0)), float(part.get("y", 0))
                    right, bottom = left + float(part.get("width")), top + float(part.get("height"))
                    hidden = [line for line in lines if left <= line[0] <= right and line[1] < bottom and top < line[3]]
                    for x, above, _, below in hidden:
                        lines.remove([x, above, x, below])
                        lines += [[x, above, x, top], [x, bottom, x, below]]
                elif tag == "text":
                    words, _, box = next(labels)
                    if not kinds & HALO:
                        self.assertFalse([line for line in lines if meet(box, tuple(line))], f"{name}, wide {wide}: {words}")

    def test_the_timeline_has_room_for_every_clear(self):
        """With little mana left, the label of the lowest value stood on the numbers of the axis below."""
        for setup in random_setups(30, seed=26):
            clear = findings()._replace(best=simulate(setup, RULES, record=True))
            for picture in (Picture(CHARTS["clear_timeline"](clear, wide).svg()) for wide in (True, False)):
                labels, curves = picture.labels(), sum(picture.paths("curve"), [])
                for number, (words, _, box) in enumerate(labels):
                    self.assertTrue(0 <= min(box) and box[2] <= picture.width, (setup, words))
                    self.assertFalse([other for other, _, place in labels[number + 1 :] if meet(box, place)], (setup, words))
                    self.assertFalse([point for point in curves if meet(box, point * 2)], (setup, words))

    def test_no_label_covers_a_bar_or_a_camp(self):
        for name, wide, picture in pictures():
            marks = picture.bars(*BARS, "camp")
            if name == "route_map":
                size = float(picture.of("circle", "ours")[0].get("r"))
                marks += [(x - size, y - size, x + size, y + size) for x, y in picture.dots("ours")]
            for words, kinds, box in picture.labels():
                if not kinds & {"on", "on-camp"}:
                    self.assertFalse(any(meet(box, mark) for mark in marks), f"{name}, wide {wide}: {words}")

    def test_the_map_has_room_for_every_route(self):
        """On a phone Red Buff and Krugs are so close together that a label could seem to belong to the other camp."""
        some = findings().best.setup
        crowded = [some._replace(side=side, order=("Blue Buff", "Gromp", "Krugs", "Wolves", "Raptors", "Red Buff")) for side in SIDES]
        for setup in crowded + random_setups(40, seed=24):
            clear = findings()._replace(best=simulate(setup, RULES, record=True))
            for picture in (Picture(CHARTS["route_map"](clear, wide).svg()) for wide in (True, False)):
                dots = {"Base": picture.dots("neutral")[0]} | dict(zip(setup.order, picture.dots("ours")))
                labels = [(words, box) for words, kinds, box in picture.labels() if "on" not in kinds]
                for number, (words, box) in enumerate(labels):
                    self.assertTrue(0 <= min(box) and max(box) <= picture.width, (setup, words))
                    self.assertFalse(any(meet(box, other) for _, other in labels[number + 1 :]), (setup, words))
                    if words in dots:
                        left, top, right, bottom = box[:3] + (box[3] + 15 * (words != "Base"),)  # with the time below
                        away = {}
                        for camp, (x, y) in dots.items():
                            away[camp] = hypot(max(left - x, 0, x - right), max(top - y, 0, y - bottom))
                        nearest, second = sorted(away, key=away.get)[:2]
                        self.assertEqual(nearest, words, setup)
                        self.assertGreater(away[second], 1.3 * away[nearest], (setup, words, second))

    def test_axes_have_ticks_and_units(self):
        units = {
            "clear_timeline": ("Game clock (minutes:seconds)", "Health points", "Mana points"),
            "top_setups": ("Seconds behind the best clear",),
            "what_if": ("Change of the clear time in seconds",),
            "search_comparison": ("Best time so far, mean of 2 runs", "Simulated clears"),
            "predicted_vs_actual": ("Guess of the model (minutes:seconds)", "Simulated time (minutes:seconds)"),
        }
        self.assertEqual(set(units), set(CHARTS) - {"route_map"})
        for name, wide, picture in pictures():
            if name in units:
                words = [label[0] for label in picture.labels()]
                for unit in units[name]:
                    self.assertIn(unit, words)
                self.assertGreaterEqual(sum(bool(TICK.fullmatch(word)) for word in words), 3, name)

    def test_equal_times_still_make_a_chart(self):
        """If hardly any clear gets done, nearly all of them count as 5:00."""
        f = findings()
        curves = {name: [300.0] * f.race.budget for name in f.race.curves}
        failed = f._replace(race=f.race._replace(curves=curves), learner=f.learner._replace(points=[(300.0, 300.0)] * 9))
        for name in ("search_comparison", "predicted_vs_actual"):
            for wide in (True, False):
                picture = Picture(CHARTS[name](failed, wide).svg())
                self.assertIn("5:00", [words for _, _, words in picture.texts("soft")], name)

    def test_the_line_at_zero_or_at_the_lowest_value_is_stronger_than_the_grid(self):
        checked = 0
        for name, wide, picture in pictures():
            for along, ends in (("x", ("y1", "y2")), ("y", ("x1", "x2"))):
                lines = {"axis": [], "grid": []}
                for kind, found in lines.items():
                    for line in picture.of("line", kind):
                        if abs(float(line.get(ends[0])) - float(line.get(ends[1]))) > 100:  # not the small mark of a tick
                            found.append(float(line.get(f"{along}1")))
                if not lines["grid"]:
                    continue
                checked += 1
                everywhere = sorted(lines["axis"] + lines["grid"], reverse=along == "y")
                zero = [x for x, _, words in picture.texts("soft") if words == "0"] if along == "x" else []
                if name == "clear_timeline":  # two panels, and each one starts at zero
                    zero = [y - 4.5 for _, y, words in picture.texts("soft") if words == "0"]
                self.assertEqual(sorted(lines["axis"]), sorted(zero or everywhere[:1]), (name, wide, along))
        self.assertEqual(checked, 12)

    def test_the_text_width_is_a_careful_guess(self):
        """The other tests rely on the guessed width of a text. It must not be smaller than in a wide font."""
        self.assertEqual(re.findall(r"font-size:([^;}]+)", style()), [f"{SIZE}px"] * 2)  # in light and dark
        measured = {  # in pixels at a size of 100, by Chromium with DejaVu Sans, regular and bold
            "Seconds behind the best clear": (1517, 1709),
            "Start on Red Buff, blue side: 2:34.0": (1757, 1990),
            "Model-guided search: 2:35.3": (1429, 1612),
            "2+1, 1, 1, 1, 1, 1": (847, 935),
            "Game clock (minutes:seconds)": (1543, 1724),
            "lowest 549": (546, 614),
            "Smite: Red Buff and Gromp.": (1400, 1574),
        }
        for words, (regular, bold) in measured.items():
            self.assertGreaterEqual(text_width(words, 100), regular, words)
            self.assertGreaterEqual(text_width(words, 100, strong=True), bold, words)


class Marks(unittest.TestCase):
    """Reads the numbers back from the drawings and compares them with the findings."""

    def both(self, name: str) -> list:
        return [Picture(CHARTS[name](findings(), wide).svg()) for wide in (True, False)]

    def clears(self) -> list:
        """The good clears, the one of the guide, whose raptors walk to Shaco, two with very short fights, and some others."""
        setups = [clear.setup for clear in findings().good_clears] + [findings().guide.clear.setup]
        short = setups[0]._replace(order=("Raptors", "Blue Buff", "Gromp", "Krugs", "Wolves", "Red Buff"), early=(2, 0))
        short = short._replace(smite=("Gromp", "Raptors"))
        clears = [simulate(setup, RULES, record=True) for setup in setups + [short] + random_setups(8, seed=25)]
        at_once = simulate(short, rules(box_damage(DOC, 900)), record=True)  # with such boxes he can leave as the camp appears
        self.assertEqual(times(at_once, "appear", "Raptors"), times(at_once, "leave", "Raptors"))
        return clears + [at_once]

    def near(self, given, wanted, delta: float) -> None:
        given, wanted = list(given), list(wanted)
        self.assertTrue(
            len(given) == len(wanted) and all(abs(a - b) <= delta for a, b in zip(given, wanted)), f"{given} are not {wanted}"
        )

    def test_all_data_lie_inside_the_axes(self):
        checked = 0
        for name, wide, picture in pictures():
            grid = picture.of("line", "grid", "axis")
            if not grid:
                continue
            xs = [float(line.get(key)) for line in grid for key in ("x1", "x2")]
            ys = [float(line.get(key)) for line in grid for key in ("y1", "y2")]
            places = picture.dots("dot") + sum(picture.paths("curve"), [])
            places += [corner for bar in picture.bars(*BARS) for corner in (bar[:2], bar[2:])]
            self.assertTrue(places)
            for x, y in places:
                checked += 1
                self.assertTrue(min(xs) - 0.1 <= x <= max(xs) + 0.1 and min(ys) - 0.1 <= y <= max(ys) + 0.1, f"{name} {x} {y}")
        self.assertGreater(checked, 300)

    def test_the_map_has_the_real_places_and_the_times(self):
        best = findings().best
        order, side = best.setup.order, DOC["map"]["sides"][best.setup.side]
        for picture in self.both("route_map"):
            unit = picture.width / 9700  # the map shows this many game units
            (base,), dots = picture.dots("neutral"), picture.dots("ours")
            self.assertEqual(len(dots), 6)
            for number, (camp, (x, y)) in enumerate(zip(order, dots), 1):
                real = [(a - b) * unit for a, b in zip(side["camps"][camp]["at"], side["spawn"]["at"])]
                self.near((x - base[0], base[1] - y), real, 0.11)
                self.assertIn((x, round(y + 4.5, 1), str(number)), picture.texts("on"))
                left, name, _ = next(text for text in picture.texts("strong") if text[2] == camp)
                self.assertIn((left, name + 15, clock(times(best, "cleared", camp)[0])), picture.texts("soft"))

    def test_the_map_has_its_ground_the_river_and_the_base(self):
        for picture in self.both("route_map"):
            self.assertEqual(picture.bars("ground"), [(0, 0, picture.width, picture.height)])
            (base,), dots = picture.dots("neutral"), picture.dots("ours")
            self.assertEqual(picture.dots("base"), [base])
            (river,) = picture.paths("water")  # it runs past the camps of his side, and all of them lie before it
            (x1, y1), (x2, y2) = river[0], river[-1]
            sides = {(x2 - x1) * (y - y1) > (y2 - y1) * (x - x1) for x, y in [base, *dots]}
            self.assertEqual(len(sides), 1)
            self.assertTrue(any(0 < min(place) and max(place) < picture.width for place in river))
            self.assertEqual(picture.paths("halo"), picture.paths("way"))  # so the way stands out from what it crosses
            kinds = [kind for _, kind, _ in picture.parts]
            self.assertLess(max(n for n, kind in enumerate(kinds) if "halo" in kind), kinds.index({"way"}))

    def test_the_route_goes_from_camp_to_camp(self):
        for early in ((2, 0), (1, 1)):  # the second plan has a detour
            clear = simulate(findings().best.setup._replace(early=early), RULES, record=True)
            order, detour = list(clear.setup.order), [clear.setup.order[1]] * early[1]
            for wide in (True, False):
                picture = Picture(CHARTS["route_map"](findings()._replace(best=clear), wide).svg())
                pixel = DOC["map"]["pixel"] * picture.width / 9700
                (base,), dots = picture.dots("neutral"), picture.dots("ours")
                ways, jumps = picture.paths("way"), picture.paths("blink")
                place, stops = base, []
                for way in ways:
                    for jump in jumps:
                        if hypot(jump[0][0] - place[0], jump[0][1] - place[1]) < 0.2:
                            place = jump[-1]
                    self.near(way[0], place, 2 * pixel)
                    place = way[-1]
                    stops += [camp for camp, dot in zip(order, dots) if hypot(dot[0] - place[0], dot[1] - place[1]) < 2 * pixel]
                self.assertEqual(stops, detour + order)
                self.assertEqual(len(jumps), len(times(clear, "hop")))

    def test_each_arrow_points_ahead_and_can_be_seen(self):
        """Two arrows lay on top of each other where a path is walked in both directions, and camps hid some of them."""
        there_and_back = Setup("blue", ("Red Buff", "Raptors", "Krugs", "Wolves", "Blue Buff", "Gromp"), (1, 2), (1,) * 6, "WQW", ())
        drawn = shorter = 0
        for clear in self.clears() + [simulate(there_and_back, RULES, record=True)]:
            for wide in (True, False):
                picture = Picture(CHARTS["route_map"](findings()._replace(best=clear), wide).svg())
                arrows, camps, middles = iter(picture.paths("ours")), picture.dots("ours"), []
                size = float(picture.of("circle", "ours")[0].get("r"))
                names = [box for _, kinds, box in picture.labels() if "on" not in kinds]
                arrow = next(arrows, None)
                for way in picture.paths("way"):  # the arrows come in the same order as their ways
                    pieces = sorted(((hypot(c - a, d - b), (a, b), (c, d)) for (a, b), (c, d) in zip(way, way[1:])), reverse=True)
                    below = [piece[0] for piece in pieces if arrow and self.lies_on(arrow, *piece[1:])]
                    if not below:
                        self.assertLess(pieces[0][0], 50, (clear.setup, wide))  # only a short way has no arrow
                        continue
                    drawn += 1
                    shorter += below[0] < pieces[0][0]
                    tip, back = self.ends(arrow)
                    x, y, long = (tip[0] + back[0]) / 2, (tip[1] + back[1]) / 2, hypot(tip[0] - back[0], tip[1] - back[1])
                    self.assertTrue(6.5 < long < 9.5, long)
                    for left, top in camps:
                        self.assertGreater(hypot(x - left, y - top), size + long / 2, (clear.setup, wide))
                    for left, top, right, bottom in names:
                        self.assertGreater(hypot(max(left - x, 0, x - right), max(top - y, 0, y - bottom)), long / 3, (clear.setup, wide))
                    for other in middles:
                        self.assertGreater(hypot(x - other[0], y - other[1]), long + 1, (clear.setup, wide))
                    middles.append((x, y))
                    arrow = next(arrows, None)
                self.assertIsNone(arrow, (clear.setup, wide))
                self.assertGreater(len(middles), 4)
        self.assertLess(shorter, drawn / 8)  # nearly all stand on the longest piece of their way

    def ends(self, arrow: list) -> tuple:
        """The tip of an arrow and the middle of its back."""
        tip, *corners = arrow
        return tip, tuple(sum(places) / 2 for places in zip(*corners))

    def lies_on(self, arrow: list, start: tuple, end: tuple) -> bool:
        """Whether the whole arrow lies on this piece of a way and points to its end."""
        long, passed = hypot(end[0] - start[0], end[1] - start[1]), []
        for x, y in reversed(self.ends(arrow)):  # first its back, then its tip
            along = ((x - start[0]) * (end[0] - start[0]) + (y - start[1]) * (end[1] - start[1])) / long
            aside = ((x - start[0]) * (end[1] - start[1]) - (y - start[1]) * (end[0] - start[0])) / long
            passed.append(along if abs(aside) < 0.3 else inf)
        return -0.3 < passed[0] < passed[1] < long + 0.3

    def test_the_names_of_the_lanes_stand_on_their_side(self):
        """Seen from the corner of the blue base, the top lane is above the diagonal and the bottom lane below it."""
        for side in ("blue", "red"):
            other = findings()._replace(best=findings().best._replace(setup=findings().best.setup._replace(side=side)))
            picture = Picture(CHARTS["route_map"](other, True).svg())
            height = {words: (picture.height - y) - x for x, y, words in picture.texts("soft") if words.endswith("lane")}
            self.assertEqual(len(height), 3)
            self.assertTrue(height["Bottom lane"] < -100 < abs(height["Mid lane"]) < 100 < height["Top lane"], height)
            for x, y, words in picture.texts("soft"):
                if words in height or words == "River":  # each name stands on what it names
                    lines = picture.paths("water" if words == "River" else "road")
                    self.assertLess(min(hypot(x - a, y - 4.5 - b) for line in lines for a, b in line), 12, words)

    def test_fights_boxes_and_smites_stand_at_their_times(self):
        clears, narrow = self.clears(), 0
        for kind in ("leave", "smite", "pulled"):
            self.assertTrue(any(times(clear, kind) for clear in clears), kind)
        for clear in clears:
            order = clear.setup.order
            fought = [camp for camp in order if times(clear, "arrive", camp)]  # nobody fights where nobody goes
            starts = [max(times(clear, "arrive", camp) + times(clear, "appear", camp)) for camp in fought]
            ends = [min(times(clear, "leave", camp) + times(clear, "cleared", camp)) for camp in fought]
            for wide in (True, False):
                picture = Picture(CHARTS["clear_timeline"](findings()._replace(best=clear), wide).svg())
                time = picture.across()
                self.near((time(corners[0][0]) for corners in picture.paths("ours")), times(clear, "box"), time.step)
                self.near((time(x) for x, _ in picture.dots("neutral")), times(clear, "smite"), time.step)
                rows = {"Camp": [(top + bottom) / 2 for _, top, _, bottom in picture.bars("camp")]}
                rows |= {"Boxes": [(corners[0][1] + corners[2][1]) / 2 for corners in picture.paths("ours")]}
                rows |= {"Smite": [y for _, y in picture.dots("neutral")]}
                for name, heights in rows.items():
                    ((_, height, _),) = [text for text in picture.texts("soft") if text[2] == name]
                    self.near(heights, [height - 4.5] * len(heights), 1)
                bands, badges, numbers = picture.bars("band"), picture.bars("camp"), sorted(picture.texts("on-camp"))
                self.near((time(band[0]) for band in bands), starts, time.step)
                self.near((time(band[2]) for band in bands), ends, time.step)
                ground = max(float(axis.get("y1")) for axis in picture.of("line", "axis"))
                self.near((band[3] for band in bands), [ground] * len(bands), 0.11)
                self.assertEqual([words for _, _, words in numbers], [str(order.index(camp) + 1) for camp in fought])
                for (left, _, right, _), badge, (middle, _, number) in zip(bands, badges, numbers):
                    self.near((middle, (badge[0] + badge[2]) / 2), [(left + right) / 2] * 2, 0.11)
                    self.assertAlmostEqual(badge[2] - badge[0], max(12, right - left - 2), delta=0.21)
                    narrow += right - left < 14
                if clear.time <= findings().good_clears[-1].time:  # only good clears are drawn
                    self.assertFalse(any(before[2] >= after[0] for before, after in zip(badges, badges[1:])), clear.setup)
                legend = " ".join(words for _, y, words in picture.texts() if y < badges[0][1])
                self.assertEqual(legend.split(), " ".join(f"{n} {camp}" for n, camp in enumerate(order, 1)).split())
                self.near(map(time, picture.track[:2]), (0, int(clear.time)), time.step)
        self.assertGreater(narrow, 1)

    def test_the_readout_says_where_he_is(self):
        for clear in self.clears():
            (left,) = times(clear, "leave base")
            spans = [(0, left, "in the base")]
            for camp in clear.setup.order:
                if times(clear, "arrive", camp):
                    (arrive,), (appear,) = times(clear, "arrive", camp), times(clear, "appear", camp)
                    end = min(times(clear, "leave", camp) + times(clear, "cleared", camp))
                    spans += [(left, arrive, f"on the way to {camp}"), (arrive, appear, f"waiting at {camp}")]
                    spans.append((max(arrive, appear), end, camp))
                    left = end
            for time, where, _, _ in moments(clear, 1):
                here = [words for start, end, words in spans if start <= time < end or time == end == clear.time]
                self.assertEqual(here, [where], (clear.setup, time))

    def test_a_clear_that_ends_on_a_full_second(self):
        clear = findings().best
        end = ceil(clear.time)

        def later(time: float) -> float:
            """Everything after the start comes a little later."""
            return end if time == clear.time else time and time + end - clear.time

        events = [event._replace(time=later(event.time)) for event in clear.events]
        samples = [(later(sample[0]), *sample[1:]) for sample in clear.samples]
        rows = moments(clear._replace(time=end, events=events, samples=samples), 1)
        self.assertEqual([row[:2] for row in rows[-2:]], [(end - 1, clear.setup.order[-1]), (end, clear.setup.order[-1])])
        self.assertAlmostEqual(rows[-1][2], clear.health)

    def test_health_and_mana_have_their_own_panel(self):
        best = findings().best
        for picture in self.both("clear_timeline"):
            time = picture.across()
            title = {words: y for _, y, words in picture.texts("strong")}
            panels = (("health", 1, title["Health points"], title["Mana points"]), ("mana", 3, title["Mana points"], inf))
            for kind, column, top, bottom in panels:
                value, samples = picture.up(top, bottom), [(sample[0], sample[column]) for sample in best.samples]
                (curve,) = picture.paths(f"l-{kind}")
                drawn = [(time(x), value(y)) for x, y in curve]
                steps = [after for before, after in zip(samples, samples[1:]) if abs(after[1] - before[1]) > value.step]
                for some, all_ in ((drawn, samples), (steps, drawn)):  # nothing is made up, and no step is missing
                    for when, amount in some:
                        here = [abs(amount - other) for moment, other in all_ if abs(moment - when) <= time.step]
                        self.assertLessEqual(min(here, default=inf), value.step, f"{kind} {amount:.0f} at {when:.1f}")
                self.near((drawn[0][0], drawn[-1][0]), (0, best.time), time.step)
                lowest, highest = (pick(points for _, points in samples) for pick in (min, max))
                self.near((pick(points for _, points in drawn) for pick in (min, max)), (lowest, highest), value.step)
                self.assertFalse(any(before == after for before, after in zip(curve, curve[1:])))
                (wash,) = picture.paths(kind)  # the area below the curve, down to zero
                self.assertEqual(wash[1:-1], curve)
                self.near([wash[0][0], wash[-1][0]], [curve[0][0], curve[-1][0]], 0)
                self.near([value(wash[0][1]), value(wash[-1][1])], [0, 0], value.step)
                (x, y), key = picture.dots(kind)
                when = next(moment for moment, points in samples if points == lowest)
                self.near((time(x), value(y)), (when, lowest), max(time.step, value.step))
                begin = next(x for x, y, words in picture.texts() if (y, words) == (top, f"lowest {lowest:.0f} at {clock(when)}"))
                self.near(key, (begin - 9, top - 4.5), 0.11)  # right before these words, so that the dot is explained

    def test_the_other_clears_have_the_right_bars_and_words(self):
        clears = findings().good_clears
        for picture in self.both("top_setups"):
            late, bars = picture.across(), picture.bars(*BARS)
            behind = [clear.time - clears[0].time for clear in clears]
            self.near((late(bar[0]) for bar in bars), [0] * len(clears), late.step)
            self.near((late(bar[2]) for bar in bars), behind, late.step)
            self.assertEqual([words for _, _, words in picture.texts("value")], ["fastest"] + list(map(apart, behind[1:])))
            heads = [text for text in picture.texts("strong") if text[2].startswith("Start on")]
            names = [f"Start on {clear.setup.order[0]}, {clear.setup.side} side: {clock(clear.time)}" for clear in clears]
            self.assertEqual([words for _, _, words in heads], names)
            self.assertEqual(len(set(names)), len(names))
            for clear, bar, (_, top, _), (_, below, _) in zip(clears, bars, heads, heads[1:] + [(0, inf, "")]):
                self.assertTrue(top - 13 < bar[1] < below - 13)
                words = " ".join(words for x, y, words in picture.texts() if x == 12 and top < y < below)
                setup = clear.setup
                smite = " and ".join(camp for camp in setup.order if camp in setup.smite) or "none"
                skills = " ".join(setup.skills)
                self.assertEqual(words, f"{', '.join(setup.order)} Smite: {smite}. Boxes: {box_plan(setup)}. Skills: {skills}.")

    def test_the_bars_of_the_assumptions_point_the_right_way(self):
        rows = sorted((row for row in findings().what_ifs if abs(row.change) >= 0.05), key=lambda row: row.change)
        self.assertTrue(rows[0].change < 0 < rows[-1].change)
        for wide, picture in zip((True, False), self.both("what_if")):
            change, bars = picture.across(), picture.bars(*BARS)
            self.near((change(bar[0]) for bar in bars), (min(0, row.change) for row in rows), change.step)
            self.near((change(bar[2]) for bar in bars), (max(0, row.change) for row in rows), change.step)
            kinds = [bar.get("class") for bar in picture.of("rect", *BARS)]
            self.assertEqual(kinds, ["third" if row.change > 0 else "second" for row in rows])
            self.assertEqual([words for _, _, words in picture.texts("value")], [apart(row.change) for row in rows])
            tops, lines = [bar[1] for bar in bars], [text for text in picture.texts() if text[0] == 12 and text[1] > 40]
            for number, row in enumerate(rows):  # the words stand beside the bar, or above it on a narrow screen
                low, high = (tops + [inf])[number : number + 2] if wide else ([0] + tops)[number : number + 2]
                self.assertEqual(" ".join(words for _, y, words in lines if low < y <= high), row.what)

    def test_each_curve_shows_its_own_method(self):
        race = findings().race
        for wide, picture in zip((True, False), self.both("search_comparison")):
            clears, time = picture.across(), picture.up()
            colours = {float(line.get("y1")): line.get("class").split()[1] for line in picture.of("line", "curve")}
            legend = {words: colours[y - 4.5] for _, y, words in picture.texts() if re.fullmatch(r".+: \d:\d\d\.\d", words)}
            self.assertEqual(len(set(legend.values())), 3)
            for name, curve in race.curves.items():
                (line,) = picture.paths(legend[f"{METHOD_NAMES[name]}: {clock(curve[-1])}"])
                self.assertEqual(picture.dots(legend[f"{METHOD_NAMES[name]}: {clock(curve[-1])}"].removeprefix("l-")), [line[-1]])
                drawn = [(clears(x), time(y)) for x, y in line]
                self.near((drawn[0][0], drawn[-1][0]), (20, race.budget), clears.step)
                self.near((best for _, best in drawn), (curve[round(number) - 1] for number, _ in drawn), time.step)
                steps = {number for number in range(21, race.budget + 1) if curve[number - 1] < curve[number - 2]}
                self.assertLessEqual(steps, {round(number) for number, _ in drawn})
            self.near(map(clears, picture.track[:2]), (20, race.budget), clears.step)
            if wide:  # the slowest is on top
                ends = sorted((curve[-1] for curve in race.curves.values()), reverse=True)
                self.assertEqual([words for x, _, words in picture.texts() if x > line[-1][0] + 5], list(map(clock, ends)))

    def test_times_that_end_close_together_have_a_line_to_their_curve(self):
        race = findings().race
        ends = {name: [160.0] * race.budget for name in race.curves}
        ends["random"][:-1] = [170.0] * (race.budget - 1)
        ends |= {"local": [160.5] * race.budget, "model": [168.0] * race.budget}
        picture = Picture(CHARTS["search_comparison"](findings()._replace(race=race._replace(curves=ends)), True).svg())
        right = max(x for x, _ in picture.dots("ring"))
        labels = [(y - 4.5, words) for x, y, words in picture.texts() if x > right + 5]
        self.assertEqual([words for _, words in labels], ["2:48.0", "2:40.5", "2:40.0"])
        heights = [y for _, y in sorted(picture.dots("ring"), key=lambda dot: dot[1])]
        self.assertTrue(all(below - above >= 16.9 for (above, _), (below, _) in zip(labels, labels[1:])))
        self.assertAlmostEqual(labels[1][0], heights[1])
        ((start, end),) = picture.paths("lead")  # only the last label had to move
        self.near((start[1], end[1]), (heights[2], labels[2][0]), 0.11)

    def test_each_dot_has_the_simulation_across_and_the_guess_up(self):
        points = findings().learner.points
        for picture in self.both("predicted_vs_actual"):
            across, up = picture.across(), picture.up()
            self.near((across(x) for x, _ in picture.dots("dot")), (truth for truth, _ in points), across.step)
            self.near((up(y) for _, y in picture.dots("dot")), (guess for _, guess in points), up.step)
            (same,) = picture.paths("guide")
            self.near((across(x) for x, _ in same), (up(y) for _, y in same), 2 * up.step)
            title = {words.split(" ")[0]: y for _, y, words in picture.texts("soft") if "(minutes:seconds)" in words}
            self.assertTrue(title["Guess"] < same[1][1] < same[0][1] < title["Simulated"])
            (sample,) = picture.of("line", "guide")
            legend = [(words, y - 4.5) for _, y, words in picture.texts() if "=" in words]
            self.assertEqual(legend, [("guess = simulation", float(sample.get("y1")))])


if __name__ == "__main__":
    unittest.main()
