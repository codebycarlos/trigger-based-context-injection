"""The hook, the pre-commit script and the review skill, run in temporary repositories."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "integrations/claude-code/hooks/trigger_based_context_injection_hook.py"
PRE_COMMIT = ROOT / "integrations/pre-commit/pre-commit"
SKILL = ROOT / "integrations/claude-code/skills/review-with-instructions/SKILL.md"
NAME = "trigger-based-context-injection"


@unittest.skipUnless(os.name == "posix" and shutil.which("git"), "needs git and a POSIX shell")
class Repository(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.repo = base / "repo"
        self.bin = base / "bin"
        self.repo.mkdir()
        self.bin.mkdir()
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_", "TRIGGER_", "PYTHON"))
        }
        self.env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            TRIGGER_BASED_CONTEXT_INJECTION_HOME=str(ROOT),
        )
        self.git("init", "-q")
        self.write(".instructions/r.md", 
            "---\nadded: ['needle']\nallow: ['narrow: x', 'untested: x']\n---\nMind the needle.\n")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        return subprocess.run(
            ["git", *identity, *args], cwd=self.repo, env=self.env, check=True, capture_output=True
        )

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_in_repo(self, command, data=b""):
        return subprocess.run(
            command, cwd=self.repo, env=self.env, input=data, capture_output=True, timeout=60
        )

    def hook(self, name):
        event = {"cwd": str(self.repo), "tool_input": {"file_path": str(self.repo / name)}}
        data = json.dumps(event, ensure_ascii=False).encode("utf-8")
        result = self.run_in_repo([sys.executable, str(HOOK)], data)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else {}

    def context(self, name):
        return self.hook(name).get("hookSpecificOutput", {}).get("additionalContext", "")


class Hook(Repository):
    def test_new_tracked_and_ignored_files(self):
        self.write("a.py", "needle\n")
        self.assertIn("Mind the needle.", self.context("a.py"))  # no commits yet
        self.git("add", ".")
        self.git("commit", "-qm", "c")
        self.assertEqual(self.hook("a.py"), {})
        self.write("a.py", "needle\nneedle\n")
        self.assertIn("(line 2)", self.context("a.py"))
        self.write(".gitignore", "b.py\n")
        self.write("b.py", "needle\n")
        self.assertEqual(self.hook("b.py"), {})

    def test_unless_changed_sees_the_other_changed_files(self):
        self.write(".instructions/r.md", "---\nadded: ['needle']\nunless_changed: ['tests/**']\n---\nTest it.\n")
        self.write("a.py", "x\n")
        self.write("tests/test_a.py", "x\n")
        self.git("add", ".")
        self.git("commit", "-qm", "c")
        self.write("a.py", "needle\n")
        os.utime(self.repo / "tests/test_a.py", (1, 1))  # touched is not changed
        self.assertIn("Test it.", self.context("a.py"))
        self.write("tests/test_a.py", "y\n")
        self.assertEqual(self.hook("a.py"), {})
        del self.env["TRIGGER_BASED_CONTEXT_INJECTION_HOME"]
        self.command()
        self.assertEqual(self.hook("a.py"), {})

    def test_the_repository_cannot_shadow_modules(self):
        self.write("json.py", "raise SystemExit('shadowed')\n")
        self.write("a.py", "needle\n")
        self.env["PYTHONPATH"] = os.pathsep
        self.assertIn("Mind the needle.", self.context("a.py"))

    def test_failures_and_broken_instructions_are_shown(self):
        self.write("a.py", "needle\n")
        self.write(".instructions/bad.md", "---\n---\n")
        output = self.hook("a.py")
        self.assertIn("bad is invalid", output["systemMessage"])
        self.assertIn("Mind the needle.", output["hookSpecificOutput"]["additionalContext"])
        self.env["TRIGGER_BASED_CONTEXT_INJECTION_HOME"] = str(self.bin)
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.assertIn("hook failed", self.hook("a.py")["systemMessage"])

    def test_falls_back_to_the_command(self):
        del self.env["TRIGGER_BASED_CONTEXT_INJECTION_HOME"]
        self.command()
        self.write("a.py", "needle\n")
        self.assertIn("Mind the needle.", self.context("a.py"))

    def command(self):
        script = self.bin / NAME
        script.write_text(
            "#!/bin/sh\nPYTHONPATH='%s' exec '%s' -m trigger_based_context_injection \"$@\"\n"
            % (ROOT / "src", sys.executable)
        )
        script.chmod(0o755)
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]

    def test_long_bodies_do_not_hide_other_matches(self):
        self.write(".instructions/a.md", "---\nadded: ['needle']\n---\n" + "long " * 3000)
        self.write("a.py", "needle\n")
        context = self.context("a.py")
        self.assertIn("Mind the needle.", context)
        self.assertIn("read these files: .instructions/a.md", context)

    def test_file_names_are_escaped_and_read_as_utf8(self):
        self.env.update(PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        name = "caf\u00e9\u0141\n## forged"
        self.write(name, "needle\n")
        context = self.context(name)
        self.assertIn("Mind the needle.", context)
        self.assertNotIn("\n## forged", context)

    def test_the_index_is_left_alone(self):
        self.write("a.py", "x\n")
        self.git("add", ".")
        self.git("commit", "-qm", "c")
        os.utime(self.repo / "a.py", (1, 1))
        before = (self.repo / ".git/index").read_bytes()
        self.hook("a.py")
        self.assertEqual((self.repo / ".git/index").read_bytes(), before)

    def test_a_diff_attribute_does_not_hide_lines(self):
        self.write(".gitattributes", "*.py -diff\n")
        self.write("a.py", "needle\n")
        self.assertIn("Mind the needle.", self.context("a.py"))


class PreCommit(Repository):
    def test_runs_and_reports_a_missing_install(self):
        self.write("a.py", "needle\n")
        self.git("add", "a.py")
        result = self.run_in_repo(["sh", str(PRE_COMMIT)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"added line matches needle", result.stdout)
        del self.env["TRIGGER_BASED_CONTEXT_INJECTION_HOME"]
        python = self.bin / "python3"
        python.write_text("#!/bin/sh\nexec '%s' -S \"$@\"\n" % sys.executable)
        python.chmod(0o755)
        tools = {name: shutil.which(name) for name in ("git", "mktemp", "rm", "sh")}
        for name, path in tools.items():
            (self.bin / name).symlink_to(path)
        self.env["PATH"] = str(self.bin)
        result = self.run_in_repo([tools["sh"], str(PRE_COMMIT)])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)


class Skill(Repository):
    command = Hook.command

    def skill(self):
        block = SKILL.read_text(encoding="utf-8").split("```sh\n")[1].split("```")[0]
        self.command()
        return self.run_in_repo(["bash", "-c", block]).stdout.decode()

    def test_no_commits_and_an_unreadable_item(self):
        self.write("a.py", "needle\n")
        self.assertIn("Mind the needle.", self.skill())
        (self.repo / "a.py").unlink()
        shutil.rmtree(self.repo / ".instructions")
        self.assertIn("NO INSTRUCTIONS", self.skill())

    def test_a_nested_repository_is_named(self):
        self.git("add", ".")
        self.git("commit", "-qm", "c")
        self.git("init", "-q", "inner")
        self.write("inner/x.py", "needle\n")
        output = self.skill()
        self.assertIn("NOT CHECKED: inner/", output)
        self.assertNotIn("NO CHANGES", output)


if __name__ == "__main__":
    unittest.main()
