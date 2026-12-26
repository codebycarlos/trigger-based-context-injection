"""Behaviour that must survive refactoring and speed-ups."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trigger_based_context_injection import cli, lint, match
from trigger_based_context_injection.diff import FileChange, Line
from trigger_based_context_injection.instructions import parse_instruction


def native(front):
    return parse_instruction("---\n%s\n---\nb" % front, "r", "r.md")


def change(*texts, side="added", old="a.py", new="a.py"):
    return FileChange(old, new, tuple(Line(side, n, t) for n, t in enumerate(texts, 1)))


class Semantics(unittest.TestCase):
    def test_every_unless_entry_cancels(self):
        instruction = native("added: ['x']\nunless: ['first', 'second']")
        self.assertIsNone(match.match_instruction(instruction, [change("x second")]))

    def test_unless_cancels_only_its_own_line(self):
        instruction = native("added: ['x']\nunless: ['ok']")
        found = match.match_instruction(instruction, [change("x ok", "x")])
        self.assertEqual([hit.line for hit in found.hits], [2])

    def test_every_exclude_entry_counts(self):
        instruction = native("paths: ['**']\nexclude: ['one/**', 'two/**']")
        self.assertIsNone(match.match_instruction(instruction, [change(old="two/a", new="two/a")]))

    def test_exclude_is_tested_on_the_path_that_matched(self):
        instruction = native("paths: ['src/**']\nexclude: ['src/vendor/**']")
        moved_in = change(old="lib/a", new="src/vendor/a")
        moved_out = change(old="src/a", new="src/vendor/a")
        self.assertIsNone(match.match_instruction(instruction, [moved_in]))
        self.assertIsNotNone(match.match_instruction(instruction, [moved_out]))

    def test_removed_alone_is_a_trigger(self):
        instruction = native("removed: ['assert']")
        found = match.match_instruction(instruction, [change("assert x", side="removed")])
        self.assertEqual(found.hits[0].side, "removed")

    def test_combined_patterns_are_limited(self):
        patterns = [
            r"[{}]$", r":$", r"\breturn\b", r"^import ", r"^from ", r"=>", r"^const ",
            r"\bdef\b", r"^<|</", r"^\s*(if|for)\b",
        ]
        front = "added: [%s]" % ", ".join("'%s'" % p for p in patterns)
        details = [f.detail for f in lint.check_broad(native(front))]
        self.assertTrue(any("together" in d for d in details), details)

    def test_watchdog_does_not_add_up_separate_searches(self):
        dog = match._Watchdog()
        dog.armed = True
        pattern = native("added: ['x']").added[0]
        for _ in range(4):
            dog.run(pattern, lambda: dog.tick(0, None))


class CommandLine(unittest.TestCase):
    def test_default_folder_and_reasons_in_text(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        Path(".instructions").mkdir()
        Path(".instructions/r.md").write_text("---\npaths: ['*.py']\nadded: ['eval']\n---\n")
        diff = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1 @@\n+eval(x)\n"
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(diff)), contextlib.redirect_stdout(out):
            cli.main(["check"])
        self.assertIn("a.py:1  (glob *.py, added line matches eval)", out.getvalue())
        self.assertIn("eval(x)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
