import copy
import gzip
import json
import unittest
from hashlib import sha256
from unittest import mock

from shaco_clear import patch_check
from shaco_clear.data import CAMPS, SIDES
from shaco_clear.wording import minutes

from .support import DOC


PICTURE = patch_check.PNG + b"picture"


def put(document, path, content):
    """Build a made-up game file in which this path leads to this content."""
    step, *rest = path
    inside = None
    if isinstance(document, list) and isinstance(step, int):
        document.extend([None] * (step + 1 - len(document)))
        inside = document[step]
    elif isinstance(document, list):
        field, _, wanted = step.partition("=")
        inside = next((item for item in document if item.get(field) == wanted), None)
        if inside is None:
            inside = {field: wanted}
            document.append(inside)
    else:
        inside = document.get(step)
    if not rest:
        inside = content
    elif inside is None:
        inside = [] if isinstance(rest[0], int) or "=" in rest[0] else {}
    if not isinstance(document, list) or isinstance(step, int):
        document[step] = inside
    if rest:
        put(inside, rest, content)


class Online:
    """Stands in for the game files on the internet. No file of the game is kept in this project."""

    def __init__(self):
        self.doc = copy.deepcopy(DOC)
        self.doc["sources"]["minimap"]["sha256"] = sha256(PICTURE).hexdigest()
        self.files = {self.doc["sources"]["minimap"]["url"]: PICTURE}
        self.trees: dict = {}
        self.set("version", ["version"], DOC["build"])
        for body in DOC["groups"].values():
            for item in body["items"].values():
                if "path" in item:
                    self.item(item, item["value"])
        size = DOC["map"]["size"]
        self.set(size["path"][0], size["path"][1:], size["at"])
        for side in SIDES:
            places = DOC["map"]["sides"][side]
            for place in [places["spawn"]] + [places["camps"][camp] for camp in CAMPS]:
                x, z = place["at"]
                self.set(place["path"][0], place["path"][1:], [x, 50.0, z, 1.0])

    def set(self, source, path, content):
        put(self.trees.setdefault(source, {}), path, content)

    def item(self, item, new):
        source, *path = item["path"]
        if "pick" in item:
            raw = [None] * (max(item["pick"]) + 1)
            for index, number in zip(item["pick"], new):
                raw[index] = number - item.get("add", 0)
        else:
            raw = new - item.get("add", 0)
        self.set(source, path, raw)

    def fetch(self, url):
        if url in self.files:
            return self.files[url]
        source = next(name for name, body in self.doc["sources"].items() if body["url"] == url)
        return json.dumps(self.trees[source]).encode()

    def check(self) -> tuple:
        lines = []
        return patch_check.run(self.doc, lines.append, self.fetch), "\n".join(lines)


class PatchCheck(unittest.TestCase):
    def setUp(self):
        self.online = Online()

    def item(self, group, name):
        return DOC["groups"][group]["items"][name]

    def test_nothing_changed(self):
        values = sum("path" in item for body in DOC["groups"].values() for item in body["items"].values())
        code, text = self.online.check()
        self.assertEqual(code, 0, text)
        self.assertEqual(text.splitlines()[:6], [
            f"Data file: patch {DOC['patch']}, read on {DOC['date_read']}",
            f"Game files online: {DOC['build']}",
            f"Compared {values} values, 15 positions and the minimap picture",
            "Nothing changed.",
            "",
            "The script cannot read the values below. Compare them with these pages by hand:",
        ])  # fmt: skip
        self.assertNotIn("CHANGED", text)

    def test_changed_values_are_named_with_old_and_new(self):
        self.online.item(self.item("gromp", "health"), 9999)
        self.online.item(self.item("box", "mana"), [1, 2])
        self.online.item(self.item("shaco", "attack_windup"), 0.25)
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn(f"CHANGED  gromp.health: {self.item('gromp', 'health')['value']} is now 9999", text)
        self.assertIn(f"CHANGED  box.mana: {self.item('box', 'mana')['value']} is now [1, 2]", text)
        self.assertIn(f"CHANGED  shaco.attack_windup: {self.item('shaco', 'attack_windup')['value']} is now 0.25", text)
        self.assertEqual(text.count("CHANGED"), 3)

    def test_a_value_that_is_gone_is_reported(self):
        source, *path = self.item("gromp", "armor")["path"]
        self.online.set(source, path, None)
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn("CHANGED  gromp.armor: ", text)
        self.assertIn("is now no longer at its place in the file", text)

    def test_a_new_version_is_reported(self):
        self.online.set("version", ["version"], "17.1.1")
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn(f"CHANGED  game version: {DOC['build']} is now 17.1.1", text)

    def test_a_moved_camp_and_a_new_map_ask_for_new_distances(self):
        place, size, base = DOC["map"]["sides"]["red"]["camps"]["Krugs"], DOC["map"]["size"], DOC["map"]["sides"]["blue"]["spawn"]
        for moved in (place, base):
            self.online.set(moved["path"][0], moved["path"][1:], [1.0, 2.0, 3.0, 1.0])
        self.online.set(size["path"][0], size["path"][1:], [15000.25, 15000.0])
        self.online.files[DOC["sources"]["minimap"]["url"]] = PICTURE + b" of another map"
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn(f"CHANGED  Krugs on the red side: {place['at']} is now [1, 3]", text)
        self.assertIn(f"CHANGED  blue base: {base['at']} is now [1, 3]", text)
        self.assertIn(f"CHANGED  size of the map: {size['at']} is now [15000.2, 15000]", text)
        self.assertIn("the minimap picture is a new one", text)
        self.assertIn("Run the program with --measure-map to renew them.", text)

    def test_a_camp_that_is_gone_is_reported(self):
        place = DOC["map"]["sides"]["blue"]["camps"]["Gromp"]
        self.online.set(place["path"][0], place["path"][1:], None)
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn(f"CHANGED  Gromp on the blue side: {place['at']} is now no longer at its place in the file", text)

    def test_every_value_is_either_read_or_listed_for_a_person(self):
        listed = {name.split(" ")[0] for _, _, names in patch_check.by_hand(DOC) for name in names}
        for group, body in DOC["groups"].items():
            for name, item in body["items"].items():
                with self.subTest(f"{group}.{name}"):
                    ways = ("path" in item) + bool(item.get("assumption")) + (f"{group}.{name}" in listed)
                    self.assertEqual(ways, 2 if "disagreement" in item and "path" in item else 1)
        text = self.online.check()[1]
        for title, url, names in patch_check.by_hand(DOC):
            self.assertIn(f"{title}, {url}\n    {'; '.join(names)}", text)

    def test_a_person_is_sent_to_the_page_that_has_the_value(self):
        """The Jungling page once stood here for the spawn times, but it does not have them."""
        pages = {url: names for _, url, names in patch_check.by_hand(DOC)}
        for url, names in pages.items():
            if any("not used" not in name for name in names):  # a game file is only listed for its disagreement
                self.assertNotEqual(next(s["kind"] for s in DOC["sources"].values() if s["url"] == url), "game file")
        for camp, body in DOC["camps"]["items"].items():
            large = DOC["groups"][body["monsters"][0][0]]["items"]["large"]["sources"][0]  # the page about its monsters
            self.assertEqual(body["sources"][0], large)
            appears = "appear" if camp in ("Wolves", "Raptors", "Krugs") else "appears"
            line = f"when {camp} {appears} ({minutes(body['spawn'])}) and with which monsters"
            self.assertIn(line, pages[DOC["sources"][large]["url"]])
        guide = [
            f"opening.first_box_at = {self.item('opening', 'first_box_at')['value']}",
            f"the fastest route ({minutes(DOC['real_clears'][0]['time'])})",
            f"health of the big raptor after two early boxes ({DOC['guide_check']['value']})",
        ]
        self.assertEqual(pages[DOC["sources"]["guide_skillcapped"]["url"]], guide)
        self.assertIn(f"shaco.body_radius = {self.item('shaco', 'body_radius')['value']}", pages[DOC["sources"]["wiki_shaco"]["url"]])

    def test_an_answer_that_is_no_game_file_is_told_plainly(self):
        """A login page of a hotel, for example, or an empty answer."""
        urls = {name: DOC["sources"][name]["url"] for name in ("version", "shaco", "minimap")}
        for name, answer, words in (
            ("version", b"<html>Please log in</html>", "the answer is not a game file"),
            ("version", b"", "the answer is not a game file"),
            ("version", b"\xff\xfe", "the answer is not a game file"),
            ("version", b"[1, 2]", "the answer names no game version"),
            ("version", b'{"build": 1}', "the answer names no game version"),
            ("shaco", b"<html>Please log in</html>", "the answer is not a game file"),
            ("minimap", b"<html>Please log in</html>", "the answer is no PNG picture"),
        ):
            online = Online()
            online.files[urls[name]] = answer
            with self.subTest(name, answer=answer), self.assertRaises(patch_check.DownloadError) as caught:
                online.check()
            self.assertEqual(str(caught.exception), f"Could not read {urls[name]}: {words}.")

    def test_a_file_with_another_content_is_a_change(self):
        """This one can be read, but nothing in it is where it was."""
        self.online.files[DOC["sources"]["sru_gromp"]["url"]] = b"[1, 2]"
        code, text = self.online.check()
        self.assertEqual(code, 1)
        self.assertIn("CHANGED  gromp.health: ", text)


class Downloads(unittest.TestCase):
    def answer(self, body: bytes, packed: bool):
        """What `download` gets from a server that sends these bytes."""
        with mock.patch.object(patch_check, "urlopen") as opened:
            answer = opened.return_value.__enter__.return_value
            answer.read.return_value, answer.headers = body, {"Content-Encoding": "gzip"} if packed else {}
            return patch_check.download("https://example.org/file")

    def test_packed_and_plain_answers_are_read(self):
        self.assertEqual(self.answer(b"plain", False), b"plain")
        self.assertEqual(self.answer(gzip.compress(b"packed"), True), b"packed")

    def test_a_damaged_answer_is_an_error_with_the_address(self):
        whole = gzip.compress(bytes(range(256)) * 9)
        for broken in (whole[:-20], whole[:20] + b"\xff" * 30 + whole[50:], b"not packed at all"):
            with self.assertRaisesRegex(patch_check.DownloadError, "^Could not download https://example.org/file: "):
                self.answer(broken, True)

    def test_a_slip_in_an_address_is_the_same_error(self):
        for address in ("https://[example.org/file", "https://", "https://example.org/a file"):
            with self.assertRaisesRegex(patch_check.DownloadError, "^Could not download https://"):
                patch_check.download(address)


class Paths(unittest.TestCase):
    def test_find_follows_names_numbers_and_fields(self):
        document = {"a": [{"name": "x", "v": [1, 2]}, {"name": "y", "v": [3, 4]}]}
        self.assertEqual(patch_check.find(document, ["a", "name=y", "v", 1]), 4)
        for wrong in (["a", "name=z"], ["b"]):
            with self.assertRaises(KeyError):
                patch_check.find(document, wrong)


if __name__ == "__main__":
    unittest.main()
