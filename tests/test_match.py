import re
import threading
import time
import unittest
from unittest import mock

from trigger_based_context_injection import match
from trigger_based_context_injection.diff import FileChange, Line
from trigger_based_context_injection.instructions import Example, Instruction, compile_glob

PY = compile_glob("src/**/*.py")
VENDOR = compile_glob("src/vendor/**")


def instruction(instruction_id="r", **keys):
    for key in ("added", "removed", "unless"):
        if key in keys:
            keys[key] = tuple(re.compile(p) for p in keys[key])
    return Instruction(instruction_id, instruction_id + ".md", "native", **keys)


def change(path, *lines, old=None):
    return FileChange(old or path, path, tuple(Line(*line) for line in lines))


class Matching(unittest.TestCase):
    def test_added_line_hit_is_explained(self):
        found = match.match_instruction(
            instruction(paths=(PY,), added=("eval",)),
            [change("src/a.py", ("added", 3, "eval(x)"), ("removed", 2, "eval(y)"))],
        )
        self.assertEqual(
            found.hits,
            (match.Hit("src/a.py", "src/**/*.py", "added", 3, "eval", "eval(x)"),),
        )

    def test_conditions_do_not_combine_across_files(self):
        changes = [change("src/a.py"), change("doc.txt", ("added", 1, "eval"))]
        self.assertIsNone(match.match_instruction(instruction(paths=(PY,), added=("eval",)), changes))

    def test_failure_reasons(self):
        r = instruction(paths=(PY,), exclude=(VENDOR,), added=("eval",), unless=("# ok",))
        for wanted, item in [
            ("paths", change("a.txt")),
            ("exclude", change("src/vendor/a.py")),
            ("patterns", change("src/a.py", ("added", 1, "x"))),
            ("unless", change("src/a.py", ("added", 1, "eval  # ok"))),
        ]:
            self.assertEqual(match.evaluate_file(r, item).failed, wanted)

    def test_rename_qualifies_by_either_path(self):
        r = instruction(paths=(PY,), exclude=(VENDOR,))
        for old, new, hit in [
            ("src/a.py", "a.txt", "src/a.py"),
            ("src/vendor/a.py", "src/a.py", "src/a.py"),
        ]:
            self.assertEqual(match.match_instruction(r, [change(new, old=old)]).hits[0].path, hit)

    def test_always_needs_a_non_empty_diff(self):
        self.assertIsNone(match.match_instruction(instruction(always=True), []))
        self.assertEqual(match.match_instruction(instruction(always=True), [change("a")]).hits, ())

    def test_sorted_by_id_and_hit(self):
        found = match.match_instructions(
            [instruction("b", added=("x",)), instruction("a", added=("x",))],
            [change("z", ("added", 1, "x")), change("a", ("added", 9, "x"), ("added", 2, "x"))],
        )
        self.assertEqual([m.instruction.id for m in found], ["a", "b"])
        self.assertEqual([(h.path, h.line) for h in found[0].hits], [("a", 2), ("a", 9), ("z", 1)])

    def test_example_change(self):
        item = match.example_change(Example("p: -x", "p", "removed", "x"))
        self.assertEqual(item, change("p", ("removed", 1, "x")))
        self.assertEqual(match.example_change(Example("p", "p", None, None)).lines, ())


class Backtracking(unittest.TestCase):
    BAD = r"^(a+)+$"
    LINE = "a" * 40 + "!"

    def run_bad(self):
        return match.match_instruction(instruction(added=(self.BAD,)), [change("a", ("added", 1, self.LINE))])

    @unittest.skipUnless(hasattr(match.signal, "setitimer"), "needs setitimer")
    def test_runaway_search_is_stopped(self):
        before = match.signal.getsignal(match.signal.SIGVTALRM)
        with mock.patch.object(match, "SEARCH_BUDGET", 0.05):
            with self.assertRaisesRegex(match.MatchError, "too long"):
                self.run_bad()
        self.assertEqual(match.signal.getitimer(match.signal.ITIMER_VIRTUAL)[0], 0)
        self.assertEqual(match.signal.getsignal(match.signal.SIGVTALRM), before)

    def test_risky_pattern_is_refused_off_the_main_thread(self):
        errors = []

        def target():
            try:
                self.run_bad()
            except match.MatchError as error:
                errors.append(str(error))

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(10)
        self.assertIn("nests unbounded repeats", errors[0])

    def test_risk_shapes(self):
        for source in (self.BAD, r"(\w+\s?)*$", r"(?:.*)*x", r"((ab)*c*)+"):
            self.assertTrue(match._is_risky(source, 0), source)
        for source in (r"(\w+\.)+\w+", r"a+b+", r"(ab)+", r"\bfoo\(.*=True", r"(a+){3}"):
            self.assertFalse(match._is_risky(source, 0), source)


class Deadline(unittest.TestCase):
    def test_slow_searches_share_one_time_limit(self):
        slow = instruction("slow", added=("[a-z]+=",))
        always = instruction("then", always=True)
        lines = tuple(Line("added", n, "a" * 10_000) for n in range(1, 101))
        errors = []
        started = time.monotonic()
        found = match.match_instructions(
            [slow, always], [FileChange("a", "a", lines)], errors, time_limit=0.2
        )
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual([m.instruction.id for m in found], ["then"])
        self.assertIn("not checked", errors[0][1])

if __name__ == "__main__":
    unittest.main()
