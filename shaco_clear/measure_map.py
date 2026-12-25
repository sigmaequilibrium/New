"""Measures all walks on the game's minimap picture and writes them into the data file.

This is only needed when the map has changed. Walls are black in the picture. A walk is the shortest
way around them, from pixel to pixel, and then pulled straight wherever nothing is in between. A hop
is one blink of Deceive, placed where it makes the way shortest. It may cross a wall.
"""
from __future__ import annotations

import copy
import hashlib
import struct
import zlib
from heapq import heappop, heappush
from itertools import combinations
from math import ceil, dist, gcd, hypot, inf, sqrt

from .data import CAMPS, DATA_FILE, SIDES, DataError, leg, save, value
from .patch_check import PNG, Files, download, position

BLACK = 4  # a pixel is wall if red, green and blue are not above this
EDGE = 3  # pixels of wall around the picture, so that no step can leave it
ROUGHLY = 45  # game units by which the drawn route may differ from the measured one


def run(doc: dict, say=print, fetch=download, path=DATA_FILE) -> int:
    """Measure everything again, say what changed and store it."""
    changed = copy.deepcopy(doc)
    files = Files(doc["sources"], fetch)
    places = [changed["map"]["size"]]
    for side in SIDES:
        body = changed["map"]["sides"][side]
        places += [body["spawn"]] + [body["camps"][camp] for camp in CAMPS]
    for place in places:
        found = position(files, place)
        if found is None:
            raise DataError(f"the map file has no position at {' > '.join(map(str, place['path']))}")
        place["at"] = found
    png = files.minimap()
    changed["sources"]["minimap"]["sha256"] = hashlib.sha256(png).hexdigest()
    ground = Ground(open_pixels(png), changed["map"]["size"]["at"])
    changed["map"]["pixel"] = round(max(ground.unit), 1)
    blink = value(doc, "deceive", "blink_range")

    for side in SIDES:
        say(f"Measuring the {side} side")
        body, old = changed["map"]["sides"][side], doc["map"]["sides"][side]
        body["from_base"], body["legs"] = measure(ground, body, blink)
        for camp in CAMPS:
            _compare(say, f"Base to {camp}", old["from_base"][camp], body["from_base"][camp])
        for pair in body["legs"]:
            _compare(say, pair.replace(" - ", " to "), leg(doc, side, *pair.split(" - ")), body["legs"][pair])
    if changed == doc:
        say("Nothing changed.")
    else:
        save(changed, path)
        say(f"Wrote the new ways to {path}")
    return 0


def _compare(say, name: str, old: dict, new: dict) -> None:
    before, after = (f"{way['walk']}" + (f" ({sum(way['hop'])} with a hop)" if "hop" in way else "") for way in (old, new))
    if before != after:
        say(f"  {name}: {before} is now {after}")


def measure(ground: Ground, body: dict, blink: float) -> tuple:
    """The ways from the base and between all camps of one side, as the data file stores them."""
    places = {camp: body["camps"][camp]["at"] for camp in CAMPS}
    cells = {camp: ground.cell(place) for camp, place in places.items()}
    fields = {camp: ground.field(cell) for camp, cell in cells.items()}
    base, home = body["spawn"]["at"], ground.cell(body["spawn"]["at"])
    from_base, legs = {}, {}
    for camp in CAMPS:
        way = ground.pulled(ground.trace(fields[camp], home))
        from_base[camp] = {"walk": _whole(ground, way, base, places[camp]), "route": ground.sketch(way)}
    for start, end in combinations(CAMPS, 2):
        way = ground.pulled(ground.trace(fields[start], cells[end])[::-1])
        jump, land = ground.hop(fields[start][0], fields[end][0], cells[end], blink)
        before = ground.pulled(ground.trace(fields[start], jump)[::-1])
        after = ground.pulled(ground.trace(fields[end], land))
        legs[f"{start} - {end}"] = {
            "walk": _whole(ground, way, places[start], places[end]),
            "route": ground.sketch(way),
            "hop": [round(ground.length(before)), round(ground.length(after))],
            "hop_route": [ground.sketch(before), ground.sketch(after)],
        }
    return from_base, legs


def _whole(ground: Ground, way: list, start: list, end: list) -> int:
    """The length in whole units. The pixels at both ends are not exact, so a straight line is the least."""
    return max(round(ground.length(way)), ceil(dist(start, end)))


class Ground:
    """The open pixels of the map as one long list of cells, row by row from the top."""

    def __init__(self, rows: list, size: list):
        self.high, wide = len(rows), len(rows[0])
        self.wide = wide + 2 * EDGE
        side, line = bytes(EDGE), bytes(self.wide)
        self.open = b"".join([line] * EDGE + [side + bytes(row) + side for row in rows] + [line] * EDGE)
        self.unit = size[0] / wide, size[1] / self.high  # the size of a pixel in game units
        self.steps = []
        for down in range(-EDGE, EDGE + 1):
            for right in range(-EDGE, EDGE + 1):
                if gcd(down, right) == 1:
                    fine = 6 * max(abs(down), abs(right))
                    between = {round(down * i / fine) * self.wide + round(right * i / fine) for i in range(1, fine + 1)}
                    length = hypot(down * self.unit[1], right * self.unit[0])
                    self.steps.append((down * self.wide + right, length, tuple(sorted(between))))

    def point(self, cell: int) -> tuple:
        """The middle of a pixel in game units. The game counts upwards and the picture downwards."""
        row, column = divmod(cell, self.wide)
        return (column - EDGE + 0.5) * self.unit[0], (self.high - 1 - (row - EDGE) + 0.5) * self.unit[1]

    def cell(self, place: list) -> int:
        """The open pixel that is nearest to a place."""
        column, row = int(place[0] / self.unit[0]) + EDGE, self.high - 1 - int(place[1] / self.unit[1]) + EDGE
        for far in range(self.wide):
            near = [
                ((r - row) ** 2 + (c - column) ** 2, r * self.wide + c)
                for r in range(max(0, row - far), min(self.high + 2 * EDGE, row + far + 1))
                for c in range(max(0, column - far), min(self.wide, column + far + 1))
                if self.open[r * self.wide + c]
            ]
            if near:
                return min(near)[1]
        raise DataError(f"the minimap picture has no open ground near {place}")

    def field(self, start: int) -> tuple:
        """The shortest distance from a cell to every other one, and the cell before each on that way."""
        far, before, queue = [inf] * len(self.open), [start] * len(self.open), [(0.0, start)]
        far[start] = 0.0
        is_open, steps = self.open, self.steps
        while queue:
            length, here = heappop(queue)
            if length > far[here]:
                continue
            for step, more, between in steps:
                there = here + step
                if is_open[there] and length + more < far[there] and all([is_open[here + part] for part in between]):
                    far[there], before[there] = length + more, here
                    heappush(queue, (length + more, there))
        return far, before

    def trace(self, field: tuple, cell: int) -> list:
        """The cells from here back to the start of the field."""
        far, before = field
        if far[cell] == inf:
            raise DataError("the minimap picture has no way between two camps")
        way = [cell]
        while far[way[-1]] > 0:
            way.append(before[way[-1]])
        return way

    def sees(self, a: int, b: int) -> bool:
        """True if a straight line between two cells crosses no wall."""
        (row, column), (last_row, last_column) = divmod(a, self.wide), divmod(b, self.wide)
        down, right = last_row - row, last_column - column
        parts = 3 * max(abs(down), abs(right)) + 1
        return all(
            self.open[round(row + down * i / parts) * self.wide + round(column + right * i / parts)] for i in range(parts + 1)
        )

    def pulled(self, way: list) -> list:
        """The same way with as few corners as possible. Both directions are tried and the shorter one counts."""
        return min((self._pulled(way), self._pulled(way[::-1])[::-1]), key=self.length)

    def _pulled(self, way: list) -> list:
        corners, here = way[:1], 0
        while here < len(way) - 1:
            here = next(there for there in range(len(way) - 1, here, -1) if there == here + 1 or self.sees(way[here], way[there]))
            corners.append(way[here])
        return corners

    def length(self, way: list) -> float:
        points = [self.point(cell) for cell in way]
        return sum(hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(points, points[1:]))

    def hop(self, here: list, there: list, end: int, blink: float) -> tuple:
        """The best blink between two places with these distance fields: (cell before it, cell after it)."""
        reach = []
        for down in range(-int(blink / self.unit[1]), int(blink / self.unit[1]) + 1):
            half = int(sqrt(max(0.0, blink**2 - (down * self.unit[1]) ** 2)) / self.unit[0])
            reach.append((down * self.wide - half, down * self.wide + half + 1))
        x, y = self.point(end)
        middle = [(cell, self.point(cell)) for cell in range(len(here)) if here[cell] < inf]
        # No way can be shorter than this, so the search stops as soon as the bound is not better.
        bounds = sorted((here[cell] + hypot(px - x, py - y) - blink, cell) for cell, (px, py) in middle)
        best, found = inf, (end, end)
        for bound, cell in bounds:
            if bound >= best:
                break
            for low, high in reach:
                start = max(0, cell + low)
                row = there[start : max(0, cell + high)]
                nearest = min(row, default=inf)
                if here[cell] + nearest < best:
                    best, found = here[cell] + nearest, (cell, start + row.index(nearest))
        return found

    def sketch(self, way: list) -> list:
        """The corners for the drawing, without those that hardly matter."""
        return [[round(x), round(y)] for x, y in _simple([self.point(cell) for cell in way])]


def _simple(points: list) -> list:
    if len(points) < 3:
        return points
    (x0, y0), (x1, y1) = points[0], points[-1]
    line = hypot(x1 - x0, y1 - y0) or 1.0
    offs = [abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / line for x, y in points[1:-1]]
    worst = max(offs)
    if worst <= ROUGHLY:
        return [points[0], points[-1]]
    corner = offs.index(worst) + 1
    return _simple(points[: corner + 1])[:-1] + _simple(points[corner:])


def open_pixels(png: bytes) -> list:
    """The rows of a PNG picture from top to bottom, with True for every pixel that is not black."""
    try:
        return _open_pixels(png)
    except (IndexError, struct.error, zlib.error):
        raise DataError("the minimap picture is damaged") from None


def _open_pixels(png: bytes) -> list:
    if not png.startswith(PNG):
        raise DataError("the minimap is no PNG picture")
    spot, packed, head = len(PNG), b"", b""
    while spot < len(png):
        size, kind = struct.unpack(">I4s", png[spot : spot + 8])
        body = png[spot + 8 : spot + 8 + size]
        head, packed = body if kind == b"IHDR" else head, packed + body if kind == b"IDAT" else packed
        spot += size + 12
    wide, high, depth, colours, _, _, interlaced = struct.unpack(">IIBBBBB", head)
    if depth != 8 or colours not in (2, 6) or interlaced:
        raise DataError("the minimap picture has a format that this script cannot read")
    each = 3 if colours == 2 else 4
    raw, line = zlib.decompress(packed), wide * each
    rows, above = [], bytearray(line)
    for start in range(0, high * (line + 1), line + 1):
        row = _unfiltered(raw[start], bytearray(raw[start + 1 : start + 1 + line]), above, each)
        rows.append([max(row[i : i + 3]) > BLACK for i in range(0, line, each)])
        above = row
    return rows


def _unfiltered(kind: int, row: bytearray, above: bytearray, each: int) -> bytearray:
    """A row of a PNG stores differences to the left, to the row above, or to a mix of both."""
    for i in range(len(row)) if kind else ():
        left, up = row[i - each] if i >= each else 0, above[i]
        if kind == 1:
            guess = left
        elif kind == 2:
            guess = up
        elif kind == 3:
            guess = (left + up) // 2
        else:
            corner = above[i - each] if i >= each else 0
            guess = min((left, up, corner), key=lambda near: abs(left + up - corner - near))
        row[i] = (row[i] + guess) % 256
    return row
