import os
import tempfile
import unittest
from pathlib import Path

from trigger_based_context_injection import lint
from trigger_based_context_injection.diff import parse_diff
from trigger_based_context_injection.match import MatchError
from trigger_based_context_injection.instructions import InstructionError, compile_glob, load_instructions, parse_instruction

INSTRUCTION = "---\npaths: ['src/**']\n---\nbody\n"


def native(front):
    return parse_instruction("---\n%s\n---\nb" % front, "r", "r.md")


def codes(front):
    return sorted({f.code for f in lint.lint_instruction(native(front))})


class ImportedGlobTests(unittest.TestCase):
    def test_quotes_and_comments(self):
        for front, expected in (
            ('paths: "src/**", "lib/**"', ["src/**", "lib/**"]),
            ('paths:\n  - "src/**"  # app', ["src/**"]),
            ('paths: ["src/**"] # app', ["src/**"]),
            ("paths: src/** # app", ["src/**"]),
            ('paths: "src/**,lib/**"', ["src/**", "lib/**"]),
        ):
            instruction = parse_instruction("---\n%s\n---\nb" % front, "r", "r", "claude")
            self.assertEqual([g.source for g in instruction.paths], expected, front)

    def test_claude_glob_without_a_slash_matches_at_any_depth(self):
        instruction = parse_instruction("---\npaths: ['*.md']\n---\nb", "r", "r", "claude")
        self.assertTrue(instruction.paths[0].matches("docs/a.md"))
        instruction = parse_instruction("---\npaths: ['/*.md']\n---\nb", "r", "r", "claude")
        self.assertFalse(instruction.paths[0].matches("docs/a.md"))

    def test_dot_slash(self):
        self.assertTrue(compile_glob("./src/**").matches("src/a.py"))


class LoaderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name)
        self.instructions = self.top / "instructions"
        self.instructions.mkdir()
        (self.instructions / "local.md").write_text(INSTRUCTION)
        (self.top / "shared").mkdir()
        (self.top / "shared" / "s.md").write_text(INSTRUCTION)

    def broken(self):
        loaded = load_instructions([self.instructions])
        self.assertEqual([r.id for r in loaded.instructions], ["local"])
        return [b.id for b in loaded.broken]

    def test_outside_links_are_reported_not_read(self):
        (self.instructions / "shared").symlink_to(self.top / "shared")
        (self.instructions / "x.md").symlink_to(self.top / "shared" / "s.md")
        self.assertEqual(self.broken(), ["shared/", "x"])

    def test_inside_link_is_read(self):
        (self.instructions / "again.md").symlink_to(self.instructions / "local.md")
        self.assertEqual(len(load_instructions([self.instructions]).instructions), 2)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs FIFOs")
    def test_fifo(self):
        os.mkfifo(self.instructions / "r.md")
        self.assertEqual(self.broken(), ["r"])

    def test_crashing_instructions_are_only_broken(self):
        (self.instructions / "a.md").write_text("---\npaths: ['%s']\n---\n" % ("{a}" * 1200))
        (self.instructions / "b.md").write_text("---\nadded: ['(?a)(?u)x']\n---\n")
        self.assertEqual(self.broken(), ["a", "b"])


class LinkedDirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name).resolve()
        (self.top / "real" / "instructions").mkdir(parents=True)
        (self.top / "real" / "instructions" / "a.md").write_text(INSTRUCTION)
        (self.top / "project").mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top / "project")

    def test_linked_folder_is_refused(self):
        Path(".instructions").symlink_to(self.top / "real" / "instructions")
        for given in (".instructions", ".instructions/", "../project/.instructions", self.top / "project" / ".instructions"):
            with self.assertRaisesRegex(InstructionError, "symlink", msg=given):
                load_instructions([Path(given)])

    def test_linked_parent_is_refused(self):
        Path(".claude").symlink_to(self.top / "real")
        with self.assertRaisesRegex(InstructionError, "symlink"):
            load_instructions([Path(".claude/rules")])

    def test_link_above_the_project_is_allowed(self):
        (self.top / "alias").symlink_to(self.top / "real")
        self.assertEqual(len(load_instructions([self.top / "alias" / "instructions"]).instructions), 1)

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid(), "needs a non-root Unix user")
    def test_unreadable_subfolder_is_an_error(self):
        locked = self.top / "real" / "instructions" / "locked"
        locked.mkdir(mode=0)
        self.addCleanup(locked.chmod, 0o700)
        with self.assertRaisesRegex(InstructionError, "cannot read"):
            load_instructions([self.top / "real" / "instructions"])


class SlowInputTests(unittest.TestCase):
    def test_glob_does_not_backtrack(self):
        self.assertFalse(compile_glob("*a" * 12 + "*b").matches("a" * 80))
        self.assertFalse(compile_glob("**/a/" * 12 + "b").matches("a/" * 80 + "c"))

    def test_glob_length(self):
        with self.assertRaises(InstructionError):
            compile_glob("a" * 501)

    def test_lint_search_is_stopped(self):
        instruction = native("added: ['(a+)+$']\nmatch: ['a.py: %s!']" % ("a" * 40))
        with self.assertRaises(MatchError):
            lint.check_narrow(instruction)


class DiffTests(unittest.TestCase):
    def paths(self, text):
        return [(c.old_path, c.new_path) for c in parse_diff(text)]

    def test_noprefix(self):
        self.assertEqual(
            self.paths("diff --git b/new.py b/new.py\nnew file mode 100644\n"
                       "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+x\n"),
            [(None, "b/new.py")],
        )
        self.assertEqual(
            self.paths("diff --git i/old.py i/old.py\ndeleted file mode 100644\n"
                       "--- i/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"),
            [("i/old.py", None)],
        )
        self.assertEqual(
            self.paths("diff --git a/f.py b/f.py\nsimilarity index 50%\nrename from a/f.py\n"
                       "rename to b/f.py\n--- a/f.py\n+++ b/f.py\n@@ -1 +1 @@\n-x\n+y\n"),
            [("a/f.py", "b/f.py")],
        )

    def test_bom(self):
        change = parse_diff("--- a/f\n+++ b/f\n@@ -0,0 +1 @@\n+\ufeffimport os\n")[0]
        self.assertEqual(change.lines[0].text, "import os")

    def test_commit_message_is_not_a_diff(self):
        mail = ("From %s Mon Sep 17 00:00:00 2001\nSubject: x\n\n--- a/evil\n+++ b/evil\n"
                "@@ -1 +1 @@\n-a\n+b\n---\n f | 1 +\n\n"
                "diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+b\n-- \n2.0\n\n") % ("1" * 40)
        self.assertEqual(self.paths(mail * 2), [("f", "f")] * 2)

    def mail(self, message, patch, stat=True):
        stat_block = "---\n f | 2 +-\n 1 file changed\n create mode 100644 f\n\n" if stat else "\n"
        return "From %s Mon Sep 17 00:00:00 2001\nSubject: x\n\n%s\n%s%s-- \n2.0\n\n" % (
            "1" * 40, message, stat_block, patch)

    PATCH = "diff --git a/f b/f\nindex 1..2 100644\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+b\n"

    def test_diff_git_line_quoted_in_a_message(self):
        for stat in (True, False):
            mail = self.mail("see:\ndiff --git a/evil b/evil\nquoted", self.PATCH, stat)
            self.assertEqual(self.paths(mail), [("f", "f")], stat)

    def test_whole_diff_quoted_in_a_message(self):
        mail = self.mail(self.PATCH.replace("a/f", "a/evil").replace("b/f", "b/evil"), self.PATCH)
        self.assertEqual(self.paths(mail), [("f", "f")])

    def test_binary_patch_does_not_run_into_the_next_message(self):
        binary = "diff --git a/i b/i\nindex 1..2 100644\nGIT binary patch\nliteral 1\nIc$@\n\n"
        second = self.mail("diff --git a/evil b/evil\nindex 1..2\n", self.PATCH)
        self.assertEqual(self.paths(self.mail("m", binary) + second), [("i", "i"), ("f", "f")])


class WeakTriggerTests(unittest.TestCase):
    EXAMPLES = "\nmatch: ['src/a.py: eval', 'src/b.py: eval']\nskip: ['a.py: z']"

    def test_unless_and_exclude(self):
        self.assertEqual(codes("added: ['eval']\nunless: ['[ .=(]']" + self.EXAMPLES), ["narrow"])
        front = "paths: ['src/**']\nexclude: ['src/*/**']\nadded: ['eval']"
        self.assertEqual(codes(front + self.EXAMPLES), ["narrow"])
        front = "paths: ['src/**']\nexclude: ['src/vendor/**']\nadded: ['eval']"
        self.assertEqual(codes(front + self.EXAMPLES), [])

    def test_patterns_together(self):
        instruction = native("added: ['=', '^import ', ':$', '[.]', '[{}]', '^\\s+(if|for|return)\\b']")
        self.assertEqual([f.code for f in lint.check_broad(instruction)], ["broad"])

    def test_good_triggers_pass(self):
        for front in (
            "paths: ['**/Makefile']\nadded: ['^ +']",
            "paths: ['**/*.md']\nadded: ['^$']",
        ):
            self.assertEqual(lint.check_broad(native(front)), (), front)


if __name__ == "__main__":
    unittest.main()
