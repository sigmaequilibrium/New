import copy
import json
import struct
import tempfile
import unittest
import zlib
from math import hypot, inf
from pathlib import Path
from random import Random

from shaco_clear import data, measure_map, patch_check
from shaco_clear.data import CAMPS, SIDES
from shaco_clear.measure_map import Ground, open_pixels

from .support import DOC


def png(rows: list, filters: str = "0") -> bytes:
    """A PNG of open ground and wall, with colours that only just differ. The filters of the format take turns."""

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    raw, above = b"", bytes(3 * len(rows[0]))
    for number, row in enumerate(rows):
        line = b"".join(bytes([3, 5, 0]) if pixel else bytes([0, 4, 3]) for pixel in row)
        kind = int(filters[number % len(filters)])
        coded = bytearray()
        for i, byte in enumerate(line):
            left, corner = (line[i - 3], above[i - 3]) if i >= 3 else (0, 0)
            up = above[i]
            near = min((left, up, corner), key=lambda guess: abs(left + up - corner - guess))
            coded.append((byte - (0, left, up, (left + up) // 2, near)[kind]) % 256)
        raw, above = raw + bytes([kind]) + coded, line
    head = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def room(gap: int = 5) -> list:
    """60 by 60 pixels with a wall of two pixels down the middle. The way through is `gap` pixels high, at the top."""
    return [[column not in (29, 30) or row < gap for column in range(60)] for row in range(60)]


class ThePicture(unittest.TestCase):
    def test_all_filters_of_the_format_are_read(self):
        for filters in "01234", "4", "31":
            self.assertTrue(open_pixels(png(room(), filters)) == room(), filters)  # a list of the differences takes a minute

    def test_a_damaged_picture_is_an_error(self):
        whole = png(room())
        for broken in (whole[:8], whole[:30], whole[:60], whole[:50] + b"\xff" * 20 + whole[70:], png([[1, 1]]) + b"end"):
            with self.subTest(len(broken)), self.assertRaisesRegex(data.DataError, "picture is damaged"):
                open_pixels(broken)

    def test_other_formats_are_refused(self):
        with self.assertRaisesRegex(data.DataError, "is no PNG picture"):
            open_pixels(b"GIF89a")
        with self.assertRaises(data.DataError):
            open_pixels(png(room()).replace(struct.pack(">IIBB", 60, 60, 8, 2), struct.pack(">IIBB", 60, 60, 8, 3)))


class TheWay(unittest.TestCase):
    """The room is 6,000 units wide and high, so a pixel is 100 units. Heights count from the bottom."""

    def setUp(self):
        self.ground = Ground(room(), [6000, 6000])
        self.left, self.right = self.ground.cell([2050, 3050]), self.ground.cell([3950, 3050])

    def way(self, start, end):
        return self.ground.pulled(self.ground.trace(self.ground.field(start), end))

    def test_open_ground_is_a_straight_line(self):
        way = self.way(self.left, self.ground.cell([1050, 550]))
        self.assertEqual(len(way), 2)
        self.assertAlmostEqual(self.ground.length(way), hypot(1000, 2500))

    def test_a_distance_field_is_close_to_the_straight_lines(self):
        """It knows only 32 directions, also where a pixel is higher than wide."""
        for size in ([6000, 6000], [6000, 9000]):
            ground = Ground(room(), size)
            start = ground.cell([2050, 3050])
            for cell, far in enumerate(ground.field(start)[0]):
                if far < inf and ground.sees(start, cell):
                    straight = ground.length([start, cell])
                    self.assertTrue(straight - 1e-6 <= far <= 1.03 * straight + 1e-6, (size, ground.point(cell)))

    def test_a_wall_has_to_be_walked_around(self):
        # Up to the gap at 5,550, two pixels to the right of it, and down again.
        way = self.way(self.left, self.right)
        by_hand = 2 * hypot(3050 - 5550, 2050 - 2850) + (3150 - 2850)
        self.assertAlmostEqual(self.ground.length(way), by_hand, delta=0.02 * by_hand)
        self.assertTrue(all(self.ground.open[cell] for cell in way))
        self.assertGreaterEqual(max(self.ground.point(cell)[1] for cell in way), 5500)

    def test_a_hop_goes_over_the_wall_and_not_further_than_allowed(self):
        fields = [self.ground.field(cell)[0] for cell in (self.left, self.right)]
        jump, land = self.ground.hop(*fields, self.right, 400)
        (x1, y1), (x2, y2) = self.ground.point(jump), self.ground.point(land)
        self.assertLessEqual(hypot(x1 - x2, y1 - y2), 400)
        self.assertTrue(x1 < 2900 and x2 > 3100)
        self.assertAlmostEqual(fields[0][jump] + fields[1][land], 1900 - 400)

    def test_a_place_inside_a_wall_moves_to_the_nearest_open_pixel(self):
        self.assertEqual(self.ground.point(self.ground.cell([2960, 1050])), (2850, 1050))
        with self.assertRaisesRegex(data.DataError, "no open ground near \\[2960, 1050\\]"):
            Ground([[False] * 60] * 60, [6000, 6000]).cell([2960, 1050])

    def test_a_drawing_leaves_out_only_corners_that_hardly_matter(self):
        rng = Random(1)
        dropped = 0
        for _ in range(200):
            way = [(1000 * rng.random(), 1000 * rng.random()) for _ in range(rng.randrange(2, 9))]
            drawn = measure_map._simple(way)
            self.assertEqual((drawn[0], drawn[-1]), (way[0], way[-1]))
            kept = [way.index(corner) for corner in drawn]
            self.assertEqual(kept, sorted(kept))
            for first, last in zip(kept, kept[1:]):
                (x, y), (x1, y1) = way[first], way[last]
                for a, b in way[first + 1 : last]:
                    off = abs((x1 - x) * (b - y) - (y1 - y) * (a - x)) / hypot(x1 - x, y1 - y)
                    self.assertLessEqual(off, measure_map.ROUGHLY)
                    dropped += 1
        self.assertGreater(dropped, 20)

    def test_a_closed_wall_is_an_error(self):
        closed = Ground(room(0), [6000, 6000])
        field = closed.field(closed.cell([2050, 3050]))
        with self.assertRaisesRegex(data.DataError, "no way between"):
            closed.trace(field, closed.cell([3950, 3050]))


class TheCommand(unittest.TestCase):
    def setUp(self):
        self.doc = copy.deepcopy(DOC)
        places = {camp: [1050 + 700 * number, 2050 + 300 * (number % 3)] for number, camp in enumerate(CAMPS)}
        jungle: dict = {"size": [6000.0, 6000.0]}
        self.doc["map"]["size"]["path"] = ["jungle_map", "size"]
        for side in SIDES:
            body = self.doc["map"]["sides"][side]
            for name, place, at in [("base", body["spawn"], [450, 450])] + [(c, body["camps"][c], places[c]) for c in CAMPS]:
                place["path"] = ["jungle_map", f"{side} {name}"]
                jungle[f"{side} {name}"] = [at[0], 55.5, at[1], 1.0]
        sources = self.doc["sources"]
        self.files = {sources["jungle_map"]["url"]: json.dumps(jungle).encode(), sources["minimap"]["url"]: png(room())}

    def measure(self, doc, path):
        lines = []
        self.assertEqual(measure_map.run(doc, lines.append, self.files.__getitem__, path), 0)
        return "\n".join(lines)

    def test_it_stores_new_ways_and_is_then_content(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "data.json")
            text = self.measure(self.doc, path)
            stored = data.load(path)
            lines = text.splitlines()
            self.assertEqual([line for line in lines if line[0] != " "], ["Measuring the blue side", "Measuring the red side", lines[-1]])
            self.assertEqual(lines[-1], f"Wrote the new ways to {path}")
            old, new = (data.leg(doc, "red", "Gromp", "Red Buff") for doc in (DOC, data.load(path)))
            told = [f"{way['walk']} ({sum(way['hop'])} with a hop)" for way in (old, new)]
            self.assertIn(f"  Gromp to Red Buff: {told[0]} is now {told[1]}", lines)
            old, new = (doc["map"]["sides"]["blue"]["from_base"]["Krugs"]["walk"] for doc in (DOC, data.load(path)))
            self.assertIn(f"  Base to Krugs: {old} is now {new}", lines)
            self.assertIn("Nothing changed.", self.measure(stored, path))
        self.assertEqual(stored["map"]["pixel"], 100)
        body = stored["map"]["sides"]["red"]
        self.assertEqual(body["camps"]["Gromp"]["at"], [1750, 2350])
        self.assertEqual(len(body["legs"]), 15)
        # Blue Buff and Gromp are on the same side of the wall, Red Buff is on the other one.
        self.assertEqual(body["legs"]["Blue Buff - Gromp"]["walk"], round(hypot(700, 300)))
        over = body["legs"]["Gromp - Red Buff"]
        self.assertGreater(over["walk"], 6000)
        self.assertLess(sum(over["hop"]), 2200)
        self.assertNotEqual(stored["sources"]["minimap"]["sha256"], DOC["sources"]["minimap"]["sha256"])

    def test_a_missing_place_stops_it_before_it_writes(self):
        self.doc["map"]["sides"]["blue"]["camps"]["Krugs"]["path"] = ["jungle_map", "nowhere"]
        with self.assertRaisesRegex(data.DataError, "nowhere"):
            measure_map.run(self.doc, lambda line: None, self.files.__getitem__, "/nowhere/at/all.json")

    def test_an_answer_that_is_no_picture_stops_it_too(self):
        url = self.doc["sources"]["minimap"]["url"]
        self.files[url] = b"<html>Please log in</html>"
        with self.assertRaisesRegex(patch_check.DownloadError, url):
            measure_map.run(self.doc, lambda line: None, self.files.__getitem__, "/nowhere/at/all.json")


class TheDataFile(unittest.TestCase):
    def test_writing_it_changes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "data.json")
            data.save(DOC, path)
            self.assertEqual(path.read_text(encoding="utf-8"), data.DATA_FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
