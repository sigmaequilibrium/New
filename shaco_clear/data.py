"""Loads game_data.json and checks it.

A missing number is always an error. Nothing in this package falls back to a default value.
"""
from __future__ import annotations

import copy
import json
import math
from itertools import combinations
from pathlib import Path

CAMPS = ("Blue Buff", "Gromp", "Wolves", "Raptors", "Red Buff", "Krugs")
SIDES = ("blue", "red")
DATA_FILE = Path(__file__).with_name("game_data.json")
COUNTS = ("number", "charges", "hits", "instances", "Mini Krugs", "level")  # units that have no fractions
NEVER_ZERO = {"health", "attack_speed", "move_speed", "missile_speed", "hit_interval", "recharge", "potion_time", "mana_regen_seconds"}
NEVER_ZERO.add("shaco.mana")  # a spell may cost no mana, but he needs some


class DataError(ValueError):
    """The data file lacks something or contradicts itself."""


def load(path=DATA_FILE) -> dict:
    """Read the data file and refuse to go on if anything in it is missing or wrong."""
    try:
        doc = json.loads(Path(path).read_bytes().decode("utf-8-sig"))  # some editors put a mark at the start
    except OSError as error:
        raise DataError(f"The game data cannot be read: {error}") from None
    except UnicodeDecodeError:
        raise DataError(f"{path} is not saved as UTF-8.") from None
    except json.JSONDecodeError as error:
        raise DataError(
            f"{path}, line {error.lineno}: {error.msg}.\n"
            "Perhaps a comma is missing at the end of the line before. A number needs a point: 2.5 and not 2,5."
        ) from None
    problems = check(doc)
    if problems:
        raise DataError(f"{path} is not usable:\n  " + "\n  ".join(problems))
    return doc


def save(doc: dict, path=DATA_FILE) -> None:
    """Write the data file so that a person can still read and edit it: one line for each entry."""
    Path(path).write_text(_text(doc) + "\n", encoding="utf-8", newline="\n")


def _text(part, indent: str = "") -> str:
    deeper = indent + "  "
    if isinstance(part, dict) and any(isinstance(inside, dict) for inside in part.values()):
        if not {"value", "at"} & set(part):
            lines = [f"{deeper}{json.dumps(name)}: {_text(inside, deeper)}" for name, inside in part.items()]
            return "{\n" + ",\n".join(lines) + f"\n{indent}}}"
    if isinstance(part, list) and part and isinstance(part[0], dict):
        return "[\n" + ",\n".join(deeper + _text(inside, deeper) for inside in part) + f"\n{indent}]"
    return json.dumps(part, ensure_ascii=False)


def entry(doc: dict, group: str, item: str) -> dict:
    try:
        return doc["groups"][group]["items"][item]
    except KeyError:
        raise DataError(f"game data has no entry {group}.{item}") from None


def value(doc: dict, group: str, item: str):
    """One number (or list, or yes and no) from the data file."""
    found = entry(doc, group, item)
    if found.get("value") is None:
        raise DataError(f"game data has no value for {group}.{item}")
    return found["value"]


def with_changes(doc: dict, changes: dict) -> dict:
    """A copy of the data with some values replaced, for example {"box.fear": 2.2}."""
    changed = copy.deepcopy(doc)
    for name, new in changes.items():
        group, _, item = name.partition(".")
        entry(changed, group, item)["value"] = new
    return changed


def leg(doc: dict, side: str, start: str, end: str) -> dict:
    """The measured way between two camps, turned round when it is stored the other way."""
    legs = doc["map"]["sides"][side]["legs"]
    if f"{start} - {end}" in legs:
        return legs[f"{start} - {end}"]
    if f"{end} - {start}" in legs:
        back = legs[f"{end} - {start}"]
        return {
            "walk": back["walk"],
            "route": back["route"][::-1],
            "hop": back["hop"][::-1],
            "hop_route": [part[::-1] for part in back["hop_route"][::-1]],
        }
    raise DataError(f"game data has no walking distance from {start} to {end} on the {side} side")


def from_base(doc: dict, side: str, camp: str) -> dict:
    try:
        return doc["map"]["sides"][side]["from_base"][camp]
    except KeyError:
        raise DataError(f"game data has no walking distance from the {side} base to {camp}") from None


def assumptions(doc: dict) -> list:
    """Every entry that is our choice and not a fact, as (group, item, entry)."""
    return [
        (group, name, item)
        for group, body in doc["groups"].items()
        for name, item in body["items"].items()
        if item.get("assumption")
    ]


def disagreements(doc: dict) -> list:
    """Every value on which two sources differ, as (group, item, entry)."""
    return [
        (group, name, item)
        for group, body in doc["groups"].items()
        for name, item in body["items"].items()
        if "disagreement" in item
    ]


def check(doc) -> list:
    """All problems found in the data, as short sentences. An empty list means it is sound."""
    keys = ("patch", "patch_notes_name", "build", "date_read", "sources", "groups", "camps", "map", "real_clears", "guide_check")
    if not isinstance(doc, dict) or not set(keys) <= set(doc):
        return [f"the key {key} is missing" for key in keys if not isinstance(doc, dict) or key not in doc]
    try:
        return _problems(doc)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:  # not even the structure is right
        return [f"its structure is damaged: {type(error).__name__} {error}"]


def _problems(doc: dict) -> list:
    problems = [
        f"the key {key} needs a text" for key in ("patch", "patch_notes_name", "build", "date_read") if not _is_text(doc[key])
    ]
    sources = doc["sources"]
    for name, source in sources.items():
        if not _is_text(source.get("title")) or not str(source.get("url", "")).startswith("https://"):
            problems.append(f"source {name} needs a title and an https link")
        if source.get("kind") not in ("game file", "wiki", "guide"):
            problems.append(f"source {name} has no known kind")
    for group, body in doc["groups"].items():
        problems += _check_group(group, body, sources)
    return problems + _check_camps(doc) + _check_map(doc) + _check_guide(doc)


def _is_text(given) -> bool:
    return isinstance(given, str) and bool(given.strip())


def _is_number(given) -> bool:
    """True for a number that is not negative. Python also counts true and false as numbers, but here they are none."""
    return isinstance(given, (int, float)) and not isinstance(given, bool) and math.isfinite(given) and given >= 0


def _are_numbers(given, many: int) -> bool:
    return isinstance(given, list) and len(given) == many and all(map(_is_number, given))


def _are_points(given) -> bool:
    return isinstance(given, list) and bool(given) and all(_are_numbers(point, 2) for point in given)


def _needed(label: str, item: dict) -> str:
    """The kind of value that an entry needs and does not have, or nothing if all is well. The unit says what it is."""
    given, unit = item["value"], item["unit"]
    if unit == "yes or no":
        return "" if isinstance(given, bool) else "true or false"
    if unit == "kind":
        return "" if given in ("physical", "magic") else '"physical" or "magic"'
    if unit == "rule":
        return "" if _is_text(given) else "a text"
    many = len(item["pick"]) if "pick" in item else 5 if unit.endswith("levels 1 to 5") else 0
    if many:
        return "" if _are_numbers(given, many) else f"a list of {many} usable numbers"
    if not _is_number(given):
        return "a usable number"
    if unit in COUNTS and given != int(given):
        return "a whole number"
    return "a number above zero" if not given and NEVER_ZERO & {label, label.partition(".")[2]} else ""


def _check_group(group: str, body: dict, sources: dict) -> list:
    problems = []
    if not body.get("title") or not body.get("items"):
        return [f"group {group} needs a title and items"]
    for name in body.get("sources", []):
        if name not in sources:
            problems.append(f"group {group} names an unknown source {name}")
    for name, item in body["items"].items():
        label = f"{group}.{name}"
        if item.get("value") is None or not _is_text(item.get("unit")):
            problems.append(f"{label} needs a value and a unit")
            continue
        needed = _needed(label, item)
        if needed:
            problems.append(f"{label} needs {needed}, not {json.dumps(item['value'], ensure_ascii=False)}")
        if item.get("assumption"):
            if not _is_text(item.get("why")) or not _is_text(item.get("title")):
                problems.append(f"{label} is an assumption without a title and a reason")
        elif not item.get("sources", body.get("sources")):
            problems.append(f"{label} has no source and is not marked as an assumption")
        for source in item.get("sources", []):
            if source not in sources:
                problems.append(f"{label} names an unknown source {source}")
        if "path" in item and sources.get(item["path"][0], {}).get("kind") != "game file":
            problems.append(f"{label} has a path that does not start at a game file")
        if "disagreement" in item:
            other = item["disagreement"]
            if other.get("source") not in sources or not _is_text(other.get("why")) or not _is_text(item.get("title")):
                problems.append(f"{label} has a disagreement without a title, its source and a reason")
            if not _is_number(other.get("other")) and (not _is_text(other.get("other")) or _is_quoted(other["other"])):
                problems.append(f"{label} has a disagreement that needs the other value as a number or in words")
    return problems


def _is_quoted(words: str) -> bool:
    """True for a number that somebody put in quotes."""
    try:
        return math.isfinite(float(words.replace(",", ".")))
    except ValueError:
        return False


def _check_camps(doc: dict) -> list:
    problems = []
    camps = doc["camps"]["items"]
    if set(camps) != set(CAMPS):
        problems.append("the camps must be exactly " + ", ".join(CAMPS))
    for camp, body in camps.items():
        if not _is_number(body.get("spawn")):
            problems.append(f"{camp} needs a number as its spawn time")
        for kind, many in body["monsters"]:
            if kind not in doc["groups"]:
                problems.append(f"{camp} holds an unknown monster {kind}")
            if many not in range(1, 10):
                problems.append(f"{camp} needs a whole number of {kind}, not {json.dumps(many)}")
        if not body.get("sources"):
            problems.append(f"{camp} needs a source for its spawn time and its monsters")
        for source in body.get("sources", []):
            if source not in doc["sources"]:
                problems.append(f"{camp} names an unknown source {source}")
    return problems


def _check_map(doc: dict) -> list:
    problems = []
    if set(doc["map"]["sides"]) != set(SIDES) or not {"size", "pixel"} <= set(doc["map"]):
        return ["the map needs its size, the size of a pixel, a blue side and a red side"]
    if not _are_numbers(doc["map"]["size"]["at"], 2) or not _is_number(doc["map"]["pixel"]):
        return ["the size of the map and of a pixel need usable numbers"]
    for side in SIDES:
        body = doc["map"]["sides"][side]
        if not _are_numbers(body["spawn"]["at"], 2):
            return [f"the {side} base needs two usable numbers as its position"]
        for camp in CAMPS:
            if camp not in body["camps"] or camp not in body["from_base"]:
                return [f"{camp} has no position or no way from the base on the {side} side"]
            way = body["from_base"][camp]
            if not _are_numbers(body["camps"][camp]["at"], 2) or not _is_number(way["walk"]) or not _are_points(way["route"]):
                return [f"{camp} needs usable numbers for its position and its way from the base on the {side} side"]
        for start, end in combinations(CAMPS, 2):
            try:
                way = leg(doc, side, start, end)
            except DataError as error:
                problems.append(str(error))
                continue
            routes = _are_points(way["route"]) and len(way["hop_route"]) == 2 and all(map(_are_points, way["hop_route"]))
            if not routes or not _is_number(way["walk"]) or not _are_numbers(way["hop"], 2):
                problems.append(f"{start} to {end} on the {side} side needs usable numbers for its walk")
                continue
            straight = math.dist(body["camps"][start]["at"], body["camps"][end]["at"])
            if way["walk"] < straight - 1:
                problems.append(f"{start} to {end} on the {side} side is shorter than a straight line")
    return problems


def _check_guide(doc: dict) -> list:
    """The numbers from real play: two published times and what the guide says about its own opening."""
    problems = []
    if len(doc["real_clears"]) != 2:
        problems.append("the real clears must be exactly two: the fastest and the average one")
    for clear in doc["real_clears"]:
        if clear.get("source") not in doc["sources"]:
            problems.append("a real clear time has no source")
        if not _is_number(clear.get("time")) or not all(_is_text(clear.get(name)) for name in ("site", "patch", "what", "note")):
            problems.append("a real clear needs a time in seconds, a site, a patch, what it is and a note")
    guide = doc["guide_check"]
    opening = guide["opening"]
    if guide.get("source") not in doc["sources"] or not _is_number(guide.get("value")):
        problems.append("the guide check needs a source and a usable number")
    if opening["first"] == opening["second"] or not {opening["first"], opening["second"], opening["smite"]} <= set(CAMPS):
        problems.append("the opening of the guide needs two different camps and a camp for Smite")
    if not _are_numbers(opening["early"], 2) or not set(opening["early"]) <= {0, 1, 2}:
        problems.append("the opening of the guide needs two numbers of early boxes, each from 0 to 2")
    return problems
