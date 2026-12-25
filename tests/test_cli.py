import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trigger_based_context_injection import cli
from trigger_based_context_injection.lint import Finding
from trigger_based_context_injection.match import Hit, Match, Trace
from trigger_based_context_injection.instructions import Instruction

SHELL_INSTRUCTION = r"""---
description: Pass subprocess arguments as a list
paths: ['src/**/*.py']
added: ['shell=True']
match:
  - 'src/a.py: run(cmd, shell=True)'
  - 'src/jobs/b.py: call(x, shell=True)'
skip:
  - 'src/a.py: run(["ls"])'
---
Pass arguments as a list.
"""

DIFF = """diff --git a/src/run.py b/src/run.py
--- a/src/run.py
+++ b/src/run.py
@@ -1,1 +1,2 @@
 import subprocess
+subprocess.run(c, shell=True)
"""


class ReportTests(unittest.TestCase):
    def match(self, instruction_id="r", count=7):
        hits = tuple(Hit("a.py", None, "added", n, "x", "x\x1b[2J") for n in range(1, count + 1))
        return Match(Instruction(id=instruction_id, file=instruction_id + ".md", format="native", body="Text"), hits)

    def test_caps_hits_and_sorts_by_id(self):
        report = cli.to_report([self.match("b"), self.match("a")], [], [])
        self.assertEqual([m["id"] for m in report["matched"]], ["a", "b"])
        self.assertEqual(len(report["matched"][0]["why"]), cli.MAX_HITS)
        self.assertEqual(report["matched"][0]["total"], 7)
        self.assertNotIn("body", report["matched"][0])

    def test_body_only_on_request(self):
        report = cli.to_report([self.match()], [], [], include_body=True)
        self.assertEqual(report["matched"][0]["body"], "Text")

    def test_text_escapes_control_characters(self):
        finding = Finding("r", "r.md", "broad", "glob **")
        text = cli.render_text(cli.to_report([self.match()], [finding], []))
        self.assertNotIn("\x1b", text)
        self.assertIn("... and 2 more", text)
        self.assertIn("broad  r: glob **", text)

    def test_explain_marks_first_failure(self):
        text = cli.render_explain("r", [Trace("a.py", (), "exclude")])
        self.assertIn("does not apply", text)
        self.assertRegex(text, r"paths +pass")
        self.assertRegex(text, r"exclude +FAILED")
        self.assertRegex(text, r"patterns +not reached")


class CommandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.instructions = self.root / "instructions"
        self.instructions.mkdir()
        (self.instructions / "no-shell.md").write_text(SHELL_INSTRUCTION, encoding="utf-8")
        self.diff = self.root / "change.diff"
        self.diff.write_text(DIFF, encoding="utf-8")

    def run_cli(self, *args, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(stdin)):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def check(self, *extra, **kwargs):
        return self.run_cli("check", "--instructions", str(self.instructions), *extra, **kwargs)

    def test_check_json_from_stdin(self):
        code, out, _ = self.check("--format", "json", stdin=DIFF)
        report = json.loads(out)
        self.assertEqual((code, report["findings"]), (0, []))
        hit = report["matched"][0]["why"][0]
        self.assertEqual((hit["path"], hit["line"], hit["side"]), ("src/run.py", 2, "added"))

    def test_check_diff_file_with_body(self):
        code, out, _ = self.check("--diff", str(self.diff), "--body")
        self.assertEqual(code, 0)
        self.assertIn("no-shell: Pass subprocess", out)
        self.assertIn("Pass arguments as a list.", out)

    def test_empty_diff_matches_nothing(self):
        code, out, _ = self.check()
        self.assertEqual(code, 0)
        self.assertIn("No instructions matched.", out)

    def test_findings_exit_one_and_instruction_still_matches(self):
        weak = re.sub(r"skip:\n.*\n", "", SHELL_INSTRUCTION)
        (self.instructions / "no-shell.md").write_text(weak, encoding="utf-8")
        code, out, _ = self.check("--format", "json", stdin=DIFF)
        report = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual([f["code"] for f in report["findings"]], ["untested"])
        self.assertEqual(len(report["matched"]), 1)
        self.assertEqual(self.run_cli("lint", "--instructions", str(self.instructions))[0], 1)

    def test_clean_lint(self):
        code, out, _ = self.run_cli("lint", "--instructions", str(self.instructions))
        self.assertEqual(code, 0)
        self.assertIn("1 instructions checked, 0 findings", out)

    def test_explain(self):
        code, out, _ = self.run_cli("explain", "no-shell", "--instructions", str(self.instructions), stdin=DIFF)
        self.assertEqual(code, 0)
        self.assertIn("src/run.py: applies", out)

    def test_explain_unknown_instruction(self):
        code, _, err = self.run_cli("explain", "no-shel", "--instructions", str(self.instructions))
        self.assertEqual(code, 2)
        self.assertIn("did you mean no-shell?", err)

    def test_bad_input_exits_two(self):
        self.assertEqual(self.check(stdin="not a diff\n")[0], 2)
        self.assertEqual(self.check("--diff", str(self.root / "absent"))[0], 2)
        self.assertEqual(self.run_cli("lint", "--instructions", str(self.root / "absent"))[0], 2)
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(self.run_cli("lint", "--instructions", str(empty))[0], 2)
        self.assertEqual(self.run_cli("check", "--format", "xml")[0], 2)
        self.assertEqual(self.run_cli()[0], 2)


class OutputTests(unittest.TestCase):
    def test_newline_in_a_path_cannot_forge_a_line(self):
        hit = {"path": "x\nFindings:", "line": None, "glob": "**", "side": None,
               "pattern": None, "text": None}
        self.assertNotIn("\n", cli._hit_line(hit))


if __name__ == "__main__":
    unittest.main()
