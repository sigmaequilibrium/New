"""The command line."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from time import perf_counter

from . import data, measure_map, patch_check, report, study
from .rules import Rules
from .setups import WHOLE
from .wording import clock, plan

FOLDER = Path(__file__).parent.parent / "artifacts"


def main(arguments: list | None = None) -> int:
    """The result is 0 if all is well, 1 if the patch check found changes, and 2 if something went wrong."""
    options = _parser().parse_args(arguments)
    try:
        code = _work(options)
        sys.stdout.flush()
        return code
    except (data.DataError, patch_check.DownloadError) as error:
        print(error, file=sys.stderr)
    except BrokenPipeError:  # whatever reads the output, for example head, has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())  # the rest goes nowhere
    except OSError as error:  # for example a data file that cannot be written
        print(error, file=sys.stderr)
    return 2


def _work(options: argparse.Namespace) -> int:
    doc = data.load()
    if options.patch_check:
        return patch_check.run(doc)
    if options.measure_map:
        return measure_map.run(doc)
    try:  # before the work, so that a wrong folder is noticed at once
        report.prepare(options.out)
    except OSError as error:
        print(f"The report cannot be written: {error}", file=sys.stderr)
        return 2

    start = perf_counter()

    def say(text: str) -> None:
        print(f"{perf_counter() - start:5.1f} s  {text}", flush=True)

    work = study.QUICK if options.quick else study.FULL
    if options.budget:
        work = work._replace(budget=options.budget)
    findings = study.run(Rules(doc), work, options.seed, say)
    try:
        report.write(findings, options.out)
        problem = None
    except OSError as error:  # for example a full disk. The answer is still worth printing.
        problem = error
    if not problem:
        say(f"Wrote {len(report.FILES)} files to {options.out}")
    print(f"\nBest first clear: {clock(findings.best.time)} on the game clock, patch {doc['patch_notes_name']}")
    for name, how in plan(findings.best.setup):
        print(f"  {name}: {how}")
    print(f"\nFastest of the {findings.simulated:,} simulated clears, out of {WHOLE.size:,} possible setups:")
    for rank in findings.ranks:
        print(f"  rank {rank.rank} of {rank.size:,} for {rank.what}")
    if problem:
        print(f"\nThe report could not be written: {problem}", file=sys.stderr)
        return 2
    print(f"\nOpen {options.out / 'report.html'} for the whole answer.")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shaco_clear_optimizer.py",
        description="Finds the fastest first jungle clear for AP Shaco in a simulator and writes a report with charts.",
    )
    parser.add_argument("--seed", type=int, default=1, help="number that fixes all random choices (default: %(default)s)")
    parser.add_argument(
        "--budget",
        type=_budget,
        metavar="CLEARS",
        help="simulated clears in the model-guided search, shared by the six starting camps "
        f"(default: {study.FULL.budget}, with --quick {study.QUICK.budget})",
    )
    parser.add_argument("--quick", action="store_true", help="a smaller run with fewer checks, done in about 10 seconds")
    parser.add_argument("--out", type=Path, default=FOLDER, metavar="FOLDER", help="where to write the report (default: artifacts)")
    online = parser.add_mutually_exclusive_group()
    online.add_argument(
        "--patch-check", action="store_true", help="read the current game files and list what changed (needs the internet)"
    )
    online.add_argument(
        "--measure-map",
        action="store_true",
        help="measure all walks again after a change of the map and store them in the data file (needs the internet)",
    )
    return parser


def _budget(text: str) -> int:
    if not text.isdecimal() or int(text) < len(data.CAMPS):
        raise argparse.ArgumentTypeError(f"needs a whole number of at least {len(data.CAMPS)}, one clear for each starting camp")
    return int(text)
