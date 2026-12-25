"""Writes the reports. The content is defined once and then turned into a web page and into Markdown."""
from __future__ import annotations

import json
import re
from html import escape
from itertools import product
from math import fsum
from pathlib import Path
from tempfile import TemporaryFile

from .charts import CHARTS, FROM_CLEAR, METHOD_NAMES, NBSP, moments, style
from .data import CAMPS, assumptions, disagreements, value
from .setups import WHOLE, Space
from .simulator import Result
from .study import LONGER, SLOW, Findings
from .wording import apart, box_plan, clock, counted, differences, listed, minutes, plan, smite_camps, steps

HERE = Path(__file__).parent
CAPTIONS = {
    "route_map": "Solid lines are walks and dotted lines are jumps with Deceive. "
    "The times say when each camp dies. Lanes and river are only sketched.",
    "clear_timeline": "The shaded parts are the fights.",
    "top_setups": "Boxes are listed in the order of the route. 2+1 means two boxes before the camp appears and one later.",
    "what_if": "Each bar changes one assumption and plays the same plan again. Bars to the left are faster.",
    "search_comparison": f"The curves start at clear {FROM_CLEAR}. The model begins with random clears, because it needs some to learn from.",
    "predicted_vs_actual": "Each dot is a random clear that the model has not seen. On the dashed line the guess is right.",
}


FILES = [f"{name}.svg" for name in CHARTS] + ["report.html", "report.md"]


def prepare(folder: Path) -> None:
    """Make the folder and raise an OSError if it does not take the files. It costs nothing to ask before the work."""
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryFile(dir=folder):
        pass
    for name in FILES:
        if (folder / name).exists():
            with open(folder / name, "ab"):  # this changes nothing
                pass


def write(findings: Findings, folder: Path) -> None:
    """Write every file. The same findings always give the same bytes."""
    texts = [draw(findings, True).svg(alone=True) for draw in CHARTS.values()] + [page(findings), markdown(findings)]
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in zip(FILES, texts):
        (folder / name).write_text(text, encoding="utf-8", newline="\n")


# ---- the content ------------------------------------------------------------------------------------------


def title(f: Findings) -> str:
    return f"{clock(f.best.time)} is the fastest first clear the simulator finds for AP Shaco"


def opening(f: Findings) -> list:
    """The first sentences of both reports."""
    doc, setup = f.rules.doc, f.best.setup
    lines = [
        f"Start on {setup.order[0]} and finish with {setup.order[-1]} at {clock(f.best.time)} on the game clock. "
        "This is the time of a simulated clear, not a prediction.",
        f"The numbers are for patch {doc['patch_notes_name']}, which the game files call {doc['patch']}.",
        _on_the_other_side(f),
        _with_real_hands(f),
    ]
    if f.plan.quick:
        lines.append("This is a quick run. It does fewer checks than the normal one.")
    return lines


def _on_the_other_side(f: Findings) -> str:
    setup, other = f.best.setup, f.other_side.setup
    change = differences(setup._replace(side=other.side), other)
    text = f"This plan is for the {setup.side} side of the map. On the {other.side} side, "
    if not change:
        return text + f"the same plan takes {clock(f.other_side.time)}."
    return text + f"the best plan takes {clock(f.other_side.time)}. It differs in this: {change}."


def _with_real_hands(f: Findings) -> str:
    lost = value(f.rules.doc, "model", "reaction")
    if lost:
        return f"The simulator loses {lost:g} s before every attack, box and throw."
    row = next(row for row in f.what_ifs if row.changes == {"model.reaction": SLOW})
    text = (
        f"The simulator has perfect hands. With {SLOW:g} s lost before every attack, box and throw, "
        f"the same plan takes {clock(row.time)}. "
    )
    if row.gain < 0.05:
        return text + "We find no better plan for that case."
    return text + f"A better plan for that case is {row.gain:.1f} s faster: {differences(f.best.setup, row.better)}."


def sections(f: Findings) -> list:
    """Everything after the opening: (title, blocks). A block is a kind and its content."""
    return [
        ("The clear step by step", _step_blocks(f)),
        ("Health and mana", _health_blocks(f)),
        ("Other good clears", _other_blocks(f)),
        ("How sure is this answer?", _trust_blocks(f)),
        ("What the assumptions change", _what_if_blocks(f)),
        ("Does the model help?", _model_blocks(f)),
        ("What the simulator does", _simulator_blocks(f)),
        ("What is assumed", _assumption_blocks(f)),
        ("Where the sources disagree", _disagreement_blocks(f)),
        ("Sources", _source_blocks(f)),
    ]


def _step_blocks(f: Findings) -> list:
    dealt = f.best.damage
    total = fsum(dealt.values())
    order = sorted((name for name in dealt if dealt[name] / total >= 0.005), key=lambda name: -dealt[name])
    shares = listed(f"{name} {dealt[name] / total:.0%}" for name in order)
    first_box = minutes(value(f.rules.doc, "opening", "first_box_at"))
    return [
        ("chart", "route_map"),
        ("steps", steps(f.best)),
        (
            "p",
            "No source says when you can leave the base, so that moment is an assumption. "
            f"It is worked back from the Skill-Capped guide, which has a box at the raptors at {first_box}.",
        ),
        ("p", f"Who does the damage: {shares}."),
        (
            "p",
            "Shaco has no ability power during this clear, because adaptive rune shards give him attack damage. "
            "So the first clear is the same for AP and AD Shaco.",
        ),
    ]


def _health_blocks(f: Findings) -> list:
    result = f.best
    low = min(result.samples, key=lambda sample: sample[1])
    mana = min(result.samples, key=lambda sample: sample[3])
    potion = any(event.kind == "potion" for event in result.events)
    waits = {event.camp for event in result.events if event.kind == "no mana"}
    text = (
        f"Health is lowest at {clock(low[0])}, with {low[1]:.0f} of {low[2]:.0f} points. "
        f"Mana is lowest at {clock(mana[0])}, with {mana[3]:.0f} of {mana[4]:.0f} points. "
        + ("Shaco drinks his potion on the way." if potion else "Shaco does not need his potion.")
        + (f" At {counted(len(waits), 'camp')} a box has to wait for mana." if waits else " No box has to wait for mana.")
    )
    rows = [[clock(time), where, f"{health:.0f}", f"{points:.0f}"] for time, where, health, points in moments(result, 10)]
    return [("p", text), ("chart", "clear_timeline", ["Clock", "Where", "Health", "Mana"], rows)]


def _setup_row(result: Result, best: float) -> list:
    setup = result.setup
    return [
        clock(result.time),
        "fastest" if result.time == best else apart(result.time - best),
        setup.side,
        ", ".join(setup.order),
        box_plan(setup),
        " ".join(setup.skills),
        listed(smite_camps(setup)),
    ]


def _other_blocks(f: Findings) -> list:
    best = f.best
    others = [result for result in f.starts if result.setup.order[0] != best.setup.order[0]]
    second, last = others[0], others[-1]
    text = (
        f"These are the best clears found from each starting camp and on the {f.other_side.setup.side} side. "
        f"Starting on {second.setup.order[0]} costs {second.time - best.time:.1f} s. "
        f"Starting on {last.setup.order[0]} costs {last.time - best.time:.1f} s. "
        "A longer search may still find faster ones for the slower starts. "
        "Differences are worked out before rounding, so they can be 0.1 s off the times shown."
    )
    head = ["Time", "Behind", "Map side", "Route", "Boxes", "Skills", "Smite"]
    rows = [_setup_row(result, best.time) for result in f.good_clears]
    return [("p", text), ("chart", "top_setups", head, rows)]


def _trust_blocks(f: Findings) -> list:
    small = f.small
    ranks = [[rank.what, f"{rank.size:,}", f"{rank.rank:,}", clock(rank.best)] for rank in f.ranks]
    hits = sum(rank == 1 for _, rank in small.found)
    behind = max(time for time, _ in small.found) - small.time
    found = f"With {small.budget} simulated clears, the model-guided search found that clear in {hits} of {len(small.found)} runs."
    if hits < len(small.found):
        found += f" The worst run ended {behind:.1f} s behind."
    if f.alone <= f.best.time + 1e-6:
        alone = "The model-guided search found this one, and the checks after it found nothing better."
    else:
        alone = f"The model-guided search ended at {clock(f.alone)}, and a check after it found this one."
    return [
        (
            "p",
            f"This run played {f.simulated:,} different clears, and none is faster. {alone} "
            f"The whole space has {WHOLE.size:,} setups, so this is strong evidence but no proof.",
        ),
        (
            "p",
            "Some parts of the space are small enough to try every setup in them. What a row does not name stays as in the answer. "
            "This is how the answer ranks there:",
        ),
        ("table", ["Part of the space", "Setups", "Rank", "Fastest"], ranks),
        (
            "p",
            f"The search was also tested where the truth is known. The small test space holds {_in_words(small.space)}. "
            f"All {small.space.size:,} setups in it were played, and the fastest takes {clock(small.time)}. {found}",
        ),
        (
            "p",
            f"The walks were measured on a picture in which a pixel is {f.rules.doc['map']['pixel']:.0f} units wide. "
            "So we played the good clears again with every walk one pixel shorter, with every walk one pixel longer, "
            f"and with {f.wobble.tried - 2} random errors of up to one pixel. "
            f"The time of this clear moved by {apart(f.wobble.least)} to {apart(f.wobble.most)}. "
            f"In {f.wobble.first} of {f.wobble.tried} cases no good clear from another camp was faster.",
        ),
        ("p", _longer_walks(f)),
    ] + [("p", text) for text in _real_play(f)]


def _longer_walks(f: Findings) -> str:
    walks = f.walks
    text = (
        "A longer walk does not always make a clear slower. "
        f"We made all walks {walks.share:.0%} longer in {walks.tried:,} random clears. "
    )
    if not walks.faster:
        return text + "None of them ended earlier."
    ended = f"{counted(walks.faster, 'clear')} ended" if walks.faster > 1 else "one clear ended"
    return text + (
        f"Even so, {ended} earlier, by up to {walks.most:.1f} s. "
        "The reason: a box, a hit or a cooldown can then fall into a better moment of a fight."
    )


def _in_words(space: Space) -> str:
    """What a small space holds."""

    def early(numbers) -> str:
        places = zip(numbers, ("first", "second"))
        return listed(f"{counted(number, 'early box')} at the {place} camp" for number, place in places if number)

    parts = [
        f"every order of the camps on the {listed(space.sides)} side",
        " or ".join(map(early, space.early)),
        " or ".join(counted(number, "later box") for number in space.later) + " at each camp",
        "skills " + " or ".join(" ".join(skills) for skills in space.skills),
        "Smite at " + " or at ".join(map(listed, space.smites)),
    ]
    return f"{parts[0]}, with {listed(parts[1:])}"


def _real_play(f: Findings) -> list:
    """How the simulated times compare with published ones."""
    doc = f.rules.doc
    fastest, average = doc["real_clears"]
    said, first = doc["guide_check"], doc["guide_check"]["opening"]
    guide = f.guide
    gap = fastest["time"] - guide.clear.time
    lines = [
        f"{fastest['site']} gives {minutes(fastest['time'])} as {fastest['what']} for patch {fastest['patch']}.",
        fastest["note"],
        f"The route opens with {counted(first['early'][1], 'box')} at {first['second']} and then fights {first['first']}.",
        f"The best clear found with that opening takes {clock(guide.clear.time)} here, "
        f"so the simulator is {abs(gap):.1f} s {'faster' if gap > 0 else 'slower'}.",
    ]
    if gap > 0 and not value(doc, "model", "reaction"):
        lines.append(
            "One likely reason: the simulator never hesitates. "
            f"With {SLOW:g} s lost before every attack, box and throw, the same clear takes {clock(guide.slow)}."
        )
    paragraphs = [" ".join(lines)] + _guide_boxes(f)
    said = f"{average['site']} gave {minutes(average['time'])} as {average['what']}"
    return paragraphs + [f"For patch {average['patch']}, {said}. {average['note']}"]


def _guide_boxes(f: Findings) -> list:
    """The one number of the guide that can be measured in the simulator, and what follows if it is right."""
    guide, said = f.guide, f.rules.doc["guide_check"]
    if guide.raptor is None:
        return []
    theirs = said["opening"]
    boxes, raptor, box = theirs["early"][1], f.rules.monsters["Raptors"][0], f.rules.doc["groups"]["box"]["items"]
    text = (
        f"The guide also says that the {counted(boxes, 'box')} bring the big raptor down to about {said['value']:g} health. "
        f"Here {guide.raptor:,.0f} of {raptor.health:,g} are left. "
    )
    if guide.stronger is None:
        return [text + "No box damage from half to double of what we use fits that."]
    row = next((row for row in f.what_ifs if "box.area_damage" in row.changes), None)
    if not row:
        return [text + "That is close enough."]
    shots, each = boxes * f.rules.shots, box["area_damage"]["value"][0] + box["monster_bonus"]["value"][0]
    if raptor.health - shots * each == said["value"]:
        text += f"Without magic resistance, {shots} shots of {each:g} would leave exactly {said['value']:g}, so the guide may have ignored it. "
    better = row.time - row.gain
    opens_alike = row.better.order[:2] == (theirs["first"], theirs["second"]) and row.better.early[1] == boxes
    text += (
        f"If the guide is right, boxes do {abs(guide.stronger)}% {'more' if guide.stronger > 0 else 'less'} damage than here. "
        f"Then the clear with its opening takes {clock(guide.fitted)}, on the {guide.clear.setup.side} side. "
        f"The best plan that we find for such boxes on the {f.best.setup.side} side takes {clock(better)}"
        f"{' and has the same opening' if opens_alike else ''}. "
    )
    if opens_alike or guide.fitted < better:
        text += "So the opening of the guide would be the fastest."
    elif row.better.order == f.best.setup.order:
        text += "So our route would still be the fastest."
    else:
        text += "So neither our route nor the opening of the guide would be the fastest."
    return [text]


def _what_if_blocks(f: Findings) -> list:
    moved = [row for row in f.what_ifs if abs(row.change) >= 0.05]
    still = [row for row in f.what_ifs if abs(row.change) < 0.05]
    times = [row.time for row in f.what_ifs]
    text = (
        f"Some rules of the game are not documented, and players differ. "
        f"With other assumptions the same plan takes between {clock(min(times))} and {clock(max(times))}."
    )
    better = [row for row in f.what_ifs if row.gain >= 0.05]
    text += f" In {len(f.what_ifs) - len(better)} of {len(f.what_ifs)} cases we find no better plan for the {f.best.setup.side} side."
    if better:
        most = max(better, key=lambda row: row.gain)
        text += f" Another plan gains most, {most.gain:.1f} s, in this case: {_lower(most.what)}."
        same = sum(row.better.order == f.best.setup.order for row in better)
        if len(better) == 1:
            text += f" The better plan {'keeps' if same else 'changes'} the route."
        else:
            share = "All" if same == len(better) else f"{same or 'None'} of the {len(better)}"
            text += f" {share} better plans {'keeps' if same == 1 else 'keep'} the route."
    if f.plan.quick:
        text += " This quick run only looks among the good clears that it knows."
    rows = [
        [
            row.what,
            clock(row.time),
            apart(row.change),
            f"{row.gain:.1f} s faster: {differences(f.best.setup, row.better)}" if row.gain >= 0.05 else "none found",
        ]
        for row in sorted(f.what_ifs, key=lambda row: row.change)
    ]
    blocks = [("p", text)]
    if moved:
        blocks.append(("chart", "what_if", ["Change", "Time", "Difference", "Better plan"], rows))
    if still:
        little = "less than 0.1 s of" if any(row.change for row in still) else "no"
        named = "; ".join(_lower(row.what) for row in still)
        blocks.append(("p", f"These changes make {little} difference to this plan: {named}."))
    return blocks


def _lower(words: str) -> str:
    """The text as part of a sentence. Names keep their capital letter."""
    return words if words.split()[0] in ("Shaco", "Mini") else words[0].lower() + words[1:]


def _model_blocks(f: Findings) -> list:
    race, learner = f.race, f.learner
    model, local, rand = (fsum(race.finals[name]) / len(race.finals[name]) for name in ("model", "local", "random"))
    longer, runs = fsum(race.longer) / len(race.longer), len(race.longer)
    leads, later = ([b - a for a, b in zip(race.finals["model"], times)] for times in (race.finals["local"], race.longer))
    luck = chance(leads)
    answer = "This run cannot tell." if luck > 0.1 else "Yes, for the same number of clears." if model < local else "No."
    verdict = f"{answer} After {race.budget} simulated clears the model is {_ahead(local - model)} local search "
    verdict += f"and {_ahead(rand - model)} random search. These are means of {runs} runs. "
    verdict += "Each run keeps to one starting camp, like the search itself, and the camps take turns. "
    verdict += f"In {sum(lead >= 0 for lead in leads)} of {runs} runs the model did at least as well as local search. "
    share = f"{luck:.0%}" if luck >= 0.01 else "less than 1%"
    verdict += f"Luck alone would give such a difference between the two in {share} of all cases."
    late = [n for n, (a, b) in enumerate(zip(race.curves["model"], race.curves["local"]), 1) if a > b and n >= FROM_CLEAR]
    if late and model < local and late[-1] < race.budget:
        verdict += f" The model leads for good only after clear {late[-1]}."
    methods = (
        "The model is a set of small decision trees. It learns from the clears played so far and guesses the time of many "
        "new plans. Only the most promising ones are played, and then it learns again. Local search needs no model: it "
        "changes one decision at a time and keeps what is not slower. Random search plays plans at random."
    )
    cost = (
        "Computing time is another question. A simulated clear takes about a millisecond, and the model needs time to learn. "
        f"Local search plays {LONGER} times as many clears in about the same time. Then its mean is {clock(longer)}, "
        f"against {clock(model)} for the model. "
    )
    if chance(later) > 0.1:
        cost += "Luck alone can explain this difference. So this run cannot tell which one gets further in the same time."
    elif longer < model:
        cost += "So in the same time, local search gets further."
    else:
        cost += "So the model is worth its time, too."
    skill = (
        f"The model learned from {learner.train:,} random clears and guessed {learner.test} others. "
        f"The mean error is {learner.error:.1f} s. Always guessing the mean gives {learner.plain_error:.1f} s. "
        f"The rank correlation is {learner.correlation:.2f}, and {learner.fast_correlation:.2f} within the fastest quarter."
    )
    head = ["Method", "Clears", "Mean best", "Best run", "Worst run"]
    kinds = [(METHOD_NAMES[name], race.budget, race.finals[name]) for name in ("model", "local", "random")]
    kinds.append((METHOD_NAMES["local"], race.budget * LONGER, race.longer))
    rows = [[name, f"{n:,}", clock(fsum(t) / len(t)), clock(min(t)), clock(max(t))] for name, n, t in kinds]
    quarter = _quarters(learner.points)
    return [
        ("p", verdict),
        ("p", methods),
        ("p", cost),
        ("chart", "search_comparison", head, rows),
        ("p", skill),
        ("chart", "predicted_vs_actual", ["Held-out clears", "Mean simulated", "Mean guess", "Mean error"], quarter),
    ]


def chance(leads: list) -> float:
    """How often the mean lead would be this large, one way or the other, if each lead could as well have gone the other way."""
    sums = [abs(fsum(sign * lead for sign, lead in zip(signs, leads))) for signs in product((1, -1), repeat=len(leads))]
    return sum(total >= abs(fsum(leads)) - 1e-9 for total in sums) / len(sums)


def _ahead(seconds: float) -> str:
    return f"{abs(seconds):.1f} s {'ahead of' if seconds >= 0 else 'behind'}"


def _quarters(points: list) -> list:
    points = sorted(points)
    size = len(points) // 4
    rows = []
    for number, name in enumerate(("fastest quarter", "second quarter", "third quarter", "slowest quarter")):
        part = points[number * size : (number + 1) * size if number < 3 else len(points)]
        truth, guess = (fsum(pair[i] for pair in part) / len(part) for i in (0, 1))
        rows.append([name, clock(truth), clock(guess), f"{fsum(abs(a - b) for a, b in part) / len(part):.1f} s"])
    return rows


def _simulator_blocks(f: Findings) -> list:
    doc = f.rules.doc
    limit = minutes(value(doc, "model", "give_up_after"))
    return [
        ("p", "It plays the clear event by event, on the game clock, from level 1 to the last monster:"),
        (
            "list",
            [
                "Early boxes go down before the camp appears, but not so early that they would be gone by then. "
                "The others go down between two attacks, as soon as cooldown and mana allow.",
                f"A box arms after {value(doc, 'box', 'arm_time'):g} s. A monster nearby sets it off. "
                f"It frightens the camp and fires {value(doc, 'model', 'shots')} shots.",
                "Shaco attacks whenever he can. Between attacks he uses what is ready: Smite, a planned box, then Two-Shiv Poison. "
                "Deceive and Two-Shiv Poison wait if a planned box needs the mana.",
                "Backstab counts when a monster is frightened, not yet fighting, or cannot see Shaco.",
                f"The companion hits every monster of the camp, with {value(doc, 'companion', 'hit_interval'):g} s between two hits. "
                f"After Shaco's last hit, it hits {counted(value(doc, 'companion', 'last_hits'), 'more time')}. "
                "So he leaves a camp as soon as these hits and the firing boxes will finish it.",
                "Buffs, levels, potion and mana follow the game files and the wiki. "
                "Blue Buff only shortens the cooldowns that begin after it.",
                "Walks use measured paths between the real camp positions. Shaco shortens a walk with Deceive, "
                "and waits for it if that is still faster. This also works if he learns Deceive on the way.",
                f"Monsters hit back. The clear fails if Shaco dies or is not done by {limit}. It then counts as {limit}.",
            ],
        ),
        ("p", "These things are left out: enemies, help from your team, river crabs, keystone runes and mistakes."),
    ]


def _assumption_blocks(f: Findings) -> list:
    facts = [(f"{item['title']}: {_shown(item)}", item["why"]) for _, _, item in assumptions(f.rules.doc)]
    return [("p", "No source settles these points. They are choices, not facts."), ("facts", facts)]


def _shown(item: dict) -> str:
    """The value of an entry in words, for example 30% of the attack."""
    number, unit = item["value"], item["unit"]
    if isinstance(number, bool):
        return "yes" if number else "no"
    if isinstance(number, str):
        return number
    if unit.startswith("share "):
        return f"{number:.0%} {unit.removeprefix('share ')}"
    return f"{number:,g}" if unit in ("number", "factor") else f"{number:,g} {unit}"


def _disagreement_blocks(f: Findings) -> list:
    doc = f.rules.doc
    facts = []
    for _, _, item in disagreements(doc):
        other = item["disagreement"]
        source, said = doc["sources"][other["source"]]["title"], other["other"]
        said = said if isinstance(said, str) else f"{said:,g}"
        facts.append((f"{item['title']}: {_shown(item)}", f"Other value: {said} ({source}). {other['why']}"))
    if not facts:
        return [("p", "They agree on every number that we use.")]
    return [("p", "Here two sources give different numbers. The bold number is the one we use."), ("facts", facts)]


def _source_blocks(f: Findings) -> list:
    doc = f.rules.doc
    blocks = [
        (
            "p",
            f"All values were read on {doc['date_read']}. The file shaco_clear/game_data.json holds every number with its source.",
        )
    ]
    for kind, name in (("game file", "Game files"), ("wiki", "League of Legends Wiki"), ("guide", "Guides")):
        pages = [source for source in doc["sources"].values() if source["kind"] == kind]
        links = [(page["title"].removeprefix(f"{name}: "), page["url"]) for page in pages]
        blocks.append(("links", f"{name} ({len(links)})", links))
    return blocks


CLOSING = "This project is not endorsed by Riot Games and uses no Riot artwork."


# ---- Markdown -----------------------------------------------------------------------------------------------


def markdown(f: Findings) -> str:
    lines = [f"# {title(f)}", ""]
    for sentence in opening(f):
        lines += [sentence, ""]
    lines += [f"- {name}: {how}" for name, how in plan(f.best.setup)] + [""]
    for heading, blocks in sections(f):
        lines += [f"## {heading}", ""]
        for kind, *content in blocks:
            if kind == "p":
                lines += [content[0], ""]
            elif kind == "list":
                lines += [f"- {item}" for item in content[0]] + [""]
            elif kind == "facts":
                lines += [f"- **{name}.** {text}" for name, text in content[0]] + [""]
            elif kind == "links":
                lines += [f"{content[0]}:", ""] + [f"- [{name}]({url})" for name, url in content[1]] + [""]
            elif kind == "table":
                lines += _markdown_table(*content) + [""]
            elif kind == "steps":
                for block in content[0]:
                    lines.append(f"{block['number']}. **{block['camp']}**, {clock(block['start'])} to {clock(block['end'])}")
                    lines += [f"   - {clock(time)} {text}" for time, text in block["lines"]]
                    lines.append(f"   - {_state(block)}")
                lines.append("")
            elif kind == "chart":
                name, *table = content
                lines += [f"![{CHARTS[name](f, True).title}]({name}.svg)", "", CAPTIONS[name], ""]
                if table:
                    lines += _markdown_table(*table) + [""]
    return "\n".join(lines + [CLOSING, ""])


def _markdown_table(head: list, rows: list) -> list:
    lines = [head, ["---"] * len(head)] + rows
    return ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in line) + " |" for line in lines]


def _state(block: dict) -> str:
    return f"Now: {block['health']:.0f} health, {block['mana']:.0f} mana, level {block['level']}"


# ---- the web page ---------------------------------------------------------------------------------------------


def page(f: Findings) -> str:
    facts = "".join(f"<div><dt>{_html(name)}</dt><dd>{_html(how)}</dd></div>" for name, how in plan(f.best.setup))
    lead = "".join(f"<p>{_html(sentence)}</p>" for sentence in opening(f))
    body = []
    for number, (heading, blocks) in enumerate(sections(f)):
        parts = "\n".join(_block(f, *block) for block in blocks)
        body.append(f'<section class="wrap{" first" if number == 0 else ""}">\n<h2>{escape(heading)}</h2>\n<div>\n{parts}\n</div>\n</section>')
    time, _, rest = title(f).partition(" ")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(title(f))}</title>
<style>
{(HERE / "page.css").read_text(encoding="utf-8")}{style()}</style>
</head>
<body>
<header>
<div class="wrap">
<div><h1><span>{time}</span> {escape(rest)}</h1>
{lead}</div>
<dl class="plan">{facts}</dl>
</div>
<div class="diamonds" aria-hidden="true"></div>
</header>
<main>
{chr(10).join(body)}
</main>
<footer class="wrap"><p>{CLOSING}</p></footer>
<script type="application/json" id="readouts">{json.dumps(_readouts(f), ensure_ascii=False, separators=(",", ":"))}</script>
<script>
{(HERE / "page.js").read_text(encoding="utf-8")}</script>
</body>
</html>
"""


def _readouts(f: Findings) -> dict:
    """What the page says under a chart when the reader points at it. The rows are evenly spread from left to right."""
    clear = [
        f"{clock(time)}, {where}: health {health:.0f}, mana {mana:.0f}" for time, where, health, mana in moments(f.best, 1)
    ]
    curves = f.race.curves
    race = [
        f"After {number} clears: " + ", ".join(f"{METHOD_NAMES[name].lower()} {clock(curves[name][number - 1])}" for name in curves)
        for number in range(FROM_CLEAR, f.race.budget + 1)
    ]
    return {"clear_timeline": clear, "search_comparison": race}


def _html(text: str) -> str:
    """Safe text in which short parts stay with the word before them: units, skill letters, camp names, brief values."""
    text = re.sub(r"(\d) s\b", f"\\1{NBSP}s", escape(text))
    text = re.sub(r" (\([QWE]\))|(?<=:) ([^ ]{1,6})$", lambda found: NBSP + (found[1] or found[2]), text)
    return re.sub("|".join(camp for camp in CAMPS if " " in camp), lambda found: found[0].replace(" ", NBSP), text)


def _block(f: Findings, kind: str, *content) -> str:
    if kind == "p":
        return f"<p>{_html(content[0])}</p>"
    if kind == "list":
        return "<ul>" + "".join(f"<li>{_html(item)}</li>" for item in content[0]) + "</ul>"
    if kind == "facts":
        items = "".join(f"<div><dt>{_html(name)}</dt><dd>{_html(text)}</dd></div>" for name, text in content[0])
        return f'<dl class="facts">{items}</dl>'
    if kind == "links":
        items = "".join(f'<li><a href="{escape(url)}">{escape(name)}</a></li>' for name, url in content[1])
        return f"<details><summary>{escape(content[0])}</summary><ul class=\"links\">{items}</ul></details>"
    if kind == "table":
        return _html_table(*content)
    if kind == "steps":
        return "<ol class=\"steps\">" + "".join(map(_step, content[0])) + "</ol>"
    name, *table = content
    drawings = "\n".join(CHARTS[name](f, wide).svg("wide" if wide else "narrow") for wide in (True, False))
    more = f"<details><summary>The numbers as a table</summary>{_html_table(*table)}</details>" if table else ""
    return f'<figure class="{name}" data-chart="{name}">\n{drawings}\n<figcaption>{_html(CAPTIONS[name])}</figcaption>{more}\n</figure>'


def _html_table(head: list, rows: list) -> str:
    """A table. With many columns it becomes a list of labelled lines on a phone."""
    top = "".join(f"<th scope=\"col\">{_html(cell)}</th>" for cell in head)
    lines = "".join(
        "<tr>" + "".join(f'<td data-name="{escape(name)}">{_html(cell)}</td>' for name, cell in zip(head, row)) + "</tr>"
        for row in rows
    )
    kind = ' class="many"' if len(head) > 5 else ""
    return f"<table{kind}><thead><tr>{top}</tr></thead><tbody>{lines}</tbody></table>"


def _step(block: dict) -> str:
    lines = "".join(f"<li><time>{clock(time)}</time> <span>{_html(text)}</span></li>" for time, text in block["lines"])
    return (
        f'<li><h3>{_html(block["camp"])} <span>{clock(block["start"])} to {clock(block["end"])}</span></h3>'
        f"<ul>{lines}</ul><p>{_state(block)}</p></li>"
    )
