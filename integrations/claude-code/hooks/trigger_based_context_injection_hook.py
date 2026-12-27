#!/usr/bin/env python3
"""Claude Code PostToolUse hook: tell the assistant which instructions its edit triggers.

It diffs the edited file against HEAD, checks that diff and returns the matching instructions as
extra context. The names of other changed files are passed on, for `unless_changed`. It never blocks a tool call. A failure is reported in `systemMessage`.

The plugin's hooks.json runs it. It runs the check in its own process when the package can be
imported, and otherwise uses the `trigger-based-context-injection` command on your PATH.
Environment variables:
  TRIGGER_BASED_CONTEXT_INJECTION_HOME   a checkout to run instead of the installed package
  TRIGGER_BASED_CONTEXT_INJECTION_INSTRUCTIONS  instructions directory, relative to the repository root
                   (default: .instructions)
"""

import os
import sys

# Before any other import: an empty PYTHONPATH entry puts the working directory on sys.path,
# and a file there named after a standard module must not run.
_HERE = os.getcwd()
sys.path[:] = [p for p in sys.path if p and os.path.abspath(p) != _HERE]

import json  # noqa: E402

MAX_CONTEXT = 8000
TIMEOUT = 10
CHECK_TIMEOUT = 20  # longer than the command's own time limit, so that it can report

DIFF_FLAGS = [
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--text",  # or a `-diff` attribute would hide every line
    "--submodule=short",
    "--src-prefix=a/",
    "--dst-prefix=b/",
]


def git(cwd, *args, literal=True):
    import subprocess

    # So a name such as `a[1].py` is a file, not a pattern. `check-ignore` refuses the option.
    options = ["--literal-pathspecs"] if literal else []
    # Without this setting, `git diff` rewrites the index.
    options += ["-c", "diff.autoRefreshIndex=false"]
    return subprocess.run(
        ["git", *options, *args],
        cwd=cwd,
        capture_output=True,
        timeout=TIMEOUT,
    )


def succeeds(cwd, *args):
    return git(cwd, *args).returncode == 0


def file_diff(root, name):
    """The file's diff against HEAD, empty when there is nothing to check."""
    tracked = succeeds(root, "ls-files", "--error-unmatch", "--", name)
    if not tracked:
        if git(root, "check-ignore", "--quiet", "--", name, literal=False).returncode == 0:
            return b""

    has_head = succeeds(root, "rev-parse", "--verify", "--quiet", "HEAD")
    if tracked and has_head:
        result = git(root, "diff", *DIFF_FLAGS, "HEAD", "--", name)
        expected = (0,)
    else:
        # A new file. `--no-index` exits 1 when the two sides differ.
        result = git(root, "diff", "--no-index", *DIFF_FLAGS, "--", os.devnull, name)
        expected = (0, 1)
    if result.returncode not in expected:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout


def changed_files(root):
    """Every changed or untracked path, so `unless_changed` sees more than the edited file."""
    # Unlike `diff --name-only`, `status` leaves out files that were only touched.
    result = git(
        root,
        "--no-optional-locks",  # or `status` rewrites the index
        "status",
        "--porcelain",
        "-z",
        "--no-renames",
        "--untracked-files=all",
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return [row[3:].decode("utf-8", "replace") for row in result.stdout.split(b"\0") if row]


def check_in_process(root, instructions, diff, others):
    """The report from the imported package, or None if it cannot be imported."""
    home = os.environ.get("TRIGGER_BASED_CONTEXT_INJECTION_HOME")
    if home:
        sys.path.insert(0, os.path.join(os.path.abspath(home), "src"))
    try:
        from trigger_based_context_injection import cli, diff as diffs, lint, match
    except ImportError:
        if home:
            raise
        return None
    from pathlib import Path

    os.chdir(root)  # instruction paths are relative to the repository
    loaded = cli.load_instructions([Path(instructions)])
    changes = diffs.parse_diff(diff.decode("utf-8", "replace"))
    errors, gaps = [], []
    # An installed package from before `TIME_LIMIT` takes neither the paths nor a deadline.
    extra = {"also_changed": others} if hasattr(match, "TIME_LIMIT") else {}
    matches = match.match_instructions(loaded.instructions, changes, errors, gaps, **extra)
    # Broken instructions only: linting the rest is for `check` and `lint`, not every edit.
    broken = [lint.Finding(b.id, b.file, "invalid", b.error) for b in loaded.broken]
    return cli.to_report(matches, broken, loaded.skipped, True, errors, gaps)


def check_with_command(root, instructions, diff, others):
    import shutil
    import subprocess
    import tempfile

    command = shutil.which("trigger-based-context-injection")
    if not command:
        raise RuntimeError("the trigger-based-context-injection command is not on your PATH")
    args = [command, "check", "--instructions", instructions, "--format", "json", "--body"]

    def run(*extra):
        return subprocess.run(
            [*args, *extra], cwd=root, input=diff, capture_output=True, timeout=CHECK_TIMEOUT
        )

    with tempfile.TemporaryDirectory() as folder:
        listed = os.path.join(folder, "changed")
        with open(listed, "w", encoding="utf-8") as out:
            out.write("".join(name + "\n" for name in others))
        result = run("--also-changed", listed)
        # An older command does not know the option.
        if result.returncode == 2 and not result.stdout and b"--also-changed" in result.stderr:
            result = run()
    # 1 means findings and 2 can mean one instruction failed; both still print a report.
    if result.returncode not in (0, 1, 2) or not result.stdout:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return json.loads(result.stdout)


def clean(value):
    """Escape control characters, so a file name cannot forge a heading."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))


def problems(report):
    found = [
        "%s is invalid and was not checked: %s" % (f["id"], f["detail"])
        for f in report["findings"]
        if f["code"] == "invalid"
    ]
    found += ["%s could not run: %s" % (e["id"], e["detail"]) for e in report.get("errors", [])]
    return [clean(one) for one in found]


def describe(name, report):
    """Every match and problem first, then as many instruction bodies as fit."""
    matched = report["matched"]
    gaps = [
        clean("%s was not fully checked: %s" % (g["id"], g["reason"]))
        for g in report.get("not_checked", [])
    ]
    notes = problems(report) + gaps
    if not matched and not notes:
        return None
    parts = [clean("Written instructions that apply to the changes in %s:" % name)]
    for instruction in matched:
        lines = [str(hit["line"]) for hit in instruction.get("why", []) if hit.get("line")]
        where = " (line %s)" % ", ".join(lines) if lines else ""
        parts.append(
            clean("- %s: %s%s" % (instruction["id"], instruction.get("description", ""), where))
        )
    parts.extend("Problem: " + note for note in notes)
    text = "\n".join(parts)[: MAX_CONTEXT // 2]
    cut = []
    for instruction in matched:
        body = (instruction.get("body") or "").strip()
        if not body:
            continue
        section = "\n\n## %s\n%s" % (clean(instruction["id"]), body)
        if len(text) + len(section) > MAX_CONTEXT:
            cut.append(clean(instruction.get("file", instruction["id"])))
        else:
            text += section
    if cut:
        text += "\n\n[too long to include, so read these files: %s]" % ", ".join(cut)
    return text


def report_for(event):
    """(file name, report) for the edited file, or None when there is nothing to check."""
    tool_input = event.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not file_path:
        return None
    path = os.path.realpath(os.path.join(event.get("cwd") or ".", file_path))
    instructions = os.environ.get("TRIGGER_BASED_CONTEXT_INJECTION_INSTRUCTIONS", ".instructions")
    # Most projects have no instructions: leave before starting Git.
    folder = os.path.dirname(path)
    while not os.path.isdir(os.path.join(folder, instructions)):
        if folder == os.path.dirname(folder):
            return None
        folder = os.path.dirname(folder)
    if not os.path.isfile(path):
        return None

    top = git(os.path.dirname(path), "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return None
    root = os.path.realpath(os.fsdecode(top.stdout.rstrip(b"\n")))
    if not os.path.isdir(os.path.join(root, instructions)):
        return None

    name = os.path.relpath(path, root).replace(os.sep, "/")
    diff = file_diff(root, name)
    if not diff:
        return None
    others = changed_files(root)
    report = check_in_process(root, instructions, diff, others)
    if report is None:
        report = check_with_command(root, instructions, diff, others)
    return name, report


def emit(context=None, warning=None):
    output = {}
    if context:
        output["hookSpecificOutput"] = {
            "hookEventName": "PostToolUse",
            "additionalContext": context,
        }
    if warning:
        output["systemMessage"] = warning
    if output:
        print(json.dumps(output))


def main():
    try:
        # Bytes: the event is UTF-8 whatever the console's encoding is.
        found = report_for(json.load(sys.stdin.buffer))
        if found:
            name, report = found
            wrong = problems(report)
            warning = "trigger-based-context-injection: " + "; ".join(wrong) if wrong else None
            emit(describe(name, report), warning and warning[:1000])
    except Exception as error:  # an advisory hook must not disturb the session
        message = clean("trigger-based-context-injection hook failed: %s" % error)[:1000]
        emit(message + "\nNo instructions were checked for this edit.", message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
