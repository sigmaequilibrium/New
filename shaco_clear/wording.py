"""Turns times, setups and played clears into plain words. The charts and both reports use the same ones."""
from __future__ import annotations

from .data import CAMPS
from .simulator import Result, Setup

PLURAL = ("Wolves", "Raptors", "Krugs")
SKILL_NAMES = {"Q": "Deceive (Q)", "W": "Jack in the Box (W)", "E": "Two-Shiv Poison (E)"}


def clock(seconds: float) -> str:
    """A time on the game clock, for example 2:34.0."""
    tenths = round(seconds * 10)
    return f"{tenths // 600}:{tenths // 10 % 60:02d}.{tenths % 10}"


def minutes(seconds: float) -> str:
    """A time without tenths, for example 2:40."""
    return f"{round(seconds) // 60}:{round(seconds) % 60:02d}"


def apart(seconds: float) -> str:
    """A difference with its sign, for example +1.4 s."""
    tenths = round(seconds * 10)
    return f"{'+' if tenths > 0 else '−' if tenths < 0 else ''}{abs(tenths) // 10}.{abs(tenths) % 10} s"


def listed(words) -> str:
    """a, b and c"""
    words = list(words)
    return " and ".join([", ".join(words[:-1])] * (len(words) > 1) + words[-1:]) or "none"


def counted(number: int, thing: str, many: str = "") -> str:
    small = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
    word = small[number] if number < len(small) else f"{number:,}"
    return f"{word} {thing if number == 1 else many or thing + ('es' if thing.endswith('x') else 's')}"


def smite_camps(setup: Setup) -> list:
    """The camps that get Smite, in the order of the clear."""
    return [camp for camp in setup.order if camp in setup.smite]


def box_plan(setup: Setup) -> str:
    """Boxes at each camp in the order of the clear. 2+1 means two before the camp appears and one later."""
    later = dict(zip(CAMPS, setup.later))
    early = dict(zip(setup.order, setup.early))
    return ", ".join(f"{early[camp]}+{later[camp]}" if early.get(camp) else str(later[camp]) for camp in setup.order)


def plan(setup: Setup) -> list:
    """The whole plan as (what, how) pairs."""
    first, second = setup.order[:2]
    at_first, at_second = setup.early
    early = [f"{counted(at_second, 'box')} at {second}"] if at_second else []
    early += [f"{counted(at_first, 'box')} at {first}"] if at_first else []
    later = dict(zip(CAMPS, setup.later))
    numbers = sorted(set(later.values()), reverse=True)
    if len(numbers) == 1:
        then = f"{counted(numbers[0], 'box')} at every camp" if numbers[0] else "none"
    else:
        then = "; ".join(
            f"{counted(number, 'box') if number else 'none'} at {listed(camp for camp in setup.order if later[camp] == number)}"
            for number in numbers
        )
    return [
        ("Map side", setup.side),
        ("Start on", first),
        ("Then", ", ".join(setup.order[1:])),
        ("Boxes before the camps appear", ", then ".join(early) or "none"),
        ("Boxes once you are there", then),
        ("Levels 1 to 3", ", ".join(SKILL_NAMES[skill] for skill in setup.skills)),
        ("Smite", listed(smite_camps(setup))),
    ]


def differences(setup: Setup, other: Setup) -> str:
    """What the other setup does in another way, for example "Smite at Red Buff and Gromp"."""
    found = []
    if other.side != setup.side:
        found.append(f"on the {other.side} side")
    if other.order != setup.order:
        found.append(", ".join(other.order))
    if (other.order, other.early, other.later) != (setup.order, setup.early, setup.later):
        found.append(f"boxes {box_plan(other)}")
    if other.skills != setup.skills:
        found.append(f"skills {' '.join(other.skills)}")
    if other.smite != setup.smite:
        found.append(f"Smite at {listed(smite_camps(other))}" if other.smite else "no Smite")
    return "; ".join(found)


def with_verb(camp: str, verb: str) -> str:
    """Red Buff dies, but Krugs die."""
    return f"{camp} {verb}" if camp in PLURAL else f"{camp} {verb}s"


def _spring(boxes: int, there: int) -> str:
    """What the boxes do when their camp appears. One that has just gone down is not armed yet."""
    if boxes < there:
        return f"{counted(boxes, 'box').split()[0].capitalize()} of the {counted(there, 'box')} spring{'s' if boxes == 1 else ''}."
    return {1: "The box springs.", 2: "Both boxes spring."}.get(boxes, f"All {counted(boxes, 'box')} spring.")


def steps(result: Result) -> list:
    """The clear as one block per camp: camp, start, end, health, mana, level and lines of (clock, text)."""
    blocks = {
        camp: {"number": number, "camp": camp, "start": None, "end": None, "lines": []}
        for number, camp in enumerate(result.setup.order, 1)
    }
    here = result.setup.order[0]
    sprung: dict = {}
    for event in result.events:
        if event.kind == "springs":
            sprung[event.camp, event.time] = sprung.get((event.camp, event.time), 0) + 1
    placed = dict.fromkeys(blocks, 0)
    thrown = set()

    def tell(camp, time, text):
        blocks[camp]["lines"].append((time, text))

    for event in result.events:
        kind, camp, time = event.kind, event.camp, event.time
        if kind == "leave base":
            tell(here, time, "Leave the base.")
        elif kind == "box":
            placed[camp] += 1
            what = "Place a box" if placed[camp] == 1 else "Place another box"
            where = {"early": f"at {camp}", "in the fight": "during the fight"}[event.detail]
            tell(camp, time, f"{what} {where}.")
        elif kind == "arrive":
            here = camp
            blocks[camp]["start"] = max(time, blocks[camp]["start"] or 0)
        elif kind == "appear":
            blocks[camp]["start"] = max(time, blocks[camp]["start"] or 0)
            boxes = sprung.get((camp, time))
            if boxes:
                tell(camp, time, f"{with_verb(camp, 'appear')}. {_spring(boxes, placed[camp])}")
        elif kind == "smite":
            title, health = event.detail
            target = title if title in CAMPS else f"the {title}"
            tell(here, time, f"Smite {target} at {health:,.0f} health.")
        elif kind == "hop":
            tell(camp, time, f"Use Deceive on the way to {camp}.")
        elif kind == "shiv" and camp not in thrown:
            thrown.add(camp)
            tell(camp, time, "Throw Two-Shiv Poison whenever it is ready.")
        elif kind == "level":
            level, skill = event.detail
            tell(here, time, f"Level {level}: take {SKILL_NAMES[skill]}.")
        elif kind == "potion":
            tell(here, time, "Drink the potion.")
        elif kind == "no mana":
            if not any(text.startswith("Too little mana") for _, text in blocks[camp]["lines"]):
                tell(camp, time, "Too little mana for the planned box, so it has to wait.")
        elif kind == "leave":
            boxes, hits = event.detail
            who = ["the box" if boxes == 1 else "the boxes"] * bool(boxes) + ["the companion"] * bool(hits)
            finish = "finish" if boxes > 1 or len(who) > 1 else "finishes"
            tell(camp, time, f"Leave. {listed(who).capitalize()} {finish} this camp.")
        elif kind == "pulled":
            tell(camp, time, f"The wounded {camp} walk after you.")
        elif kind == "joined":
            tell(here, time, "The wounded Raptors reach you.")
        elif kind == "resets":
            tell(camp, time, f"{with_verb(camp, 'give')} up the chase and heal{'' if camp in PLURAL else 's'}.")
        elif kind == "cleared":
            blocks[camp]["end"] = time
            tell(camp, time, f"{with_verb(camp, 'die')}.")
        if kind in ("cleared", "level"):  # the kill can bring a level, and both change what Shaco has left
            for block in blocks.values():
                if block["end"] == time:
                    block.update(health=event.health, mana=event.mana, level=event.level)
    for block in blocks.values():  # what happens at the same moment: first the kill, then the level it gives
        block["lines"].sort(key=lambda line: (round(line[0], 6), line[1].startswith("Level")))
    return list(blocks.values())
