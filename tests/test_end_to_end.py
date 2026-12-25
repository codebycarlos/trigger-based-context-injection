"""Runs the command line over the invented instructions and diffs in examples/."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTRUCTIONS = "examples/instructions"
ALWAYS = "review/describe-the-change"

# diff name -> the instruction ids that apply besides the `always` instruction
EXPECTED = {
    "backend": [
        "python/no-bare-except",
        "python/no-mutable-default",
        "python/no-print",
        "python/no-shell-true",
    ],
    "frontend": ["web/no-focused-tests", "web/no-inner-html"],
    "data": ["data/destructive-sql", "data/migration-review"],
    "ops": ["ops/pin-base-image", "security/no-private-key"],
    "tests-cleanup": ["python/removed-assertion"],
    "docs-only": [],
}


def run(*args, stdin=""):
    return subprocess.run(
        [sys.executable, "-m", "trigger_based_context_injection", *args],
        cwd=str(ROOT),
        input=stdin,
        capture_output=True,
        text=True,
        timeout=60,
    )


def diff_path(name):
    return "examples/diffs/%s.diff" % name


class EndToEnd(unittest.TestCase):
    def report(self, *args, code=0, stdin=""):
        result = run(*args, "--format", "json", stdin=stdin)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def check(self, name):
        report = self.report("check", "--instructions", INSTRUCTIONS, "--diff", diff_path(name))
        return {match["id"]: match for match in report["matched"]}, report

    def test_each_diff_matches_exactly_its_instructions(self):
        for name, ids in EXPECTED.items():
            with self.subTest(diff=name):
                matched, report = self.check(name)
                self.assertEqual(list(matched), sorted(ids + [ALWAYS]))
                self.assertEqual(report["findings"], [])
                self.assertEqual(report["version"], 1)

    def test_why_names_the_file_line_and_pattern(self):
        matched, _ = self.check("backend")
        shell = matched["python/no-shell-true"]
        # The excluded vendor file and the `# shell-ok` line do not count.
        self.assertEqual(shell["total"], 1)
        self.assertEqual(
            shell["why"],
            [{
                "path": "src/jobs/run.py",
                "glob": "src/**/*.py",
                "side": "added",
                "line": 7,
                "pattern": r"\bsubprocess\.\w+\(.*shell=True",
                "text": "        return subprocess.run(cmd, shell=True)",
            }],
        )
        self.assertEqual(matched[ALWAYS]["why"], [])

    def test_removed_line_uses_the_old_number(self):
        matched, _ = self.check("tests-cleanup")
        hit = matched["python/removed-assertion"]["why"][0]
        self.assertEqual((hit["side"], hit["line"]), ("removed", 3))

    def test_path_only_instruction_sees_a_rename_out_of_its_folder(self):
        matched, _ = self.check("data")
        hits = matched["data/migration-review"]["why"]
        self.assertEqual(
            [hit["path"] for hit in hits],
            ["migrations/0006_tags.sql", "migrations/0007_drop_drafts.sql"],
        )
        for hit in hits:
            self.assertIsNone(hit["line"])
            self.assertIsNone(hit["pattern"])

    def test_stdin_and_empty_diff(self):
        text = (ROOT / diff_path("frontend")).read_text()
        piped = self.report("check", "--instructions", INSTRUCTIONS, stdin=text)
        self.assertEqual(len(piped["matched"]), len(EXPECTED["frontend"]) + 1)
        empty = self.report("check", "--instructions", INSTRUCTIONS, stdin="")
        self.assertEqual(empty["matched"], [])

    def test_text_output_and_body(self):
        result = run("check", "--instructions", INSTRUCTIONS, "--diff", diff_path("ops"), "--body")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("security/no-private-key", result.stdout)
        self.assertIn("Remove the key and rotate it.", result.stdout)

    def test_example_instructions_lint_clean(self):
        report = self.report("lint", "--instructions", INSTRUCTIONS)
        self.assertEqual(report["findings"], [])

    def test_each_weak_instruction_gets_its_own_code(self):
        report = self.report("lint", "--instructions", "examples/weak-instructions", code=1)
        self.assertEqual(
            {(finding["id"], finding["code"]) for finding in report["findings"]},
            {(code, code) for code in ("broad", "failed", "invalid", "narrow", "untested")},
        )

    def test_explain_shows_the_instruction(self):
        result = run(
            "explain", "python/no-shell-true", "--instructions", INSTRUCTIONS, "--diff", diff_path("backend")
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("src/jobs/run.py", result.stdout)
        self.assertIn("src/vendor/shim.py", result.stdout)

    def test_usage_errors_exit_2(self):
        self.assertEqual(run("check", "--instructions", "examples/absent").returncode, 2)
        self.assertEqual(run("check", "--instructions", INSTRUCTIONS, stdin="not a diff\n").returncode, 2)


if __name__ == "__main__":
    unittest.main()
