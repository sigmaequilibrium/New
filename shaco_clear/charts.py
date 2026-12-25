"""Draws the charts as SVG text. Each has a wide form for files and large screens, and a narrow one for phones."""
from __future__ import annotations

from html import escape
from math import atan2, ceil, cos, dist, floor, sin
from string import Template

from .data import CAMPS, from_base, leg
from .simulator import Result
from .study import Findings
from .wording import apart, box_plan, clock, listed, minutes, smite_camps

LIGHT = {
    "surface": "#ffffff", "ink": "#221a21", "soft": "#625762", "line": "#e3dee3", "axis": "#a79da6",
    "band": "#f1edf1", "ground": "#e4ece2", "road": "#f8faf7", "water": "#c9dfeb", "ours": "#c01f4a", "second": "#2a6fdb", "third": "#b7791f",
    "health": "#1f8a4c", "mana": "#2a6fdb", "on_ours": "#ffffff",
}  # fmt: skip
DARK = {
    "surface": "#1e191d", "ink": "#f0ebef", "soft": "#b3a8b0", "line": "#383037", "axis": "#6d626a",
    "band": "#2a2328", "ground": "#1f2b24", "road": "#2d3a32", "water": "#1f3947", "ours": "#e8557a", "second": "#4f8ff0", "third": "#c88a22",
    "health": "#3fae6d", "mana": "#4f8ff0", "on_ours": "#1e191d",
}  # fmt: skip
WIDE, NARROW = 700, 320  # drawing units. At these sizes the text is 13 pixels high.
FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
NBSP = "\u00a0"
_RULES = Template(
    """.chart text{font-family:$font;font-size:13px;fill:$ink}
.chart .soft{fill:$soft}.chart .strong{font-weight:600}.chart .on{fill:$on_ours;font-weight:600}
.chart .value{paint-order:stroke;stroke:$surface;stroke-width:4px;stroke-linejoin:round}
.chart .place{paint-order:stroke;stroke:$ground;stroke-width:3px;stroke-linejoin:round}
.chart .back{fill:$surface}.chart .band{fill:$band}.chart .ground{fill:$ground}.chart .base{fill:$road}
.chart .road{stroke:$road;stroke-linecap:round;stroke-linejoin:round;fill:none}
.chart .water{stroke:$water;fill:none}.chart .grid{stroke:$line}.chart .axis{stroke:$axis}
.chart .guide{stroke:$soft;stroke-width:1.5;stroke-dasharray:6 4;fill:none}.chart .lead{stroke:$axis;fill:none}
.chart .way{stroke:$ours;stroke-width:2.5;fill:none;stroke-linejoin:round;stroke-linecap:round}
.chart .blink{stroke:$ours;stroke-width:2.5;fill:none;stroke-dasharray:1 5;stroke-linecap:round}
.chart .halo{stroke:$ground;stroke-width:7;fill:none;stroke-linejoin:round;stroke-linecap:round}
.chart .curve{stroke-width:2;fill:none;stroke-linejoin:round;stroke-linecap:round}
.chart .ours{fill:$ours}.chart .second{fill:$second}.chart .third{fill:$third}.chart .neutral{fill:$ink}
.chart .health{fill:$health}.chart .mana{fill:$mana}.chart .camp{fill:$soft}.chart .on-camp{fill:$surface;font-weight:600}
.chart .l-ours{stroke:$ours}.chart .l-second{stroke:$second}.chart .l-third{stroke:$third}
.chart .l-health{stroke:$health}.chart .l-mana{stroke:$mana}.chart .wash{opacity:.12}.chart .dot{opacity:.75}
.chart .ring{stroke:$surface;stroke-width:2}
"""
)


def style() -> str:
    """The rules for all charts, in light and dark."""
    light, dark = (_RULES.substitute(colours, font=FONT) for colours in (LIGHT, DARK))
    return f"{light}@media (prefers-color-scheme:dark){{\n{dark}}}\n"


def text_width(words: str, size: float = 13, strong: bool = False) -> float:
    """A careful estimate: the common screen fonts are not wider than this."""
    hundredths = 0
    for letter in words:
        if letter in NBSP + " .,:;'|!ijlI/":
            hundredths += 36
        elif letter in "frt-()":
            hundredths += 44
        elif letter in "mwMW%+=−":
            hundredths += 98
        else:
            hundredths += 78 if letter.isupper() else 64
    return hundredths * size / 100 * (1.13 if strong else 1)


def wrapped(words: str, width: float, size: float = 13) -> list:
    """The text in lines that are not wider than `width`. Names like Red Buff stay together."""
    for name in CAMPS:
        words = words.replace(name, name.replace(" ", NBSP))
    lines: list = []
    for word in words.split(" "):
        if lines and text_width(f"{lines[-1]} {word}", size) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def _n(value: float) -> str:
    """A coordinate with at most one decimal."""
    text = f"{value:.1f}"
    return "0" if text in ("-0.0", "0.0") else text.removesuffix(".0")


class Drawing:
    def __init__(self, width: float, height: float, title: str, about: str):
        self.width, self.height, self.title, self.about = width, height, title, about
        self.track = None  # the plot for the readout: x of its first and last row, then its top and bottom
        self.parts: list = []

    def text(self, x, y, words, kind="", anchor="start") -> None:
        extra = f' class="{kind}"' if kind else ""
        extra += f' text-anchor="{anchor}"' if anchor != "start" else ""
        self.parts.append(f'<text x="{_n(x)}" y="{_n(y)}"{extra}>{escape(words)}</text>')

    def line(self, x1, y1, x2, y2, kind) -> None:
        self.parts.append(f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" class="{kind}"/>')

    def path(self, points, kind, closed=False, width=None) -> None:
        shape = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in points) + ("Z" if closed else "")
        extra = f' stroke-width="{_n(width)}"' if width else ""
        self.parts.append(f'<path d="{shape}" class="{kind}"{extra}/>')

    def box(self, x, y, width, height, kind, tip="", round_=0) -> None:
        extra = f' rx="{_n(round_)}"' if round_ else ""
        shape = f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(max(0, width))}" height="{_n(height)}"{extra} class="{kind}"'
        self.parts.append(f"{shape}><title>{escape(tip)}</title></rect>" if tip else f"{shape}/>")

    def dot(self, x, y, radius, kind, tip="") -> None:
        shape = f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(radius)}" class="{kind}"'
        self.parts.append(f"{shape}><title>{escape(tip)}</title></circle>" if tip else f"{shape}/>")

    def diamond(self, x, y, radius, kind, tip="") -> None:
        shape = f"M{_n(x)} {_n(y - radius)}L{_n(x + radius)} {_n(y)}L{_n(x)} {_n(y + radius)}L{_n(x - radius)} {_n(y)}Z"
        self.parts.append(f'<path d="{shape}" class="{kind}"><title>{escape(tip)}</title></path>')

    def svg(self, kind: str = "", alone: bool = False) -> str:
        """The drawing for a page, or with its own colours and background for a file."""
        label = f"{self.title}. {self.about}"
        head = f'viewBox="0 0 {_n(self.width)} {_n(self.height)}" role="img" aria-label="{escape(label)}"'
        body = "\n".join(self.parts)
        if not alone:
            track = f' data-track="{" ".join(map(_n, self.track))}"' if self.track else ""
            return f'<svg class="chart {kind}" {head}{track}>\n{body}\n</svg>'
        size = f'xmlns="http://www.w3.org/2000/svg" width="{_n(self.width)}" height="{_n(self.height)}"'
        back = f'<rect width="{_n(self.width)}" height="{_n(self.height)}" class="back"/>'
        return f'<svg class="chart" {size} {head}>\n<style>\n{style()}</style>\n{back}\n{body}\n</svg>\n'


def _axis(low: float, high: float, most: int, steps=(1, 2, 5, 10, 20, 50, 100, 200, 500, 1000)) -> list:
    """At most `most` round values, and at least two. The first is not above `low` and the last is not below `high`."""
    for step in steps:
        first, last = floor(low / step), ceil(high / step)
        if last - first < most:
            break
    return [step * number for number in range(first, max(last, first + 1) + 1)]


CLOCK_STEPS = (10, 20, 30, 40, 60, 120, 300)  # seconds between two ticks on the game clock


# ---- the clear on the map ------------------------------------------------------------------------------

_LANES = (
    ((1050, 1900), (1050, 12300), (2600, 13800), (12900, 13800)),
    ((1900, 1900), (12900, 12900)),
    ((1900, 1050), (12300, 1050), (13800, 2600), (13800, 12900)),
)
_RIVER = ((1700, 13100), (4300, 10400), (7400, 7400), (10400, 4300), (13100, 1700))
_WINDOW = 9700  # the part of the map that is shown, in game units
_PLACES = {
    "blue": (("Top lane", (1050, 4700)), ("Mid lane", (4900, 4900)), ("Bottom lane", (5200, 1050)), ("River", (8050, 6750))),
    "red": (("Top lane", (9600, 13800)), ("Mid lane", (9900, 9900)), ("Bottom lane", (13800, 10100)), ("River", (6750, 8050))),
}


def route_map(findings: Findings, wide: bool) -> Drawing:
    """The route between the real camp positions. Lanes and river are only sketched."""
    result = findings.best
    setup, doc = result.setup, findings.rules.doc
    size = 560 if wide else NARROW
    about = f"From the base to {listed(setup.order)}. Dotted parts are jumps with Deceive."
    drawing = Drawing(size, size, f"The route on the {setup.side} side", about)
    left = 0 if setup.side == "blue" else doc["map"]["size"]["at"][0] - _WINDOW
    bottom = 0 if setup.side == "blue" else doc["map"]["size"]["at"][1] - _WINDOW
    scale = size / _WINDOW

    def at(point) -> tuple:
        return (point[0] - left) * scale, size - (point[1] - bottom) * scale

    def cut(points, spare=1500) -> list:
        """The part of a sketched line that is inside the picture or just outside, sampled finely."""
        fine = [
            (a[0] + (b[0] - a[0]) * part / 40, a[1] + (b[1] - a[1]) * part / 40)
            for a, b in zip(points, points[1:])
            for part in range(41)
        ]
        low, high = -spare, _WINDOW + spare
        return [at(p) for p in fine if low <= p[0] - left <= high and low <= p[1] - bottom <= high]

    drawing.box(0, 0, size, size, "ground")
    drawing.path(cut(_RIVER), "water", width=1500 * scale)
    for lane in _LANES:
        inside = cut(lane)
        if inside:
            drawing.path(inside, "road", width=760 * scale)
    base = at(doc["map"]["sides"][setup.side]["spawn"]["at"])
    drawing.dot(*base, 1900 * scale, "base")

    ways, jumps = _route(findings, result)
    lines = [[at(point) for point in way] for way in ways]
    places = {camp: at(doc["map"]["sides"][setup.side]["camps"][camp]["at"]) for camp in setup.order}
    radius = 13 if wide else 11
    done = {event.camp: event.time for event in result.events if event.kind == "cleared"}

    # The labels choose their places first. Then the arrows keep off them.
    taken = [(x - radius - 2, y - radius - 2, x + radius + 2, y + radius + 2) for x, y in places.values()]
    labels = []
    for name, below, place, away in [("Base", "", base, 9)] + [(camp, clock(done[camp]), places[camp], radius + 4) for camp in setup.order]:
        others = [dot for dot in (base, *places.values()) if dot != place]
        x, y, area = _free_place(name, below, place, away, size, taken, lines, others)
        taken.append(area)
        labels.append((x, y, name, below))

    for line in lines:
        drawing.path(line, "halo")
    arrows: list = []
    for line in lines:
        drawing.path(line, "way")
        arrow = _arrow(line, 7 if wide else 5.5, taken, arrows)
        if arrow:
            arrows.append(arrow)
            drawing.path(arrow, "ours", closed=True)
    for start, end in jumps:
        drawing.path([at(start), at(end)], "blink")
    drawing.dot(*base, 5, "neutral ring")
    if wide:
        for words, place in _PLACES[setup.side]:
            x, y = at(place)
            drawing.text(x, y + 4.5, words, "soft", "middle")
    for number, (x, y) in enumerate(places.values(), 1):
        drawing.dot(x, y, radius, "ours ring")
        drawing.text(x, y + 4.5, str(number), "on", "middle")
    for x, y, name, below in labels:
        drawing.text(x, y, name, "strong place")
        if below:
            drawing.text(x, y + 15, below, "soft place")
    return drawing


def _route(findings: Findings, result: Result) -> tuple:
    """The walked lines and the jumps of a clear, in game units."""
    doc, setup = findings.rules.doc, result.setup
    first, second = setup.order[:2]
    ways, jumps = [], []
    if setup.early[1]:
        ways.append(from_base(doc, setup.side, second)["route"])
        ways.append(leg(doc, setup.side, second, first)["route"])
    else:
        ways.append(from_base(doc, setup.side, first)["route"])
    jumped = {event.camp for event in result.events if event.kind == "hop"}
    for start, end in zip(setup.order, setup.order[1:]):
        way = leg(doc, setup.side, start, end)
        if end in jumped:
            before, after = way["hop_route"]
            ways += [part for part in (before, after) if len(part) > 1]
            jumps.append((before[-1], after[0]))
        else:
            ways.append(way["route"])
    return ways, jumps


def _arrow(way: list, size: float, taken: list, arrows: list) -> list | None:
    """The corners of an arrow head for this way, the tip first, or nothing if there is no room for one.

    It stands on a long straight piece, best behind its middle, and keeps off the camps, the labels and the other arrows.
    """
    half = 0.64 * size  # half of its length
    middles = [tuple(sum(places) / 3 for places in zip(*arrow)) for arrow in arrows]
    for long, start, end in sorted(((dist(*piece), *piece) for piece in zip(way, way[1:])), reverse=True):
        turn = atan2(end[1] - start[1], end[0] - start[0])
        for share in (0.65, 0.5, 0.8, 0.35, 0.2):
            x, y = (a + share * (b - a) for a, b in zip(start, end))
            free = all(dist((x, y), (min(max(x, a), c), min(max(y, b), d))) > half for a, b, c, d in taken)
            if free and min(share, 1 - share) * long > half and all(dist((x, y), middle) > 2 * half + 3 for middle in middles):
                tip = x + half * cos(turn), y + half * sin(turn)
                return [tip] + [(tip[0] - 1.5 * size * cos(turn + side), tip[1] - 1.5 * size * sin(turn + side)) for side in (-0.55, 0.55)]
    return None


def _free_place(name: str, below: str, place: tuple, away: float, size: float, taken: list, lines: list, others: list) -> tuple:
    """A spot for a label: inside the picture and off the other labels, then clearly at its own camp, then off the route."""
    width = max(text_width(name, strong=True), text_width(below)) + 2
    height = 30 if below else 15
    x, y = place
    spots = [
        (x + away, y - height / 2), (x - away - width, y - height / 2),
        (x - width / 2, y - away - height), (x - width / 2, y + away),
        (x + away, y - away - height / 2), (x + away, y + away - height / 2),
        (x - away - width, y - away - height / 2), (x - away - width, y + away - height / 2),
        (x - 5, y - away - height), (x - 5, y + away),
    ]  # fmt: skip

    def trouble(spot) -> tuple:
        area = (spot[0], spot[1], spot[0] + width, spot[1] + height)
        outside = min(area) < 3 or max(area) > size - 3
        clash = any(area[0] < b[2] and b[0] < area[2] and area[1] < b[3] and b[1] < area[3] for b in taken)
        gaps = [dist(dot, (min(max(dot[0], area[0]), area[2]), min(max(dot[1], area[1]), area[3]))) for dot in [place, *others]]
        doubtful = min(gaps[1:]) < 1.5 * gaps[0]  # nearly as close to another camp as to its own
        crossed = sum(
            area[0] <= a[0] + (b[0] - a[0]) * part / 60 <= area[2] and area[1] <= a[1] + (b[1] - a[1]) * part / 60 <= area[3]
            for line in lines
            for a, b in zip(line, line[1:])
            for part in range(61)
        )
        return outside + clash, doubtful, crossed

    best = min(spots, key=trouble)
    return best[0] + 1, best[1] + 12, (best[0], best[1], best[0] + width, best[1] + height)


# ---- the clear over time ---------------------------------------------------------------------------------


def clear_timeline(findings: Findings, wide: bool) -> Drawing:
    """Where Shaco fights, when boxes and Smite come, and his health and mana."""
    result = findings.best
    width = WIDE if wide else NARROW
    left, right = (62, width - 20) if wide else (54, width - 18)
    clocks = _axis(0, result.time, 10 if wide else 5, CLOCK_STEPS)
    end = clocks[-1]

    def x(time) -> float:
        return left + (right - left) * time / end

    samples = result.samples
    low = min(samples, key=lambda sample: sample[1])
    about = (
        f"The clear ends at {clock(result.time)}. Health is lowest at {clock(low[0])} with {low[1]:.0f} points. "
        f"Mana is lowest with {min(sample[3] for sample in samples):.0f} points."
    )
    panel = 118 if wide else 104
    names = _in_rows([f"{number} {camp}" for number, camp in enumerate(result.setup.order, 1)], right - left)
    above = 18 * len(names) + 6
    top = above + 84 + 30
    drawing = Drawing(width, top + 2 * panel + 34 + 46, "Health and mana during the clear", about)
    bottom = top + 2 * panel + 34
    drawing.track = x(0), x(floor(result.time)), above, bottom

    fights = _fights(result)
    for _, start, stop in fights:
        drawing.box(x(start), above, x(stop) - x(start), bottom - above, "band")
    for row, words in enumerate(names):
        drawing.text(left, 14 + 18 * row, words)
    for middle, words in ((19, "Camp"), (43, "Boxes"), (67, "Smite")):
        drawing.text(left - 8, above + middle, words, "soft", "end")
    for camp, start, stop in fights:
        tip = f"{camp}: {clock(start)} to {clock(stop)}"
        middle, room = (x(start) + x(stop)) / 2, max(12, x(stop) - x(start) - 2)  # a short fight still shows its number
        drawing.box(middle - room / 2, above + 4, room, 21, "camp", tip, round_=3)
        number = result.setup.order.index(camp) + 1
        drawing.text(middle, above + 19, str(number), "on-camp", "middle")
    for event in result.events:
        if event.kind == "box":
            drawing.diamond(x(event.time), above + 39, 6, "ours ring", f"Box at {event.camp}, {clock(event.time)}")
        elif event.kind == "smite":
            drawing.dot(x(event.time), above + 63, 5.5, "neutral ring", f"Smite at {event.camp}, {clock(event.time)}")

    for number, (kind, title, column) in enumerate((("health", "Health points", 1), ("mana", "Mana points", 3))):
        base = top + panel + number * (panel + 34)
        ticks = _axis(0, max(sample[column] for sample in samples), 6)

        def y(points, base=base, high=ticks[-1]) -> float:
            return base - (panel - 12) * points / high

        lowest = min(samples, key=lambda sample: sample[column])
        words = f"lowest {lowest[column]:.0f} at {clock(lowest[0])}"
        begin = right - text_width(words)
        drawing.text(12, base - panel - 4, title, "strong")
        drawing.text(begin, base - panel - 4, words)
        for tick in ticks:
            drawing.line(left, y(tick), right, y(tick), "axis" if tick == 0 else "grid")
            drawing.text(left - 8, y(tick) + 4.5, f"{tick:,}", "soft", "end")
        points = _thinned([(x(sample[0]), y(sample[column])) for sample in samples])
        drawing.path([(points[0][0], base)] + points + [(points[-1][0], base)], f"{kind} wash", closed=True)
        drawing.path(points, f"curve l-{kind}")
        drawing.dot(x(lowest[0]), y(lowest[column]), 4, f"{kind} ring")
        drawing.dot(begin - 9, base - panel - 8.5, 4, f"{kind} ring")  # the key to the dot on the curve
    for tick in clocks:
        drawing.line(x(tick), bottom, x(tick), bottom + 5, "axis")
        drawing.text(x(tick), bottom + 19, minutes(tick), "soft", "middle")
    drawing.text((left + right) / 2, bottom + 39, "Game clock (minutes:seconds)", "soft", "middle")
    return drawing


def moments(result: Result, step: int) -> list:
    """(time, where, health, mana) every few seconds, for the readout and the table."""
    fights = _fights(result)
    left_base = next(event.time for event in result.events if event.kind == "leave base")
    found = []
    for time in range(0, floor(result.time) + 1, step):
        before = [sample for sample in result.samples if sample[0] <= time][-1]
        after = next((sample for sample in result.samples if sample[0] > time), before)
        part = (time - before[0]) / (after[0] - before[0]) if after[0] > before[0] else 0
        health, mana = (before[column] + (after[column] - before[column]) * part for column in (1, 3))
        where = next((camp for camp, start, stop in fights if start <= time < stop), None)
        ahead = next((camp for camp, start, _ in fights if start > time), None)
        if time < left_base:
            where = "in the base"
        elif ahead and not where:
            there = any(event.kind == "arrive" and event.camp == ahead and event.time <= time for event in result.events)
            where = f"waiting at {ahead}" if there else f"on the way to {ahead}"
        found.append((time, where or fights[-1][0], health, mana))  # a clear can end on a full second
    return found


def _fights(result: Result) -> list:
    """(camp, start, end) of each fight. It ends when the camp dies or when Shaco leaves, which can be at once."""
    found = []
    for camp in result.setup.order:
        times = {kind: [e.time for e in result.events if e.camp == camp and e.kind == kind] for kind in ("arrive", "appear")}
        ends = [e.time for e in result.events if e.camp == camp and e.kind in ("leave", "cleared")]
        if times["arrive"] and ends:
            start = max(times["arrive"] + times["appear"])
            if min(ends) >= start:  # or else the camp died before he got there
                found.append((camp, start, min(ends)))
    return found


def _in_rows(words: list, width: float) -> list:
    """Short texts joined into as few rows as fit."""
    rows: list = []
    for word in words:
        if rows and text_width(f"{rows[-1]}   {word}") <= width:
            rows[-1] += f"\u2003{word}"
        else:
            rows.append(word)
    return rows


def _thinned(points: list) -> list:
    """The same line without points that change nothing at one decimal."""
    kept: list = []
    for point in ((round(x, 1), round(y, 1)) for x, y in points):
        if kept and kept[-1] == point:
            continue
        if len(kept) > 1 and kept[-2][1] == kept[-1][1] == point[1]:
            kept[-1] = point
            continue
        kept.append(point)
    return kept


# ---- the other good clears -------------------------------------------------------------------------------


def top_setups(findings: Findings, wide: bool) -> Drawing:
    """The best clear found from each starting camp and on the other map side, by the seconds they lose."""
    results = findings.good_clears
    best = results[0].time
    width = WIDE if wide else NARROW
    inside = 400 if wide else width - 24
    left, right = (430, width - 62) if wide else (12, width - 70)
    ticks = _axis(0, max(results[-1].time - best, 1), 7 if wide else 6)
    blocks = []
    for result in results:
        setup = result.setup
        name = f"Start on {setup.order[0]}, {setup.side} side: {clock(result.time)}"
        lines = [(line, "") for line in wrapped(", ".join(setup.order), inside)]
        lines += [(line, "soft") for line in wrapped(f"Smite: {listed(smite_camps(setup))}.", inside)]
        lines += [(line, "soft") for line in wrapped(f"Boxes: {box_plan(setup)}. Skills:{NBSP}{NBSP.join(setup.skills)}.", inside)]
        blocks.append((name, lines, result.time - best))
    heights = [20 + 17 * len(lines) + (18 if wide else 34) for _, lines, _ in blocks]
    about = ". ".join(name for name, _, _ in blocks) + "."
    drawing = Drawing(width, 46 + sum(heights) + 4, "The best clear found from each camp", about)

    for tick in ticks:
        x = left + (right - left) * tick / ticks[-1]
        drawing.line(x, 40, x, drawing.height - 6, "axis" if tick == 0 else "grid")
        drawing.text(x, 34, f"{tick}", "soft", "middle")
    drawing.text(left, 14, "Seconds behind the best clear", "soft")
    top = 46
    for (name, lines, late), height in zip(blocks, heights):
        if not wide:  # the text needs a clean background, because the grid runs behind it
            drawing.box(0, top, width, 24 + 17 * len(lines), "back")
        drawing.text(12, top + 16, name, "strong")
        for number, (line, kind) in enumerate(lines):
            drawing.text(12, top + 35 + 17 * number, line, kind)
        y = top + 4 if wide else top + 26 + 17 * len(lines)
        length = (right - left) * late / ticks[-1]
        drawing.box(left, y, length, 16, "second", f"{name}, {apart(late)}", round_=3)
        drawing.text(left + length + 6, y + 13, apart(late) if late else "fastest", "value")
        top += height
    return drawing


# ---- what the assumptions change ---------------------------------------------------------------------------


def what_if(findings: Findings, wide: bool) -> Drawing:
    """How much the time of the recommended clear moves when one assumption changes."""
    rows = sorted((change for change in findings.what_ifs if abs(change.change) >= 0.05), key=lambda row: row.change)
    width = WIDE if wide else NARROW
    inside = 410 if wide else width - 24
    left, right = (470, width - 66) if wide else (62, width - 70)
    ticks = _axis(min([row.change for row in rows] + [0]), max([row.change for row in rows] + [1]), 6)
    low, high = ticks[0], ticks[-1]

    def x(seconds) -> float:
        return left + (right - left) * (seconds - low) / (high - low)

    blocks = [(row, wrapped(row.what, inside)) for row in rows]
    heights = [max(16, 17 * len(lines)) + (12 if wide else 30) for _, lines in blocks]
    about = "Change in seconds: " + ". ".join(f"{row.what}, {apart(row.change)}" for row in rows) + "."
    drawing = Drawing(width, 48 + sum(heights) + 2, "What the assumptions change", about)
    drawing.text(width - 12 if wide else 12, 14, "Change of the clear time in seconds", "soft", "end" if wide else "start")
    for tick in ticks:
        drawing.line(x(tick), 40, x(tick), drawing.height - 4, "axis" if tick == 0 else "grid")
        drawing.text(x(tick), 34, f"{'+' if tick > 0 else '−' if tick < 0 else ''}{abs(tick)}", "soft", "middle")
    top = 46
    for (row, lines), height in zip(blocks, heights):
        if not wide:
            drawing.box(0, top, width, 17 * len(lines) + 5, "back")
        for number, line in enumerate(lines):
            drawing.text(12, top + 14 + 17 * number, line)
        y = top + 1 if wide else top + 17 * len(lines) + 6
        start, stop = sorted((x(0), x(row.change)))
        drawing.box(start, y, stop - start, 16, "third" if row.change > 0 else "second", f"{row.what}: {apart(row.change)}", round_=3)
        if row.change > 0:
            drawing.text(stop + 6, y + 13, apart(row.change), "value")
        else:
            drawing.text(start - 6, y + 13, apart(row.change), "value", "end")
        top += height
    return drawing


# ---- does the model help -------------------------------------------------------------------------------------

METHOD_NAMES = {"model": "Model-guided search", "local": "Local search", "random": "Random search"}
_COLOURS = {"model": "ours", "local": "second", "random": "third"}
FROM_CLEAR = 20  # the curves start here: the first few clears depend mostly on luck


def search_comparison(findings: Findings, wide: bool) -> Drawing:
    """The best time so far against the number of simulated clears, for three ways to search."""
    race = findings.race
    width = WIDE if wide else NARROW
    left, right = (62, width - 74) if wide else (50, width - 14)
    curves = {name: curve[FROM_CLEAR - 1 :] for name, curve in race.curves.items()}
    order = sorted(curves, key=lambda name: curves[name][-1])
    values = [time for curve in curves.values() for time in curve]
    ticks = _axis(min(values), max(values), 8, CLOCK_STEPS)
    top = 30 + 20 * len(order)
    height = top + (270 if wide else 230) + 52
    bottom = height - 52
    runs = findings.plan.runs
    about = f"Mean of {runs} runs. After {race.budget} clears: " + ", ".join(
        f"{METHOD_NAMES[name]} {clock(curves[name][-1])}" for name in order
    )
    drawing = Drawing(width, height, "Best time found with the same number of clears", about + ".")

    def x(number) -> float:
        return left + (right - left) * (number - FROM_CLEAR) / (race.budget - FROM_CLEAR)

    def y(time) -> float:
        return bottom - (bottom - top) * (time - ticks[0]) / (ticks[-1] - ticks[0])

    drawing.track = x(FROM_CLEAR), x(race.budget), top, bottom
    drawing.text(12, 16, f"Best time so far, mean of {runs} runs", "strong")
    for row, name in enumerate(order):
        drawing.line(12, 32 + 20 * row, 34, 32 + 20 * row, f"curve l-{_COLOURS[name]}")
        drawing.text(42, 36.5 + 20 * row, f"{METHOD_NAMES[name]}: {clock(curves[name][-1])}")
    for tick in ticks:
        drawing.line(left, y(tick), right, y(tick), "axis" if tick == ticks[0] else "grid")
        drawing.text(left - 8, y(tick) + 4.5, minutes(tick), "soft", "end")
    for tick in _axis(0, race.budget, 8 if wide else 5):
        if FROM_CLEAR <= tick <= race.budget:
            drawing.line(x(tick), bottom, x(tick), bottom + 5, "axis")
            drawing.text(x(tick), bottom + 19, f"{tick:,}", "soft", "middle")
    drawing.text((left + right) / 2, bottom + 41, "Simulated clears", "soft", "middle")
    for name in reversed(order):
        points = [(x(number), y(time)) for number, time in enumerate(curves[name], FROM_CLEAR)]
        drawing.path(_corners(points), f"curve l-{_COLOURS[name]}")
        drawing.dot(*points[-1], 4, f"{_COLOURS[name]} ring", f"{METHOD_NAMES[name]}: {clock(curves[name][-1])}")
    if wide:
        last = -20.0
        for name in sorted(order, key=lambda name: y(curves[name][-1])):
            spot = max(y(curves[name][-1]), last + 17)
            if spot - y(curves[name][-1]) > 2:
                drawing.path([(right + 6, y(curves[name][-1])), (right + 13, spot)], "lead")
            drawing.text(right + 16, spot + 4.5, clock(curves[name][-1]))
            last = spot
    return drawing


def _corners(points: list) -> list:
    """The points of a falling staircase that matter."""
    kept = [points[0]]
    for before, here, after in zip(points, points[1:], points[2:]):
        if not before[1] == here[1] == after[1]:
            kept.append(here)
    return kept + points[-1:]


def predicted_vs_actual(findings: Findings, wide: bool) -> Drawing:
    """The guess of the learner against the simulated time, for clears it has not seen."""
    learner = findings.learner
    width = 560 if wide else NARROW
    left, right, top = (62, width - 20, 48) if wide else (50, width - 18, 48)
    bottom = top + right - left
    values = [time for pair in learner.points for time in pair]
    ticks = _axis(min(values), max(values), 8 if wide else 5, CLOCK_STEPS)
    about = (
        f"{learner.test} clears. The mean error is {learner.error:.1f} seconds and the rank correlation is {learner.correlation:.2f}."
    )
    drawing = Drawing(width, bottom + 50, "Guessed and simulated clear times", about)

    def across(time) -> float:
        return left + (right - left) * (time - ticks[0]) / (ticks[-1] - ticks[0])

    def up(time) -> float:
        return bottom - (bottom - top) * (time - ticks[0]) / (ticks[-1] - ticks[0])

    drawing.line(12, 11.5, 40, 11.5, "guide")
    drawing.text(48, 16, "guess = simulation")
    drawing.text(12, 36, "Guess of the model (minutes:seconds)", "soft")
    for tick in ticks:
        words = minutes(tick)
        drawing.line(left, up(tick), right, up(tick), "axis" if tick == ticks[0] else "grid")
        drawing.line(across(tick), top, across(tick), bottom, "axis" if tick == ticks[0] else "grid")
        drawing.text(left - 8, up(tick) + 4.5, words, "soft", "end")
        drawing.text(across(tick), bottom + 18, words, "soft", "middle")
    drawing.text((left + right) / 2, bottom + 39, "Simulated time (minutes:seconds)", "soft", "middle")
    for truth, guess in learner.points:
        drawing.dot(across(truth), up(guess), 3.5 if wide else 2.5, "ours dot", f"Simulated {clock(truth)}, guessed {clock(guess)}")
    drawing.path([(left, bottom), (right, top)], "guide")
    return drawing


CHARTS = {
    "route_map": route_map,
    "clear_timeline": clear_timeline,
    "top_setups": top_setups,
    "what_if": what_if,
    "search_comparison": search_comparison,
    "predicted_vs_actual": predicted_vs_actual,
}
