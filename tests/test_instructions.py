import tempfile
import unittest
from pathlib import Path

from trigger_based_context_injection.instructions import (
    InstructionError,
    SkippedInstruction,
    compile_glob,
    detect_format,
    load_instructions,
    parse_example,
    parse_foreign_frontmatter,
    parse_frontmatter,
    parse_instruction,
    split_frontmatter,
)

SPEC_INSTRUCTION = r"""---
description: Pass subprocess arguments as a list
paths: ['src/**/*.py']
exclude: ['src/vendor/**']
added: ['\bsubprocess\.\w+\(.*shell=True']
unless: ['# shell-ok']
# a comment
match:
  - 'src/a.py: subprocess.run(cmd, shell=True)'
  - 'src/jobs/b.py: subprocess.call(x, shell=True)'
skip:
  - 'src/a.py: subprocess.run(["ls"])'
allow:
  - broad: reviewed by hand
---
Pass arguments as a list.
"""


def instruction(front, format="native"):
    return parse_instruction("---\n%s\n---\nbody\n" % front, "r", "r.md", format)


class FrontmatterTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(split_frontmatter("---\r\na: b\r\n---\r\nx\r\n"), ("a: b", "x\n"))
        self.assertEqual(split_frontmatter("x\n"), ("", "x\n"))
        with self.assertRaises(InstructionError):
            split_frontmatter("---\na: b\n")

    def test_values(self):
        parsed = parse_frontmatter(
            "description: \"a\\tb\"\nalways: true\npaths: ['it''s', \"x,y\", z]\nadded:\n- '\\d+'"
        )
        self.assertEqual(parsed["description"], "a\tb")
        self.assertIs(parsed["always"], True)
        self.assertEqual(parsed["paths"], ["it's", "x,y", "z"])
        self.assertEqual(parsed["added"], [r"\d+"])

    def test_errors(self):
        for bad in (
            "description: a\ndescription: b",
            "paths:",
            "paths: [a",
            "paths: ['a' 'b']",
            "description: 'open",
            "description: |",
            "description: a # trailing",
            "  description: a",
            "paths:\n  - a\n - b",
        ):
            with self.subTest(bad=bad), self.assertRaises(InstructionError):
                parse_frontmatter(bad)
        with self.assertRaisesRegex(InstructionError, "did you mean 'paths'"):
            parse_frontmatter("path: x")

    def test_foreign_is_lenient(self):
        parsed = parse_foreign_frontmatter(
            "globs: *.ts,src/**\nalwaysApply: false\nother:\n  nested: 1\nlist:\n  - 'a'"
        )
        self.assertEqual(parsed["globs"], "*.ts,src/**")
        self.assertIs(parsed["alwaysApply"], False)
        self.assertEqual(parsed["list"], ["a"])


class GlobTests(unittest.TestCase):
    def test_matching(self):
        cases = {
            "src/**/*.py": (["src/a.py", "src/b/c/a.py"], ["a.py", "x/src/a.py", "src/a.PY"]),
            "src/**": (["src/a", "src/b/c"], ["src", "srcx/a"]),
            "*.md": (["a.md", ".h.md"], ["d/a.md"]),
            "**/x": (["x", "a/b/x"], ["ax"]),
            "a?[1].{js,{ts,tsx}}": (["ab[1].js", "ab[1].tsx"], ["a/[1].js", "ab1.js"]),
            "**": (["a", "a/b"], []),
        }
        for source, (yes, no) in cases.items():
            glob = compile_glob(source)
            self.assertEqual(glob.source, source)
            for path in yes:
                self.assertTrue(glob.matches(path), (source, path))
            for path in no:
                self.assertFalse(glob.matches(path), (source, path))

    def test_bad(self):
        for bad in ("", "src/", "a{b", "a}b", "{a,b}" * 12):
            with self.subTest(bad=bad), self.assertRaises(InstructionError):
                compile_glob(bad)


class ExampleTests(unittest.TestCase):
    def test_forms(self):
        cases = {
            "a.py": ("a.py", None, None),
            "a.py:   x: y": ("a.py", "added", "  x: y"),
            "a.py: -gone": ("a.py", "removed", "gone"),
            "a.py: +-flag": ("a.py", "added", "-flag"),
            "a.py: ++i": ("a.py", "added", "+i"),
        }
        for raw, expected in cases.items():
            found = parse_example(raw)
            self.assertEqual((found.path, found.side, found.text), expected, raw)
        with self.assertRaises(InstructionError):
            parse_example(": x")


class InstructionTests(unittest.TestCase):
    def test_spec_instruction(self):
        found = parse_instruction(SPEC_INSTRUCTION, "no-shell-true", "f.md")
        self.assertEqual(found.body, "Pass arguments as a list.\n")
        self.assertTrue(found.added[0].search("subprocess.run(c, shell=True)"))
        self.assertEqual(found.allow, (("broad", "reviewed by hand"),))
        self.assertEqual(len(found.match), 2)

    def test_invalid(self):
        for bad in (
            "description: d",
            "exclude: [a]",
            "always: true\npaths: [a]",
            "always: 'true'",
            "paths: a",
            "added: ['(']",
            "paths: [a]\nunless: [x]",
            "paths: [a]\nallow:\n- failed: no",
            "paths: [a]\nallow:\n- broad",
        ):
            with self.subTest(bad=bad), self.assertRaises(InstructionError):
                instruction(bad)

    def test_detect_format(self):
        for path, expected in {
            ".claude/rules/a/b.md": "claude",
            ".cursor/rules/b.mdc": "cursor",
            ".github/instructions/b.instructions.md": "copilot",
            ".instructions/claude/rules/a.md": "native",
        }.items():
            self.assertEqual(detect_format(Path(path)), expected, path)

    def test_imports(self):
        self.assertTrue(instruction("title: x", "claude").always)
        claude = instruction("paths:\n  - '*.py'", "claude")
        self.assertTrue(claude.paths[0].matches("a/b.py"))

        cursor = instruction("globs: *.{ts,tsx}, docs/*.md\nalwaysApply: false", "cursor")
        self.assertEqual([g.source for g in cursor.paths], ["*.{ts,tsx}", "docs/*.md"])
        self.assertTrue(cursor.paths[0].matches("a/b.tsx"))
        self.assertFalse(cursor.paths[1].matches("a/docs/b.md"))
        self.assertTrue(instruction("alwaysApply: true\nglobs: a", "cursor").always)
        self.assertIsInstance(instruction("description: d", "cursor"), SkippedInstruction)

        self.assertTrue(instruction('applyTo: "**"', "copilot").always)
        self.assertEqual(len(instruction('applyTo: "a,b"', "copilot").paths), 2)
        self.assertIsInstance(instruction("x: y", "copilot"), SkippedInstruction)


class LoadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)

    def test_load(self):
        self.write("r/z.md", "---\nalways: true\n---\n")
        self.write("r/sub/a.md", "no frontmatter\n")
        self.write("r/b.md", b"\xff")
        self.write("r/c.mdc", "---\ndescription: d\n---\n")
        self.write("r/notes.txt", "ignored")
        loaded = load_instructions([self.root / "r"])
        self.assertEqual([r.id for r in loaded.instructions], ["z"])
        self.assertEqual([r.id for r in loaded.broken], ["b", "sub/a"])
        self.assertEqual([r.id for r in loaded.skipped], ["c"])
        self.assertEqual(loaded.instructions[0].file, (self.root / "r/z.md").as_posix())

    def test_errors(self):
        (self.root / "empty").mkdir()
        self.write("one/a.md", "---\nalways: true\n---\n")
        for directories in (["missing"], ["empty"], ["one", "one"]):
            with self.subTest(directories=directories), self.assertRaises(InstructionError):
                load_instructions([self.root / d for d in directories])


if __name__ == "__main__":
    unittest.main()
