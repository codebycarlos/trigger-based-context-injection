import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from trigger_based_context_injection.diff import DiffError, FileChange, Line, decode_path, parse_diff


def git(path, body="", head=None):
    head = head or f"diff --git a/{path} b/{path}\n"
    return head + body


HUNK = "--- a/f.py\n+++ b/f.py\n@@ -1,2 +1,2 @@\n keep\n-old\n+new\n"
MODIFIED = git("f.py", "index 1111111..2222222 100644\n" + HUNK)


class ContentTests(unittest.TestCase):
    def one(self, text):
        changes = parse_diff(text)
        self.assertEqual(len(changes), 1, changes)
        return changes[0]

    def test_blank_input(self):
        for text in ("", "\n", "  \n\n"):
            self.assertEqual(parse_diff(text), ())

    def test_modified(self):
        self.assertEqual(
            self.one(MODIFIED),
            FileChange("f.py", "f.py", (Line("removed", 2, "old"), Line("added", 2, "new"))),
        )

    def test_crlf(self):
        self.assertEqual(self.one(MODIFIED.replace("\n", "\r\n")), self.one(MODIFIED))

    def test_marker_like_content_and_no_newline(self):
        change = self.one(
            "--- a/f\n+++ b/f\n@@ -1 +1 @@\n--- x\n\\ No newline at end of file\n"
            "+++ y\n\\ No newline at end of file\n"
        )
        self.assertEqual([line.text for line in change.lines], ["-- x", "++ y"])

    def test_form_feed_and_separators_stay_in_one_line(self):
        change = self.one("--- a/f\n+++ b/f\n@@ -0,0 +1 @@\n+a\x0cb\u2028c\n")
        self.assertEqual(change.lines[0].text, "a\x0cb\u2028c")

    def test_stripped_blank_context(self):
        change = self.one("--- a/f\n+++ b/f\n@@ -1,2 +1,3 @@\n a\n\n+b\n")
        self.assertEqual(change.lines, (Line("added", 3, "b"),))

    def test_two_hunks_number_each_side(self):
        change = self.one(
            "--- a/f\n+++ b/f\n@@ -3 +3,2 @@ def f():\n x\n+y\n@@ -10 +11,0 @@\n-z\n"
        )
        self.assertEqual(change.lines, (Line("added", 4, "y"), Line("removed", 10, "z")))

    def test_huge(self):
        count = 100_000
        body = "".join(f"+line {n}\n" for n in range(count))
        change = self.one(f"--- /dev/null\n+++ b/big\n@@ -0,0 +1,{count} @@\n{body}")
        self.assertIsNone(change.old_path)
        self.assertEqual(change.lines[-1], Line("added", count, f"line {count - 1}"))


class FileKindTests(unittest.TestCase):
    one = ContentTests.one

    def test_deleted(self):
        change = self.one(
            git("g", "deleted file mode 100644\nindex 1..0\n--- a/g\n+++ /dev/null\n"
                "@@ -1 +0,0 @@\n-bye\n")
        )
        self.assertEqual((change.old_path, change.new_path, change.paths), ("g", None, ("g",)))

    def test_empty_new_and_deleted(self):
        new = self.one(git("e", "new file mode 100644\nindex 0000000..e69de29\n"))
        gone = self.one(git("e", "deleted file mode 100644\nindex e69de29..0000000\n"))
        self.assertEqual((new.old_path, new.new_path), (None, "e"))
        self.assertEqual((gone.old_path, gone.new_path), ("e", None))

    def test_mode_only(self):
        change = self.one(git("run me.sh", "old mode 100644\nnew mode 100755\n"))
        self.assertEqual(change, FileChange("run me.sh", "run me.sh"))

    def test_pure_rename_and_copy(self):
        for verb in ("rename", "copy"):
            change = self.one(
                f"diff --git a/a b/x y b/c d\nsimilarity index 100%\n"
                f"{verb} from a b/x\n{verb} to y b/c d\n"
            )
            self.assertEqual(change.paths, ("y b/c d", "a b/x"))

    def test_rename_with_edit(self):
        change = self.one(
            "diff --git a/o.py b/n.py\nsimilarity index 90%\nrename from o.py\n"
            "rename to n.py\n--- a/o.py\n+++ b/n.py\n@@ -1 +1 @@\n-a\n+b\n"
        )
        self.assertEqual((change.old_path, change.new_path, len(change.lines)), ("o.py", "n.py", 2))

    def test_binary(self):
        change = self.one(git("i.png", "index 1..2 100644\nBinary files a/i.png and b/i.png differ\n"))
        self.assertEqual(change, FileChange("i.png", "i.png", binary=True))
        new = self.one(
            git("i.png", "new file mode 100644\nBinary files /dev/null and b/i.png differ\n")
        )
        self.assertEqual((new.old_path, new.binary), (None, True))
        plain = self.one("Binary files old/i.png and new/i.png differ\n")
        self.assertTrue(plain.binary)

    def test_binary_patch_data_is_skipped(self):
        text = git("b", "index 1..2\nGIT binary patch\nliteral 3\n+@@-x\n-abc\n\n") + MODIFIED
        changes = parse_diff(text)
        self.assertEqual([c.new_path for c in changes], ["b", "f.py"])
        self.assertEqual((changes[0].binary, changes[0].lines), (True, ()))


class PathTests(unittest.TestCase):
    one = ContentTests.one

    def test_decode(self):
        self.assertEqual(decode_path("plain name"), "plain name")
        self.assertEqual(decode_path(r'"caf\303\251\t\"q\"\\.txt"'), 'café\t"q"\\.txt')
        self.assertEqual(decode_path('"é\\n"'), "é\n")
        for bad in ('"open', r'"\q"', '"a"b"'):
            with self.assertRaises(DiffError):
                decode_path(bad)

    def test_spaces_with_trailing_tab(self):
        change = self.one(
            git("my dir/a b.py", "--- a/my dir/a b.py\t\n+++ b/my dir/a b.py\t\n@@ -0,0 +1 @@\n+x\n")
        )
        self.assertEqual(change.paths, ("my dir/a b.py",))

    def test_quoted_mode_only(self):
        change = self.one(
            'diff --git "a/t\\tb" "b/t\\tb"\nold mode 100644\nnew mode 100755\n'
        )
        self.assertEqual(change.paths, ("t\tb",))

    def test_rename_one_side_quoted(self):
        change = self.one(
            'diff --git a/x "b/y\\t"\nsimilarity index 100%\nrename from x\nrename to "y\\t"\n'
        )
        self.assertEqual(change.paths, ("y\t", "x"))

    def test_no_prefix_keeps_real_a_directory(self):
        change = self.one(git("", "old mode 100644\nnew mode 100755\n", "diff --git a/f a/f\n"))
        self.assertEqual(change.paths, ("a/f",))

    def test_mnemonic_prefix(self):
        change = self.one("diff --git i/f w/f\n--- i/f\n+++ w/f\n@@ -1 +1 @@\n-a\n+b\n")
        self.assertEqual(change.paths, ("f",))

    def test_plain_diff_timestamps(self):
        change = self.one(
            "diff -ru l/f r/f\n--- l/f\t2020-01-01\n+++ r/f\t2020-01-02\n@@ -1 +1 @@\n-a\n+b\n"
        )
        self.assertEqual((change.old_path, change.new_path), ("l/f", "r/f"))


class WrapperTests(unittest.TestCase):
    def test_format_patch(self):
        text = (
            "From abc\nSubject: x\n\n- bullet\n+ plus\n--- not a header\n---\n"
            " f.py | 2 +-\n\n" + MODIFIED + "-- \n2.50.0\n\n"
        )
        self.assertEqual(parse_diff(text), parse_diff(MODIFIED))

    def test_log_patch(self):
        text = "commit a\n\n    msg\n\n" + MODIFIED + "\ncommit b\n\n    other\n\n" + MODIFIED
        self.assertEqual(len(parse_diff(text)), 2)


class MalformedTests(unittest.TestCase):
    def test_rejected(self):
        head = "--- a/f\n+++ b/f\n"
        cases = {
            "prose": "hello\nworld\n",
            "truncated": head + "@@ -1,3 +1,3 @@\n a\n",
            "extra line": head + "@@ -1 +1 @@\n-a\n+b\n+c\n",
            "extra removal": head + "@@ -1 +1 @@\n-a\n+b\n--- c\n",
            "over count": head + "@@ -1 +0,0 @@\n+a\n",
            "junk in hunk": head + "@@ -1,2 +1,2 @@\n a\nzzz\n",
            "bad header": head + "@@ -x +1 @@\n+a\n",
            "orphan hunk": "@@ -1 +1 @@\n-a\n+b\n",
            "combined": "diff --cc f\nindex 1,2..3\n--- a/f\n+++ b/f\n@@@ -1 -1 +1 @@@\n",
            "header only": "diff --git a/f b/f\n",
            "names without hunks": git("f", "index 1..2\n--- a/f\n+++ b/f\n"),
            "coloured": "\x1b[1mdiff --git a/f b/f\x1b[m\n",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(DiffError):
                parse_diff(text)


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class RealGitTests(unittest.TestCase):
    """Check the parser against what Git itself writes."""

    def test_odd_paths(self):
        with tempfile.TemporaryDirectory() as root:
            def run(*args):
                return subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                     "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                    cwd=root, check=True, capture_output=True,
                ).stdout.decode("utf-8")

            run("init", "-q")
            names = ["a b.txt", "café.txt", 'q"uote.txt', "x b/y.txt"]
            (Path(root) / "x b").mkdir()
            for name in names + ["gone", "old name"]:
                (Path(root) / name).write_text(f"{name}\n", encoding="utf-8")
            (Path(root) / "bin").write_bytes(b"\0\1")
            run("add", "-A")
            run("commit", "-qm", "one")
            for name in names:
                (Path(root) / name).write_text("changed\n", encoding="utf-8")
            (Path(root) / "gone").unlink()
            (Path(root) / "old name").rename(Path(root) / "new name")
            (Path(root) / "bin").write_bytes(b"\0\2")
            run("add", "-A")
            expected = {(n, n) for n in names + ["bin"]}
            expected |= {("gone", None), ("old name", "new name")}
            for flags in ((), ("--binary",), ("--no-prefix",)):
                with self.subTest(flags):
                    changes = parse_diff(run("diff", "--cached", "-M", *flags))
                    self.assertEqual({(c.old_path, c.new_path) for c in changes}, expected)


if __name__ == "__main__":
    unittest.main()
