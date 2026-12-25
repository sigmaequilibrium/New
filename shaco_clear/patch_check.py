"""Reads the game files again and says what changed since game_data.json was written.

It only reports and never edits the data. Some values come from the wiki or a guide. The script does
not read those pages. It lists the values with a link, so that a person can check them.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import zlib
from http.client import HTTPException
from urllib.request import Request, urlopen

from .data import CAMPS, SIDES
from .wording import PLURAL, minutes

PNG = b"\x89PNG\r\n\x1a\n"  # every PNG picture starts like this


class DownloadError(Exception):
    """A game file did not arrive, or something else came in its place."""


def download(url: str) -> bytes:
    try:
        request = Request(url, headers={"User-Agent": "patch-check", "Accept-Encoding": "gzip"})
        with urlopen(request, timeout=60) as answer:
            body = answer.read()
            return gzip.decompress(body) if answer.headers.get("Content-Encoding") == "gzip" else body
    except (OSError, EOFError, ValueError, HTTPException, zlib.error) as error:
        raise DownloadError(f"Could not download {url}: {error}") from error


def run(doc: dict, say=print, fetch=download) -> int:
    """Compare every value that has a path. The result is 0 if nothing changed and 1 if something did."""
    files = Files(doc["sources"], fetch)
    changed = []
    version = files.version()
    if version != doc["build"]:
        changed.append(f"game version: {doc['build']} is now {version}")

    values = [
        (f"{group}.{name}", item)
        for group, body in doc["groups"].items()
        for name, item in body["items"].items()
        if "path" in item
    ]
    for name, item in values:
        now = _read(files, item)
        if now != item["value"]:
            changed.append(f"{name}: {item['value']} is now {now if now is not None else 'no longer at its place in the file'}")

    places = [("size of the map", doc["map"]["size"])]
    places += [(f"{side} base", doc["map"]["sides"][side]["spawn"]) for side in SIDES]
    places += [(f"{camp} on the {side} side", doc["map"]["sides"][side]["camps"][camp]) for side in SIDES for camp in CAMPS]
    moved = []
    for name, place in places:
        now = position(files, place)
        if now != place["at"]:
            moved.append(f"{name}: {place['at']} is now {now or 'no longer at its place in the file'}")
    if hashlib.sha256(files.minimap()).hexdigest() != doc["sources"]["minimap"]["sha256"]:
        moved.append("the minimap picture is a new one, so its walls may have changed")

    say(f"Data file: patch {doc['patch']}, read on {doc['date_read']}")
    say(f"Game files online: {version}")
    say(f"Compared {len(values)} values, {len(places)} positions and the minimap picture")
    for line in changed + moved:
        say(f"  CHANGED  {line}")
    if moved:
        say("The walks in the data file were measured on the old map. Run the program with --measure-map to renew them.")
    if not changed and not moved:
        say("Nothing changed.")
    say("")
    say("The script cannot read the values below. Compare them with these pages by hand:")
    for title, url, names in by_hand(doc):
        say(f"  {title}, {url}")
        say(f"    {'; '.join(names)}")
    return 1 if changed or moved else 0


def by_hand(doc: dict) -> list:
    """(title, link, items) for every page that the data file quotes for something without a path."""
    sources, pages = doc["sources"], {}

    def tell(names: list, what: str) -> None:
        """A page that a person can read comes before a game file."""
        page = next((name for name in names if sources[name]["kind"] != "game file"), names[0])
        pages.setdefault(page, []).append(what)

    for group, body in doc["groups"].items():
        for name, item in body["items"].items():
            if "path" not in item and not item.get("assumption"):
                tell(item.get("sources", body.get("sources")), f"{group}.{name} = {json.dumps(item['value'])}")
            if "disagreement" in item:
                other = item["disagreement"]
                tell([other["source"]], f"{group}.{name} (says {other['other']}, not used)")
    for camp, body in doc["camps"]["items"].items():
        tell(body["sources"], f"when {camp} {'appear' if camp in PLURAL else 'appears'} ({minutes(body['spawn'])}) and with which monsters")
    fastest, guide = doc["real_clears"][0], doc["guide_check"]
    tell([fastest["source"]], f"{fastest['what']} ({minutes(fastest['time'])})")
    tell([guide["source"]], f"{guide['what'][0].lower() + guide['what'][1:]} ({guide['value']:g})")
    return [(sources[page]["title"], sources[page]["url"], names) for page, names in pages.items()]


class Files:
    """The game files, each downloaded once."""

    def __init__(self, sources: dict, fetch):
        self.sources, self.fetch = sources, fetch
        self.loaded: dict = {}

    def get(self, source: str):
        if source not in self.loaded:
            url = self.sources[source]["url"]
            try:
                self.loaded[source] = json.loads(self.fetch(url))
            except ValueError:
                raise DownloadError(f"Could not read {url}: the answer is not a game file.") from None
        return self.loaded[source]

    def version(self) -> str:
        about = self.get("version")
        if not isinstance(about, dict) or not isinstance(about.get("version"), str):
            raise DownloadError(f"Could not read {self.sources['version']['url']}: the answer names no game version.")
        return about["version"]

    def minimap(self) -> bytes:
        url = self.sources["minimap"]["url"]
        picture = self.fetch(url)
        if not picture.startswith(PNG):
            raise DownloadError(f"Could not read {url}: the answer is no PNG picture.")
        return picture


def find(document, path: list):
    """Follow a path into a game file. A step like "name=ArmTime" takes the list entry with that name."""
    for step in path:
        if isinstance(document, list) and isinstance(step, str):
            field, _, wanted = step.partition("=")
            matches = [item for item in document if isinstance(item, dict) and item.get(field) == wanted]
            if not matches:
                raise KeyError(step)
            document = matches[0]
        else:
            document = document[step]
    return document


def _read(files: Files, item: dict):
    """The value as the data file stores it: the picked numbers, shifted and with six digits. None if it is gone."""
    source, *path = item["path"]
    try:
        raw = find(files.get(source), path)
        numbers = [raw[index] for index in item["pick"]] if "pick" in item else [raw]
        numbers = [float(f"{number + item.get('add', 0):.6g}") for number in numbers]
    except (KeyError, IndexError, TypeError):
        return None
    return [_plain(number) for number in numbers] if "pick" in item else _plain(numbers[0])


def position(files: Files, place: dict):
    """Left to right and bottom to top, or None if the place is gone. Camps also have a height between the two."""
    source, *path = place["path"]
    try:
        found = find(files.get(source), path)
        return [_plain(round(found[0], 1)), _plain(round(found[1 if len(found) == 2 else 2], 1))]
    except (KeyError, IndexError, TypeError):
        return None


def _plain(number: float):
    return int(number) if number == int(number) else number
