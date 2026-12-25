import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from shaco_clear import cli, data, measure_map, report, study
from shaco_clear.wording import clock

from .support import DOC, TINY, findings

ROOT = Path(__file__).parent.parent


def call(*arguments) -> tuple:
    """Exit code, output and messages of the command line."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(arguments))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class CommandLine(unittest.TestCase):
    def test_the_old_command_still_starts_the_program(self):
        done = subprocess.run(
            [sys.executable, "-B", "shaco_clear_optimizer.py", "--help"], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        for option in ("--seed", "--budget", "--quick", "--out", "--patch-check", "--measure-map"):
            self.assertIn(option, done.stdout)

    def test_a_run_writes_the_report_and_prints_the_answer(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(study, "QUICK", TINY):
            folder = Path(folder, "new", "results")
            code, out, err = call("--quick", "--budget", "6", "--seed", "3", "--out", str(folder))
            title = Path(folder, "report.md").read_text(encoding="utf-8").splitlines()[0]
            self.assertEqual(len(list(folder.iterdir())), 8)
        self.assertEqual((code, err), (0, ""))
        time = re.search(r"Best first clear: (\S+) on the game clock", out).group(1)
        self.assertTrue(title.startswith(f"# {time} is the fastest first clear"))
        for words in ("Map side: ", "Start on: ", "Smite: ", "rank 1 of 720", str(Path(folder, "report.html"))):
            self.assertIn(words, out)
        steps = re.findall(r"(?m)^ *\d+\.\d s  (\w+)", out)
        self.assertEqual(steps, ["Searching", "Trying", "Testing", "Comparing", "Ranking", "Changing", "Wrote"])
        self.assertIn(f"  Wrote 8 files to {folder}\n", out)
        self.assertRegex(out, r"\nFastest of the [\d,]+ simulated clears, out of 1,247,114,880 possible setups:\n")

    def test_wrong_options_are_refused(self):
        both = ("--patch-check", "--measure-map")
        for arguments in (("--budget", "5"), ("--budget", "many"), ("--seed", "x"), ("--fast",), both):
            code, _, err = call(*arguments)
            self.assertEqual(code, 2, arguments)
            self.assertIn("error: ", err)

    def test_a_wrong_folder_is_noticed_before_the_work_starts(self):
        def refused(folder: Path) -> None:
            with mock.patch.object(study, "run") as work:
                code, _, err = call("--out", str(folder))
            self.assertEqual(code, 2)
            self.assertRegex(err, r"^The report cannot be written: .+\n$")
            work.assert_not_called()

        with tempfile.TemporaryDirectory() as place:
            Path(place, "file").touch()
            refused(Path(place, "file"))
            Path(place, "taken", "report.html").mkdir(parents=True)  # a folder where the report should go
            refused(Path(place, "taken"))
            with mock.patch.object(report, "TemporaryFile", side_effect=PermissionError("Permission denied")):
                refused(Path(place, "read only"))

    def test_the_look_before_the_work_leaves_no_trace(self):
        with tempfile.TemporaryDirectory() as place:
            Path(place, "report.md").write_text("an older report", encoding="utf-8")
            report.prepare(Path(place))
            self.assertEqual([path.name for path in Path(place).iterdir()], ["report.md"])
            self.assertEqual(Path(place, "report.md").read_text(encoding="utf-8"), "an older report")

    def test_the_answer_is_printed_even_if_the_report_cannot_be_written(self):
        full = OSError(28, "No space left on device")
        with tempfile.TemporaryDirectory() as place, mock.patch.object(study, "run", return_value=findings()):
            with mock.patch.object(report, "write", side_effect=full):
                code, out, err = call("--out", place)
        self.assertEqual(code, 2)
        self.assertIn(f"Best first clear: {clock(findings().best.time)} on the game clock", out)
        self.assertNotIn("Open ", out)
        self.assertRegex(err, r"^\nThe report could not be written: .*No space left on device\n$")

    def test_a_data_file_that_cannot_be_written_is_told_plainly(self):
        with mock.patch.object(measure_map, "run", side_effect=PermissionError(13, "Permission denied", "game_data.json")):
            code, _, err = call("--measure-map")
        self.assertEqual((code, err), (2, "[Errno 13] Permission denied: 'game_data.json'\n"))

    def test_no_internet_is_told_plainly(self):
        for option in ("--patch-check", "--measure-map"):
            for problem in (URLError("no route"), TimeoutError("too slow"), IncompleteRead(b"")):
                with mock.patch("shaco_clear.patch_check.urlopen", side_effect=problem):
                    code, _, err = call(option)
                self.assertEqual(code, 2)
                self.assertRegex(err, r"^Could not download https://\S+: .+\n$")

    def test_an_answer_that_is_no_game_file_is_told_plainly(self):
        for option in ("--patch-check", "--measure-map"):
            for answer in (b"<html>Please log in</html>", b""):
                with mock.patch("shaco_clear.patch_check.urlopen") as opened:
                    reply = opened.return_value.__enter__.return_value
                    reply.read.return_value, reply.headers = answer, {}
                    code, _, err = call(option)
                self.assertEqual(code, 2)
                self.assertRegex(err, r"^Could not read https://\S+: the answer is not a game file.\n$")

    def test_a_reader_that_stops_early_is_no_problem(self):
        """As in: python shaco_clear_optimizer.py --patch-check | head"""
        pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        usual = {name: value for name, value in os.environ.items() if name != "PYTHONUNBUFFERED"}
        for many in (10, 100_000):  # a short text leaves the program only at the end, a long one earlier
            script = (
                "import sys\n"
                "from shaco_clear import cli, patch_check\n"
                f"patch_check.run = lambda doc: print(sys.stdin.read() * {many})\n"
                "raise SystemExit(cli.main(['--patch-check']))"
            )
            with subprocess.Popen([sys.executable, "-B", "-c", script], cwd=ROOT, env=usual, **pipes) as work:
                work.stdout.close()  # and only then the program gets its text
                work.stdin.write(b"a line\n")
                work.stdin.close()
                self.assertEqual(work.stderr.read(), b"")
            self.assertEqual(work.returncode, 2)

    def test_values_with_which_no_clear_gets_done_are_told_plainly(self):
        """For example after one zero too many."""
        for changes, reason in (
            ({"shaco.move_speed": 34}, "not done in time"),
            ({"red_brambleback.health": 1e6}, "killed by the Red Brambleback"),
        ):
            doc = data.with_changes(DOC, changes)
            with mock.patch.object(data, "load", return_value=doc), mock.patch.object(study, "QUICK", TINY):
                with tempfile.TemporaryDirectory() as folder:
                    code, _, err = call("--quick", "--out", folder)
                    self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertEqual((code, err), (2, f"With these values no clear gets done. For example, Shaco was {reason}.\n"))

    def test_broken_data_stop_the_run(self):
        with mock.patch.object(data, "load", side_effect=data.DataError("game data has no value for box.fear")):
            code, _, err = call()
        self.assertEqual(code, 2)
        self.assertIn("box.fear", err)


class CommittedReport(unittest.TestCase):
    """The README and the report in artifacts have to tell the same story."""

    maxDiff = None  # show all that is wrong
    KINDS = {
        "<time>": r"(\d:\d\d(?:\.\d)?)",
        "<number>": r"([\d,]+)",
        "<share>": r"(\d+ of \d+)",
        "<gap>": r"([−+]?\d+\.\d s)",
        "<word>": r"(\w+)",
        "<any>": ".+?",
    }
    FACTS = (  # in the words of the README, and in the words of the report
        ("There are <number> possible setups", "The whole space has <number> setups"),
        ("The program played <number> of them, and none is faster", "This run played <number> different clears, and none is faster"),
        ("None of these <number> routes is faster", "every order of the camps, on both map sides | <number> | 1 |"),
        ("true of the <number> plans with one or two changes", "every plan with one or two changes | <number> | 1 |"),
        ("In a small space of <number> setups <any> in <share> runs", "All <number> setups in it were played, <any> in <share> runs"),
        ("Skill-Capped gives <time> as the fastest", "Skill-Capped gives <time> as the fastest"),
        ("takes <time> here, so the simulator is <gap> <word>", "takes <time> here, so the simulator is <gap> <word>"),
        ("it never hesitates. <any> the clear takes <time>", "the simulator never hesitates. <any> the same clear takes <time>"),
        ("down to about <number> health. Here <number> are left", "down to about <number> health. Here <number> of"),
        ("Then its opening is the fastest, at <time>", "its opening takes <time>, <any> So the opening of the guide would be the fastest"),
        ("between <time> and <time>. In <share> cases we find no better", "between <time> and <time>. In <share> cases we find no better"),
        ("Errors of that size move the time by <gap> to <gap>", "The time of this clear moved by <gap> to <gap>"),
        ("Does the learner help?** Yes, for the same number of clears", "## Does the model help?\n\nYes, for the same number of clears"),
        ("With <number> clears from one starting camp it reaches <time>", "| Model-guided search | <number> | <time> |"),
        ("Local search reaches <time> and random search <time>", "| Local search |<any>| <time> |<any>| Random search |<any>| <time> |"),
        ("Local search plays <number> clears <any> reaches <time>", "| Random search |<any>| Local search | <number> | <time> |"),
        ("That lead is so small that luck can explain it", "Luck alone can explain this difference"),
    )

    def find(self, words: str, text: str):
        return re.search("".join(self.KINDS.get(part) or re.escape(part) for part in re.split(r"(<\w+>)", words)), text, re.S)

    def test_readme_and_report_agree(self):
        report = (ROOT / "artifacts/report.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        time = re.match(r"# (\d:\d\d\.\d) is the fastest first clear", report).group(1)
        first, *sentences = [line for line in report.split("\n## ")[0].splitlines()[2:] if line]
        self.assertIn(time, first)
        patch = f"The numbers are for patch {DOC['patch_notes_name']}, which the game files call {DOC['patch']}."
        self.assertIn(patch, sentences, "the report is older than the data")
        self.assertEqual(sum(line.startswith("- ") for line in sentences), 7)  # the plan
        self.assertGreater(len(sentences), 9)  # the patch, the other map side and slower hands
        wrong = [f"missing: {words}" for words in [f"**{time}**"] + sentences if words not in readme]
        rest = re.sub(r"(?s)## Run it.*?(?=\n## )", "", readme)
        facts = [(self.find(ours, readme), self.find(theirs, report), theirs) for ours, theirs in self.FACTS]
        facts = [(said, now, theirs) for said, now, theirs in facts if said]
        self.assertGreater(len(facts), 9)
        for said, now, theirs in facts:
            rest = rest.replace(said[0], "")
            if not now or said.groups() != now.groups():
                wrong.append(f"old: {said[0]}. The report {f'says: {now[0]}' if now else f'does not say: {theirs}'}")
        numbers = re.findall(r"\d:\d\d(?:\.\d)?|[−+]?\d+\.\d+ s\b|\d+(?:,\d{3})+|\d+ of \d+|\b\d{3,}\b", rest)
        self.assertGreater(len(numbers), 4)
        wrong += [f"not in the report: {words}" for words in numbers if words not in report]
        self.assertEqual(wrong, [], "what the README has to say or no longer says")

    def test_the_readme_lists_the_real_options(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        options = set(re.findall(r"--[a-z-]+", " ".join(re.findall(r"(?m)^\| `(--[^`]+)`", readme))))
        known = {name for action in cli._parser()._actions for name in action.option_strings if name.startswith("--")}
        self.assertEqual(options, known - {"--help"})
        self.assertIn(f"The default is {study.FULL.budget}.", readme)
        self.assertEqual(cli._parser().parse_args([]).seed, 1)

    def test_pictures_and_links_of_the_readme_exist(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        targets = [target for target in re.findall(r"\]\(([^)#]+)\)", readme) if "://" not in target]
        self.assertTrue(any(target.endswith(".svg") for target in targets))
        for target in targets:
            self.assertTrue((ROOT / target).exists(), target)


class Words(unittest.TestCase):
    def test_clock(self):
        self.assertEqual([clock(0), clock(59.96), clock(153.96), clock(600)], ["0:00.0", "1:00.0", "2:34.0", "10:00.0"])


if __name__ == "__main__":
    unittest.main()
