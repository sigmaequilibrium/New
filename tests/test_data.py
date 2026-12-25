import copy
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shaco_clear import data
from shaco_clear.rules import Rules
from shaco_clear.simulator import simulate

from .support import DOC, RULES, random_setups


class EveryNumberHasASource(unittest.TestCase):
    def entries(self):
        for group, body in DOC["groups"].items():
            for name, item in body["items"].items():
                yield f"{group}.{name}", item, item.get("sources", body.get("sources", []))

    def test_the_file_passes_its_own_check(self):
        self.assertEqual(data.check(DOC), [])

    def test_patch_and_date_are_named(self):
        self.assertRegex(DOC["patch"], r"^\d+\.\d+$")
        self.assertTrue(DOC["build"].startswith(DOC["patch"]))
        self.assertRegex(DOC["date_read"], r"^20\d\d-\d\d-\d\d$")

    def test_each_value_is_a_choice_or_has_a_source(self):
        for name, item, sources in self.entries():
            with self.subTest(name):
                self.assertTrue(item["unit"])
                if item.get("assumption"):
                    self.assertTrue(item["title"] and item["why"])
                else:
                    self.assertTrue(sources)
                    self.assertTrue(all(source in DOC["sources"] for source in sources))

    def test_values_read_from_a_file_say_where(self):
        with_path = [(name, item) for name, item, _ in self.entries() if "path" in item]
        self.assertGreater(len(with_path), 100)
        for name, item in with_path:
            with self.subTest(name):
                self.assertEqual(DOC["sources"][item["path"][0]]["kind"], "game file")

    def test_disagreements_keep_both_values_and_the_reason(self):
        found = data.disagreements(DOC)
        expected = [name for name, item, _ in self.entries() if "disagreement" in item]
        self.assertEqual([f"{group}.{name}" for group, name, _ in found], expected)
        for group, name, item in found:
            with self.subTest(f"{group}.{name}"):
                self.assertNotEqual(item["disagreement"]["other"], item["value"])
                self.assertIn(item["disagreement"]["source"], DOC["sources"])
                self.assertTrue(item["disagreement"]["why"])

    def test_every_source_is_used(self):
        used = {name for name, source in DOC["sources"].items() if source.get("for")}
        for _, item, sources in self.entries():
            used |= {*sources, *item.get("path", [])[:1], item.get("disagreement", {}).get("source")}
        used |= {*DOC["map"]["sources"], DOC["guide_check"]["source"]}
        used |= {source for camp in DOC["camps"]["items"].values() for source in camp["sources"]}
        self.assertEqual(set(DOC["sources"]) - used, set(), "nothing names these sources any more")

    def test_a_value_that_the_simulator_does_not_read_says_what_it_is_for(self):
        read, entry = set(), data.entry
        with mock.patch.object(data, "entry", lambda doc, group, item: read.add(f"{group}.{item}") or entry(doc, group, item)):
            Rules(DOC)
        read.add("deceive.blink_range")  # needed when the walks are measured
        idle = [(name, item) for name, item, _ in self.entries() if name not in read]
        self.assertLess(len(idle), 10)
        for name, item in idle:
            with self.subTest(name):
                self.assertTrue(item.get("assumption") or item["note"].startswith("Not used by itself: "))

    def test_the_choices_fit_the_facts(self):
        def value(group, name):
            return data.value(DOC, group, name)

        shots = int(value("box", "active_time") / value("box", "shot_interval") + 1e-9)
        self.assertEqual(value("model", "shots"), shots, "model.shots does not fit the active time of a box and the pause between two shots")
        price = value("build", "companion_gold") + value("build", "potion_gold")
        self.assertLessEqual(price, value("build", "start_gold"), "the companion and the potion cost more than the start gold")
        self.assertLess(max(RULES.reach.values()), value("smite", "range"), "Smite does not reach the camps")

    def test_links_are_https_and_different(self):
        links = [source["url"] for source in DOC["sources"].values()]
        self.assertTrue(all(link.startswith("https://") for link in links))
        self.assertEqual(len(links), len(set(links)))


class NothingFallsBackToADefault(unittest.TestCase):
    def test_a_missing_distance_is_an_error(self):
        doc = copy.deepcopy(DOC)
        del doc["map"]["sides"]["blue"]["legs"]["Gromp - Wolves"]
        with self.assertRaisesRegex(data.DataError, "no walking distance from Wolves to Gromp on the blue side"):
            data.leg(doc, "blue", "Wolves", "Gromp")
        with self.assertRaises(data.DataError):
            Rules(doc)
        self.assertTrue(any("Gromp" in problem for problem in data.check(doc)))

    def test_a_missing_way_from_the_base_is_an_error(self):
        doc = copy.deepcopy(DOC)
        del doc["map"]["sides"]["red"]["from_base"]["Krugs"]
        with self.assertRaisesRegex(data.DataError, "red base to Krugs"):
            Rules(doc)

    def test_no_value_can_be_missing(self):
        for group, body in DOC["groups"].items():
            for name in body["items"]:
                items = {other: item for other, item in body["items"].items() if other != name}
                for left, words in ((items, "no entry"), (items | {name: {"unit": "s", "value": None}}, "no value for")):
                    with self.subTest(f"{group}.{name}"), self.assertRaisesRegex(data.DataError, f"{words} {group}.{name}"):
                        data.value({"groups": {group: {"items": left}}}, group, name)

    def test_each_problem_is_named_once(self):
        def fear(doc):
            return doc["groups"]["box"]["items"]["fear"]

        def camp(doc, name="Wolves"):
            return doc["camps"]["items"][name]

        def red(doc):
            return doc["map"]["sides"]["red"]

        for problem, damage in (
            ("the key sources is missing", lambda doc: doc.pop("sources")),
            ("the key patch needs a text", lambda doc: doc.update(patch=16.24)),
            ("source wiki_shaco needs a title and an https link", lambda doc: doc["sources"]["wiki_shaco"].update(url="http://a")),
            ("source wiki_shaco has no known kind", lambda doc: doc["sources"]["wiki_shaco"].update(kind="rumour")),
            ("group box needs a title and items", lambda doc: doc["groups"]["box"].pop("title")),
            ("group box names an unknown source nobody", lambda doc: doc["groups"]["box"]["sources"].append("nobody")),
            ("box.fear needs a value and a unit", lambda doc: fear(doc).update(value=None)),
            ("box.fear needs a value and a unit", lambda doc: fear(doc).pop("unit")),
            ("box.fear needs a usable number, not -1", lambda doc: fear(doc).update(value=-1)),
            ("box.fear names an unknown source nobody", lambda doc: fear(doc).update(sources=["nobody"])),
            ("box.fear has no source and is not marked as an assumption", lambda doc: self.without_sources(doc["groups"]["box"])),
            ("box.fear has a path that does not start at a game file", lambda doc: fear(doc).update(path=["wiki_shaco", "fear"])),
            (
                "box.fear has a disagreement without a title, its source and a reason",
                lambda doc: fear(doc).update(title="Fear", disagreement={"source": "wiki_shaco", "other": 2.2}),
            ),
            (
                "box.fear has a disagreement that needs the other value as a number or in words",
                lambda doc: fear(doc).update(title="Fear", disagreement={"source": "wiki_shaco", "other": "2.2", "why": "Why"}),
            ),
            (
                "model.shots is an assumption without a title and a reason",
                lambda doc: doc["groups"]["model"]["items"]["shots"].pop("why"),
            ),
            (f"the camps must be exactly {', '.join(data.CAMPS)}", lambda doc: doc["camps"]["items"].pop("Gromp")),
            ("Wolves needs a number as its spawn time", lambda doc: camp(doc).update(spawn="55")),
            ("Wolves needs a number as its spawn time", lambda doc: camp(doc).pop("spawn")),
            ("Wolves holds an unknown monster wolf", lambda doc: camp(doc)["monsters"][1].__setitem__(0, "wolf")),
            ("Wolves needs a whole number of murk_wolf, not 1.5", lambda doc: camp(doc)["monsters"][1].__setitem__(1, 1.5)),
            ("Wolves needs a source for its spawn time and its monsters", lambda doc: camp(doc).pop("sources")),
            ("Wolves names an unknown source nobody", lambda doc: camp(doc)["sources"].append("nobody")),
            ("the map needs its size, the size of a pixel, a blue side and a red side", lambda doc: doc["map"].pop("pixel")),
            ("the size of the map and of a pixel need usable numbers", lambda doc: doc["map"].update(pixel="29")),
            ("the red base needs two usable numbers as its position", lambda doc: red(doc)["spawn"].update(at=[1])),
            ("Gromp has no position or no way from the base on the red side", lambda doc: red(doc)["camps"].pop("Gromp")),
            (
                "Gromp needs usable numbers for its position and its way from the base on the red side",
                lambda doc: red(doc)["from_base"]["Gromp"].update(walk="9000"),
            ),
            (
                "game data has no walking distance from Gromp to Krugs on the red side",
                lambda doc: red(doc)["legs"].pop("Gromp - Krugs"),
            ),
            (
                "Gromp to Krugs on the red side needs usable numbers for its walk",
                lambda doc: red(doc)["legs"]["Gromp - Krugs"].update(hop=[1, None]),
            ),
            (
                "Gromp to Krugs on the red side needs usable numbers for its walk",
                lambda doc: red(doc)["legs"]["Gromp - Krugs"].update(walk="9000"),
            ),
            (
                "Gromp to Krugs on the red side is shorter than a straight line",
                lambda doc: red(doc)["legs"]["Gromp - Krugs"].update(walk=100),
            ),
            ("the real clears must be exactly two: the fastest and the average one", lambda doc: doc["real_clears"].pop()),
            ("a real clear time has no source", lambda doc: doc["real_clears"][0].update(source="nobody")),
            (
                "a real clear needs a time in seconds, a site, a patch, what it is and a note",
                lambda doc: doc["real_clears"][0].update(time="2:40"),
            ),
            ("the guide check needs a source and a usable number", lambda doc: doc["guide_check"].update(value="600")),
            (
                "the opening of the guide needs two different camps and a camp for Smite",
                lambda doc: doc["guide_check"]["opening"].update(second=doc["guide_check"]["opening"]["first"]),
            ),
            (
                "the opening of the guide needs two numbers of early boxes, each from 0 to 2",
                lambda doc: doc["guide_check"]["opening"].update(early=[3, 0]),
            ),
        ):
            doc = copy.deepcopy(DOC)
            damage(doc)
            with self.subTest(problem):
                self.assertEqual(data.check(doc), [problem])

    @staticmethod
    def without_sources(group):
        """Every other entry keeps its source."""
        for name, item in group["items"].items():
            if name != "fear" and not item.get("assumption"):
                item.setdefault("sources", group["sources"])
        group["items"]["fear"].pop("sources", None)
        del group["sources"]

    def test_a_damaged_structure_is_told_plainly(self):
        for damage in (
            lambda doc: doc["camps"]["items"]["Wolves"].update(monsters=5),
            lambda doc: doc["groups"].update(box=7),
            lambda doc: doc["guide_check"].pop("opening"),
        ):
            doc = copy.deepcopy(DOC)
            damage(doc)
            (problem,) = data.check(doc)
            self.assertIn("its structure is damaged: ", problem)
        for doc in ([], None, "data", {"groups": {}}):
            self.assertGreater(len(data.check(doc)), 5)


class SlipsOfThePen(unittest.TestCase):
    """What can go wrong when a person types in the values of a new patch."""

    TEXT = data.DATA_FILE.read_text(encoding="utf-8")

    def load(self, content: bytes):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "data.json")
            path.write_bytes(content)
            return data.load(path)

    def message(self, content: bytes) -> str:
        with self.assertRaises(data.DataError) as caught:
            self.load(content)
        return str(caught.exception)

    def changed(self, old: str, new: str) -> bytes:
        self.assertEqual(self.TEXT.count(old), 1, old)
        return self.TEXT.replace(old, new).encode()

    def test_a_slip_in_the_grammar_names_its_line(self):
        gromp = re.search(r'"Gromp": \{"spawn": [\d.]+, ', self.TEXT).group()
        line = self.TEXT[: self.TEXT.index(gromp)].count("\n") + 1
        for wrong in ('"Gromp": {"spawn": 67,5, ', '"Gromp": {"spawn": 67.0 ', '"Gromp": {spawn: 67.0, '):
            with self.subTest(wrong):
                self.assertIn(f"data.json, line {line}: ", self.message(self.changed(gromp, wrong)))
        # A comma that is missing at the end of a line is only noticed on the next one.
        start = self.TEXT.index(gromp)
        content = self.TEXT[: self.TEXT.rindex(",", 0, start)] + self.TEXT[self.TEXT.rindex(",", 0, start) + 1 :]
        message = self.message(content.encode())
        self.assertIn(f"data.json, line {line}: ", message)
        self.assertIn("Perhaps a comma is missing at the end of the line before.", message)

    def test_a_file_that_is_no_json_text_is_told_plainly(self):
        self.assertIn("is not saved as UTF-8", self.message(self.TEXT.encode("utf-16")))
        self.assertIn("line 1: ", self.message(b""))
        with self.assertRaisesRegex(data.DataError, "cannot be read"):
            data.load("/nowhere/at/all.json")

    def test_the_mark_that_some_editors_put_at_the_start_does_no_harm(self):
        self.assertEqual(self.load(b"\xef\xbb\xbf" + self.TEXT.encode()), DOC)

    def test_a_value_of_the_wrong_kind_is_named(self):
        for name, wrong, words in (
            ("shaco.health", "630", 'a usable number, not "630"'),
            ("shaco.health", [630], "a usable number, not [630]"),
            ("shaco.health", True, "a usable number, not true"),
            ("shaco.health", 0, "a number above zero, not 0"),
            ("shaco.mana", 0, "a number above zero, not 0"),
            ("shaco.health", float("nan"), "a usable number, not NaN"),
            ("box.mana", 60, "a list of 2 usable numbers, not 60"),
            ("box.mana", [60], "a list of 2 usable numbers, not [60]"),
            ("box.mana", [60, "55"], 'a list of 2 usable numbers, not [60, "55"]'),
            ("model.shots", 9.5, "a whole number, not 9.5"),
            ("gromp.damage_type", "magical", '"physical" or "magic", not "magical"'),
            ("gromp.large", 1, "true or false, not 1"),
            ("model.backstab_when", "", 'a text, not ""'),
        ):
            with self.subTest(name, wrong=wrong):
                self.assertIn(f"{name} needs {words}", data.check(data.with_changes(DOC, {name: wrong})))

    def test_a_zero_is_refused_or_can_be_played(self):
        setups = random_setups(2)
        for group, body in DOC["groups"].items():
            for name, item in body["items"].items():
                right = item["value"]
                if isinstance(right, (bool, str)):
                    continue
                doc = data.with_changes(DOC, {f"{group}.{name}": [0] * len(right) if isinstance(right, list) else 0})
                if data.check(doc):
                    continue
                with self.subTest(f"{group}.{name}"):
                    try:
                        game = Rules(doc)
                    except data.DataError:  # it says plainly what is wrong
                        continue
                    for setup in setups:
                        simulate(setup, game)

    def test_no_wrong_kind_of_value_slips_through(self):
        doc = copy.deepcopy(DOC)
        for group, body in doc["groups"].items():
            for name, item in body["items"].items():
                right = item["value"]
                kind = (int, float) if type(right) in (int, float) else type(right)
                for item["value"] in ("5", True, 5, 2.5, [1], {}):
                    if not isinstance(item["value"], kind) or (item["value"] is True and kind != bool):
                        with self.subTest(f"{group}.{name}", wrong=item["value"]):
                            self.assertTrue(data.check(doc))
                item["value"] = right
        self.assertEqual(data.check(doc), [])

    def test_a_file_with_problems_is_refused_with_all_of_them(self):
        doc = data.with_changes(DOC, {"box.fear": -2, "gromp.health": None})
        message = self.message(json.dumps(doc).encode())
        self.assertRegex(message, r"^.+data\.json is not usable:\n")
        for problem in ("box.fear needs a usable number, not -2", "gromp.health needs a value and a unit"):
            self.assertIn(f"\n  {problem}", message)

    def test_more_experience_than_the_data_have_levels_for_is_an_error(self):
        steps = data.value(DOC, "experience", "for_level")
        with self.assertRaisesRegex(data.DataError, "enough for level 5"):
            Rules(data.with_changes(DOC, {"experience.for_level": [step / 2 for step in steps]}))


class TheMap(unittest.TestCase):
    def test_every_walk_is_at_least_a_straight_line(self):
        for side in data.SIDES:
            places = DOC["map"]["sides"][side]["camps"]
            for start in data.CAMPS:
                for end in data.CAMPS:
                    if start != end:
                        (x1, y1), (x2, y2) = places[start]["at"], places[end]["at"]
                        straight = ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5
                        self.assertGreaterEqual(data.leg(DOC, side, start, end)["walk"] + 1, straight)

    def test_the_way_back_is_as_long(self):
        there, back = (data.leg(DOC, "blue", *pair) for pair in (("Raptors", "Wolves"), ("Wolves", "Raptors")))
        self.assertEqual(there["walk"], back["walk"])
        self.assertEqual(there["route"], back["route"][::-1])
        self.assertEqual(there["hop"], back["hop"][::-1])

    def test_routes_start_and_end_at_the_camps(self):
        for side in data.SIDES:
            places = DOC["map"]["sides"][side]["camps"]
            route = data.leg(DOC, side, "Krugs", "Raptors")["route"]
            for point, camp in ((route[0], "Krugs"), (route[-1], "Raptors")):
                self.assertLess(max(abs(a - b) for a, b in zip(point, places[camp]["at"])), 60)


class TheFile(unittest.TestCase):
    def test_it_is_plain_json_without_private_paths(self):
        text = data.DATA_FILE.read_text(encoding="utf-8")
        json.loads(text)
        self.assertIsNone(re.search(r"/home/|/tmp/|[\w.]+@[\w.]+\.\w+", text))


if __name__ == "__main__":
    unittest.main()
