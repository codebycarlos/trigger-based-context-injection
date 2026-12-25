import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trigger_based_context_injection import cli, match
from trigger_based_context_injection.diff import DiffError, FileChange, Line, parse_path_list
from trigger_based_context_injection.instructions import InstructionError, parse_instruction
from trigger_based_context_injection.lint import lint_instruction


def instruction(front):
    return parse_instruction("---\n%s\n---\nBody\n" % front, "r", "r.md")


def change(path, *added, removed=()):
    lines = [Line("added", n, text) for n, text in enumerate(added, 1)]
    lines += [Line("removed", n, text) for n, text in enumerate(removed, 1)]
    return FileChange(path, path, tuple(lines))


def found(front, *changes):
    return match.match_instruction(instruction(front), changes)


class WholeFile(unittest.TestCase):
    def test_pattern_spans_lines_and_reports_where_it_starts(self):
        front = r"added_text: ['except\b.*:\n\s*pass']"
        hit = found(front, change("a.py", "try:", "except OSError:", "    pass")).hits[0]
        self.assertEqual((hit.line, hit.text, hit.side), (2, "except OSError:", "added"))

    def test_sides_are_searched_separately(self):
        front = r"removed_text: ['one\ntwo']"
        self.assertIsNone(found(front, change("a.py", "one", "two")))
        self.assertIsNotNone(found(front, change("a.py", removed=("one", "two"))))

    def test_a_side_with_no_lines_is_not_searched(self):
        self.assertIsNone(found("added_text: ['^$']", change("a.py")))

    def test_multiline_flag(self):
        item = change("a.py", "x", "import os")
        self.assertIsNone(found("added_text: ['^import']", item))
        self.assertIsNotNone(found("added_text: ['^import']\nflags: [multiline]", item))

    def test_ascii_flag(self):
        item = change("a.py", "é")
        self.assertIsNotNone(found(r"added: ['\w']", item))
        self.assertIsNone(found("added: ['\\w']\nflags: [ascii]", item))

    def test_unless_cancels_one_match_and_the_search_goes_on(self):
        front = "added_text: ['open\\(\\n']\nunless: ['# ok']"
        self.assertIsNone(found(front, change("a.py", "open(  # ok", ")")) )
        hit = found(front + "\nflags: [multiline]", change("a.py", "open(", ")", "open(", ")"))
        self.assertEqual(hit.hits[0].line, 1)
        front = "added_text: ['open\\(']\nunless: ['# ok']"
        self.assertEqual(found(front, change("a.py", "open(  # ok", "open(")).hits[0].line, 2)

    def test_unknown_flag(self):
        with self.assertRaisesRegex(InstructionError, "unknown flag"):
            instruction("added: ['x']\nflags: [dotall]")

    def test_slow_pattern_is_stopped(self):
        with mock.patch.object(match, "SEARCH_BUDGET", 0.05):
            with self.assertRaises(match.MatchError):
                found("added_text: ['(a|a)*b']", change("a.py", "a" * 60))


class Alternatives(unittest.TestCase):
    FRONT = "any_change: ['db/**']\npaths: ['**/*.py']\nadded: ['DROP']"

    def test_either_side_is_enough(self):
        self.assertIsNotNone(found(self.FRONT, change("db/a.sql")))
        self.assertIsNotNone(found(self.FRONT, change("src/a.py", "DROP")))
        self.assertIsNone(found(self.FRONT, change("src/a.py", "keep")))
        self.assertIsNone(found(self.FRONT, change("src/a.txt", "DROP")))

    def test_exclude_limits_both(self):
        front = self.FRONT + "\nexclude: ['db/seed/**']"
        self.assertIsNone(found(front, change("db/seed/a.sql")))

    def test_needs_a_pattern(self):
        with self.assertRaisesRegex(InstructionError, "needs a pattern"):
            instruction("paths: ['a']\nany_change: ['b']")


class OtherFiles(unittest.TestCase):
    FRONT = "paths: ['src/**']\nunless_changed: ['tests/**']"

    def test_cancelled_by_another_file(self):
        self.assertIsNotNone(found(self.FRONT, change("src/a.py")))
        self.assertIsNone(found(self.FRONT, change("src/a.py"), change("tests/test_a.py")))

    def test_trace(self):
        both = [change("src/a.py"), change("tests/t.py")]
        trace = match.evaluate_file(instruction(self.FRONT), both[0], both)
        self.assertEqual(trace.failed, "others")


class EmptyDiff(unittest.TestCase):
    def test_only_when_asked(self):
        self.assertIsNone(found("always: true"))
        self.assertIsNotNone(found("always: true\nempty_diff: true"))

    def test_needs_always(self):
        with self.assertRaisesRegex(InstructionError, "needs 'always"):
            instruction("paths: ['a']\nempty_diff: true")


class PathList(unittest.TestCase):
    def test_parsing(self):
        changes = parse_path_list('./a.py\r\n\n"caf\\303\\251.py"\na.py\n')
        self.assertEqual([c.new_path for c in changes], ["a.py", "café.py"])
        with self.assertRaises(DiffError):
            parse_path_list("diff --git a/x b/x\n")

    def test_patterns_are_reported_as_unchecked(self):
        changes = parse_path_list("src/a.py\n")
        self.assertTrue(found("paths: ['src/**']\nadded: ['x']", *changes).unchecked)
        self.assertFalse(found("paths: ['src/**']", *changes).unchecked)
        self.assertIsNone(found("paths: ['lib/**']\nadded: ['x']", *changes))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "i").mkdir()
            (root / "i" / "r.md").write_text("---\npaths: ['*.py']\nadded: ['x']\n---\n")
            (root / "list").write_text("a.py\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["check", "--instructions", str(root / "i"), "--format", "json",
                          "--changed-files", str(root / "list")])
        self.assertTrue(json.loads(out.getvalue())["matched"][0]["unchecked"])


class Linting(unittest.TestCase):
    def codes(self, front):
        return [(f.code, f.detail) for f in lint_instruction(instruction(front))]

    def test_multi_line_examples_pass(self):
        front = (
            "any_change: ['db/**']\nadded_text: ['try:\\n\\s*pass']\n"
            'match:\n  - "a.py: try:\\n pass"\n  - db/x.sql\nskip:\n  - "a.py: try:"'
        )
        self.assertEqual(self.codes(front), [])

    def test_weak_new_triggers_are_reported(self):
        codes = self.codes("any_change: ['**']\nadded_text: ['\\n']")
        self.assertIn("broad", [code for code, _ in codes])
        details = " ".join(detail for _, detail in codes)
        self.assertIn("runs of 3", details)
        self.assertIn("glob ** is satisfied by no", details)


if __name__ == "__main__":
    unittest.main()
