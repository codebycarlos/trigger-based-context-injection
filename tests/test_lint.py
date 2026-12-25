import re
import unittest

from trigger_based_context_injection import lint
from trigger_based_context_injection.instructions import BrokenInstruction, Instruction, InstructionSet, compile_glob, parse_example


def instruction(paths=(), added=(), removed=(), match=(), skip=(), **extra):
    extra.setdefault("format", "native")
    return Instruction(
        id=extra.pop("id", "r"),
        file=".instructions/r.md",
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
    return instruction(**values)


def codes(findings):
    return sorted({f.code for f in findings})


class LintTest(unittest.TestCase):
    def test_good_instruction_is_clean(self):
        self.assertEqual(lint.lint_instruction(good()), ())

    def test_catch_all_glob_is_broad_only_without_patterns(self):
        for source in ("**", "**/*", "*/**", "**/**", "{**,zz}", "**/*.*"):
            self.assertEqual(codes(lint.check_broad(instruction(paths=[source]))), ["broad"])
        self.assertEqual(lint.check_broad(instruction(paths=["**"], added=["shell=True"])), ())

    def test_broad_patterns(self):
        for source in (r"", r"x*", r"\w", r"\s*"):
            self.assertEqual(codes(lint.check_broad(instruction(added=[source]))), ["broad"], source)
        self.assertEqual(codes(lint.check_broad(instruction(removed=[r"."]))), ["broad"])

    def test_specific_patterns_are_not_broad(self):
        for source in (r"\bimport\b", r"\breturn\b", r"\bconsole\.log\(", r"TODO"):
            self.assertEqual(lint.check_broad(instruction(added=[source])), (), source)

    def test_broad_share_is_strictly_over_the_threshold(self):
        corpus, lint.CORPUS = lint.CORPUS, ("a", "b", "b", "b", "b")
        try:
            self.assertEqual(lint.check_broad(instruction(added=["a"])), ())
            self.assertEqual(len(lint.check_broad(instruction(added=["b"]))), 1)
        finally:
            lint.CORPUS = corpus

    def test_unexercised_glob_and_pattern_are_narrow(self):
        findings = lint.check_narrow(good(paths=["src/**/*.py", "lib/*.py"], removed=["shell=True"]))
        self.assertEqual(len(findings), 2)
        self.assertEqual(codes(findings), ["narrow"])

    def test_untested(self):
        one = "src/a.py: run(c, shell=True)"
        self.assertEqual(len(lint.check_untested(good(match=[one, one], skip=[]))), 2)
        self.assertEqual(lint.check_untested(instruction(always=True)), ())

    def test_imported_instructions_need_no_examples(self):
        self.assertEqual(lint.lint_instruction(instruction(paths=["src/**"], format="cursor")), ())

    def test_failed_examples(self):
        findings = lint.check_examples(
            good(match=["docs/a.py: shell=True"], skip=["src/a.py: shell=True"])
        )
        self.assertEqual(len(findings), 2)
        self.assertEqual(codes(findings), ["failed"])

    def test_allow_silences_only_allowable_codes(self):
        silenced = good(skip=[], allow=(("untested", "reason"),))
        self.assertEqual(lint.lint_instruction(silenced), ())
        failing = good(skip=["src/a.py: shell=True"], allow=(("failed", "reason"),))
        self.assertEqual(codes(lint.lint_instruction(failing)), ["failed"])

    def test_broken_instructions_are_invalid_and_findings_sorted(self):
        instruction_set = InstructionSet(
            instructions=(good(id="b", skip=[]),),
            broken=(BrokenInstruction("z", "z.md", "bad"), BrokenInstruction("a", "a.md", "bad")),
        )
        found = [(f.id, f.code) for f in lint.lint_instructions(instruction_set)]
        self.assertEqual(found, [("a", "invalid"), ("b", "untested"), ("z", "invalid")])


if __name__ == "__main__":
    unittest.main()
