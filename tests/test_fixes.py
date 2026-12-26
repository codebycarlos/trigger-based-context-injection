"""One test or more for each fault fixed in 0.2.0."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trigger_based_context_injection import cli, match
from trigger_based_context_injection.diff import DiffError, FileChange, Line, parse_diff
from trigger_based_context_injection.instructions import (
    InstructionError,
    SkippedInstruction,
    compile_glob,
    parse_instruction,
)


def native(front, name="r"):
    return parse_instruction("---\n%s\n---\nb" % front, name, name + ".md")


def foreign(front, format="claude"):
    return parse_instruction("---\n%s\n---\nb" % front, "r", "r.md", format)


def added(text, path="a.py", binary=False):
    return FileChange(path, path, (Line("added", 1, text),), binary)


def applies(instruction, path):
    return match.match_instruction(instruction, [FileChange(path, path)]) is not None


class Folder(unittest.TestCase):
    """Runs the command line in a temporary folder of instructions."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def write(self, name, front):
        (self.folder / name).write_text("---\n%s\n---\n" % front)

    def run_cli(self, *args, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(stdin) if stdin is not None else None):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = cli.main([*args, "--instructions", str(self.folder)])
        return status, out.getvalue(), err.getvalue()


def diff_of(line, path="a.py"):
    return "--- a/%s\n+++ b/%s\n@@ -0,0 +1 @@\n+%s\n" % (path, path, line)


class Unreadable(Folder):
    def test_binary_and_utf16_are_listed_as_not_checked(self):
        self.write("r.md", "added: ['secret']\nallow: ['narrow: x', 'untested: x']")
        for diff in (
            "diff --git a/a.py b/a.py\nindex 1..2 100644\nBinary files a/a.py and b/a.py differ\n",
            diff_of("s\x00e\x00c\x00"),
        ):
            status, out, _ = self.run_cli("check", stdin=diff)
            self.assertIn("Not checked:\n  r: a.py: binary or UTF-16", out)


class ForeignFrontmatter(unittest.TestCase):
    def test_values_that_were_misread(self):
        for front in (
            'paths: [\n  "src/**",  # sources\n  "lib/**"\n]',
            '"paths": ["src/**"]',
            "paths : src/**",
        ):
            self.assertTrue(applies(foreign(front), "src/a.py"), front)
            self.assertFalse(applies(foreign(front), "docs/a.md"), front)
        for front in ("paths: null", "paths: ~"):
            self.assertIsInstance(foreign(front), SkippedInstruction)
        for front in ("paths: |\n  src/**", "paths: >\n  src/**", 'paths: ["src/**"'):
            with self.assertRaises(InstructionError, msg=front):
                foreign(front)
        self.assertTrue(foreign("alwaysApply: true # note", "cursor").always)


class Triggers(unittest.TestCase):
    def test_a_present_but_empty_trigger_is_an_error(self):
        for front in ("paths: ['a']\nadded: []", "paths: []\nadded: ['x']"):
            with self.assertRaisesRegex(InstructionError, "is empty"):
                native(front)

    def test_braces_are_expanded_before_leading_slashes_are_removed(self):
        glob = compile_glob("{/a.py,./b.py}")
        self.assertTrue(glob.matches("a.py") and glob.matches("b.py"))
        for source in ("{a/,b}", "a//b", "{../a,b}"):
            with self.assertRaises(InstructionError):
                compile_glob(source)

    def test_mixed_imported_braces_keep_any_depth(self):
        instruction = foreign('paths: "{src/**,*.md}"')
        self.assertTrue(applies(instruction, "docs/a.md"))
        self.assertFalse(applies(instruction, "docs/a.py"))

    def test_copilot_and_cursor_globs(self):
        copilot = foreign('applyTo: "*.py"', "copilot")
        self.assertTrue(applies(copilot, "a.py"))
        self.assertFalse(applies(copilot, "src/a.py"))
        self.assertTrue(foreign('applyTo: "**/*"', "copilot").always)
        self.assertTrue(foreign("globs: **/*", "cursor").always)

    def test_newer_regex_syntax_is_refused_everywhere(self):
        for pattern in ("fo++", "a{2}+", "(?>a)", "foo(?i)"):
            with self.assertRaisesRegex(InstructionError, "bad regex", msg=pattern):
                native("added: ['%s']" % pattern)
        native(r"added: ['c\+\+', '[*+]+', '\(?>']")

    def test_key_hints(self):
        with self.assertRaisesRegex(InstructionError, "did you mean 'paths'"):
            native("globs: ['a']")
        with self.assertRaisesRegex(InstructionError, "use one of: description"):
            native("zzzz: a")


class Diffs(unittest.TestCase):
    def test_submodule_log_format_is_not_dropped(self):
        changes = parse_diff("Submodule lib 1234abc..5678def:\n  > bump\n")
        self.assertEqual([c.paths for c in changes], [("lib",)])

    def test_custom_prefixes_are_refused(self):
        for header in ("--- old/s/a.py\n+++ new/s/a.py\n", "--- /dev/null\n+++ new/s/a.py\n"):
            with self.assertRaisesRegex(DiffError, "src-prefix"):
                parse_diff("diff --git old/s/a.py new/s/a.py\n" + header + "@@ -0,0 +1 @@\n+x\n")

    def test_huge_hunk_numbers_are_refused(self):
        with self.assertRaises(DiffError):
            parse_diff("--- a/a\n+++ b/a\n@@ -0,0 +%s @@\n+x\n" % ("9" * 5000))


class Slow(Folder):
    def test_long_lines_are_cut_and_reported(self):
        gaps = []
        instruction = native(r"added: ['\s+x']")
        match.match_instructions([instruction], [added(" " * 200_000)], [], gaps)
        self.assertEqual(gaps, [("r", "a.py", match.CUT)])

    def test_one_failing_instruction_leaves_the_others(self):
        self.write("bad.md", "added: ['zz(a|a)*b']\nallow: ['narrow: x', 'untested: x']")
        self.write("good.md", "added: ['zz']\nallow: ['narrow: x', 'untested: x']")
        with mock.patch.object(match, "SEARCH_BUDGET", 0.05):
            status, out, _ = self.run_cli("check", stdin=diff_of("zz" + "a" * 40))
        self.assertEqual(status, 2)
        self.assertIn("good\n", out)
        self.assertRegex(out, "Could not run:\n  bad: pattern")


class Usability(Folder):
    def test_long_matched_lines_are_shortened(self):
        found = match.match_instruction(native("added: ['needle']"), [added("x" * 900 + "needle")])
        self.assertIn("needle", found.hits[0].text)
        self.assertLess(len(found.hits[0].text), 220)

    def test_closed_input_terminal_and_crash_exit_2(self):
        self.write("r.md", "added: ['x']")
        self.assertEqual(self.run_cli("check", stdin=None)[0], 2)
        terminal = io.StringIO()
        terminal.isatty = lambda: True
        with mock.patch("sys.stdin", terminal), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main(["check", "--instructions", str(self.folder)]), 2)
        self.assertIn("pipe a diff", err.getvalue())
        with mock.patch.object(cli, "load_instructions", side_effect=KeyError("boom")):
            self.assertEqual(self.run_cli("check")[0], 2)
        with mock.patch.object(cli, "load_instructions", side_effect=KeyboardInterrupt):
            self.assertEqual(self.run_cli("check")[0], 130)

    def test_explain_says_what_was_tried(self):
        self.write("r.md", "paths: ['*.sql']\nadded: ['drop']")
        _, out, _ = self.run_cli("explain", "r", stdin=diff_of("x", "db/x.sql"))
        self.assertIn("db/x.sql matches none of: *.sql", out)
        _, out, _ = self.run_cli("explain", "r", stdin=diff_of("x", "x.sql"))
        self.assertIn("none of 1 added lines match: drop", out)

    def test_version(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["--version"]), 0)
        self.assertIn("0.2.0", out.getvalue())


if __name__ == "__main__":
    unittest.main()
