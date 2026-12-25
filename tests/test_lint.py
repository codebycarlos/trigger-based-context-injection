import re
import unittest

from trigger_based_context_injection import lint
from trigger_based_context_injection.rules import BrokenRule, Rule, RuleSet, compile_glob, parse_example


def rule(paths=(), added=(), removed=(), match=(), skip=(), **extra):
    extra.setdefault("format", "native")
    return Rule(
        id=extra.pop("id", "r"),
        file=".rules/r.md",
        paths=tuple(compile_glob(p) for p in paths),
        added=tuple(re.compile(p) for p in added),
        removed=tuple(re.compile(p) for p in removed),
        match=tuple(parse_example(e) for e in match),
        skip=tuple(parse_example(e) for e in skip),
        **extra,
    )


def good(**changes):
    values = dict(
        paths=["src/**/*.py"],
        added=[r"shell=True"],
        match=["src/a.py: run(c, shell=True)", "src/b/c.py: call(x, shell=True)"],
        skip=["src/a.py: run(['ls'])"],
    )
    values.update(changes)
    return rule(**values)


def codes(findings):
    return sorted({f.code for f in findings})


class LintTest(unittest.TestCase):
    def test_good_rule_is_clean(self):
        self.assertEqual(lint.lint_rule(good()), ())

    def test_catch_all_glob_is_broad_only_without_patterns(self):
        for source in ("**", "**/*", "*/**", "**/**", "{**,zz}", "**/*.*"):
            self.assertEqual(codes(lint.check_broad(rule(paths=[source]))), ["broad"])
        self.assertEqual(lint.check_broad(rule(paths=["**"], added=["shell=True"])), ())

    def test_broad_patterns(self):
        for source in (r"", r"x*", r"\w", r"\s*"):
            self.assertEqual(codes(lint.check_broad(rule(added=[source]))), ["broad"], source)
        self.assertEqual(codes(lint.check_broad(rule(removed=[r"."]))), ["broad"])

    def test_specific_patterns_are_not_broad(self):
        for source in (r"\bimport\b", r"\breturn\b", r"\bconsole\.log\(", r"TODO"):
            self.assertEqual(lint.check_broad(rule(added=[source])), (), source)

    def test_broad_share_is_strictly_over_the_threshold(self):
        corpus, lint.CORPUS = lint.CORPUS, ("a", "b", "b", "b", "b")
        try:
            self.assertEqual(lint.check_broad(rule(added=["a"])), ())
            self.assertEqual(len(lint.check_broad(rule(added=["b"]))), 1)
        finally:
            lint.CORPUS = corpus

    def test_unexercised_glob_and_pattern_are_narrow(self):
        findings = lint.check_narrow(good(paths=["src/**/*.py", "lib/*.py"], removed=["shell=True"]))
        self.assertEqual(len(findings), 2)
        self.assertEqual(codes(findings), ["narrow"])

    def test_untested(self):
        one = "src/a.py: run(c, shell=True)"
        self.assertEqual(len(lint.check_untested(good(match=[one, one], skip=[]))), 2)
        self.assertEqual(lint.check_untested(rule(always=True)), ())

    def test_imported_rules_need_no_examples(self):
        self.assertEqual(lint.lint_rule(rule(paths=["src/**"], format="cursor")), ())

    def test_failed_examples(self):
        findings = lint.check_examples(
            good(match=["docs/a.py: shell=True"], skip=["src/a.py: shell=True"])
        )
        self.assertEqual(len(findings), 2)
        self.assertEqual(codes(findings), ["failed"])

    def test_allow_silences_only_allowable_codes(self):
        silenced = good(skip=[], allow=(("untested", "reason"),))
        self.assertEqual(lint.lint_rule(silenced), ())
        failing = good(skip=["src/a.py: shell=True"], allow=(("failed", "reason"),))
        self.assertEqual(codes(lint.lint_rule(failing)), ["failed"])

    def test_broken_rules_are_invalid_and_findings_sorted(self):
        ruleset = RuleSet(
            rules=(good(id="b", skip=[]),),
            broken=(BrokenRule("z", "z.md", "bad"), BrokenRule("a", "a.md", "bad")),
        )
        found = [(f.id, f.code) for f in lint.lint_rules(ruleset)]
        self.assertEqual(found, [("a", "invalid"), ("b", "untested"), ("z", "invalid")])


if __name__ == "__main__":
    unittest.main()
