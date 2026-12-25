import os
import tempfile
import unittest
from pathlib import Path

from rulematch import lint
from rulematch.diff import parse_diff
from rulematch.match import MatchError
from rulematch.rules import RuleError, compile_glob, load_rules, parse_rule

RULE = "---\npaths: ['src/**']\n---\nbody\n"


def native(front):
    return parse_rule("---\n%s\n---\nb" % front, "r", "r.md")


def codes(front):
    return sorted({f.code for f in lint.lint_rule(native(front))})


class ImportedGlobTests(unittest.TestCase):
    def test_quotes_and_comments(self):
        for front, expected in (
            ('paths: "src/**", "lib/**"', ["src/**", "lib/**"]),
            ('paths:\n  - "src/**"  # app', ["src/**"]),
            ('paths: ["src/**"] # app', ["src/**"]),
            ("paths: src/** # app", ["src/**"]),
            ('paths: "src/**,lib/**"', ["src/**", "lib/**"]),
        ):
            rule = parse_rule("---\n%s\n---\nb" % front, "r", "r", "claude")
            self.assertEqual([g.source for g in rule.paths], expected, front)

    def test_dot_slash(self):
        self.assertTrue(compile_glob("./src/**").matches("src/a.py"))


class LoaderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name)
        self.rules = self.top / "rules"
        self.rules.mkdir()
        (self.rules / "local.md").write_text(RULE)
        (self.top / "shared").mkdir()
        (self.top / "shared" / "s.md").write_text(RULE)

    def broken(self):
        loaded = load_rules([self.rules])
        self.assertEqual([r.id for r in loaded.rules], ["local"])
        return [b.id for b in loaded.broken]

    def test_outside_links_are_reported_not_read(self):
        (self.rules / "shared").symlink_to(self.top / "shared")
        (self.rules / "x.md").symlink_to(self.top / "shared" / "s.md")
        self.assertEqual(self.broken(), ["shared/", "x"])

    def test_inside_link_is_read(self):
        (self.rules / "again.md").symlink_to(self.rules / "local.md")
        self.assertEqual(len(load_rules([self.rules]).rules), 2)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs FIFOs")
    def test_fifo(self):
        os.mkfifo(self.rules / "r.md")
        self.assertEqual(self.broken(), ["r"])

    def test_crashing_rules_are_only_broken(self):
        (self.rules / "a.md").write_text("---\npaths: ['%s']\n---\n" % ("{a}" * 1200))
        (self.rules / "b.md").write_text("---\nadded: ['(?a)(?u)x']\n---\n")
        self.assertEqual(self.broken(), ["a", "b"])


class SlowInputTests(unittest.TestCase):
    def test_glob_does_not_backtrack(self):
        self.assertFalse(compile_glob("*a" * 12 + "*b").matches("a" * 80))
        self.assertFalse(compile_glob("**/a/" * 12 + "b").matches("a/" * 80 + "c"))

    def test_glob_length(self):
        with self.assertRaises(RuleError):
            compile_glob("a" * 501)

    def test_lint_search_is_stopped(self):
        rule = native("added: ['(a+)+$']\nmatch: ['a.py: %s!']" % ("a" * 40))
        with self.assertRaises(MatchError):
            lint.check_narrow(rule)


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


class WeakTriggerTests(unittest.TestCase):
    EXAMPLES = "\nmatch: ['src/a.py: eval', 'src/b.py: eval']\nskip: ['a.py: z']"

    def test_unless_and_exclude(self):
        self.assertEqual(codes("added: ['eval']\nunless: ['[ .=(]']" + self.EXAMPLES), ["narrow"])
        front = "paths: ['src/**']\nexclude: ['src/*/**']\nadded: ['eval']"
        self.assertEqual(codes(front + self.EXAMPLES), ["narrow"])
        front = "paths: ['src/**']\nexclude: ['src/vendor/**']\nadded: ['eval']"
        self.assertEqual(codes(front + self.EXAMPLES), [])

    def test_patterns_together(self):
        rule = native("added: ['=', '^import ', ':$', '[.]', '[{}]', '^\\s+(if|for|return)\\b']")
        self.assertEqual([f.code for f in lint.check_broad(rule)], ["broad"])

    def test_good_triggers_pass(self):
        for front in (
            "paths: ['**/Makefile']\nadded: ['^ +']",
            "paths: ['**/*.md']\nadded: ['^$']",
        ):
            self.assertEqual(lint.check_broad(native(front)), (), front)


if __name__ == "__main__":
    unittest.main()
