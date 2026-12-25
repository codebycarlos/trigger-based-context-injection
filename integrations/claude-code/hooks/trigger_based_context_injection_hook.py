#!/usr/bin/env python3
"""Claude Code PostToolUse hook: tell the assistant which instructions its edit triggers.

It diffs the edited file against HEAD, runs `trigger-based-context-injection check` on that diff and
returns the matching instructions as extra context. It never blocks a tool call.

The plugin's hooks.json runs it. It uses the `trigger-based-context-injection` command on your PATH.
Environment variables:
  TRIGGER_BASED_CONTEXT_INJECTION_HOME   a checkout to run instead of the installed command
  TRIGGER_BASED_CONTEXT_INJECTION_INSTRUCTIONS  instructions directory, relative to the repository root
                   (default: .instructions)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MAX_CONTEXT = 8000
TIMEOUT = 10

# Drops the working directory from sys.path, so that files in the repository
# being edited cannot shadow the package or the standard library.
BOOTSTRAP = """import sys
sys.path[:] = [p for p in sys.path if p]
sys.path.insert(0, sys.argv.pop(1) + "/src")
from trigger_based_context_injection.cli import main
raise SystemExit(main())"""

DIFF_FLAGS = [
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--submodule=short",
    "--src-prefix=a/",
    "--dst-prefix=b/",
]


def git(cwd: Path, *args: str) -> "subprocess.CompletedProcess[bytes]":
    return subprocess.run(
        ["git", "--literal-pathspecs", *args],
        cwd=cwd,
        capture_output=True,
        timeout=TIMEOUT,
    )


def succeeds(cwd: Path, *args: str) -> bool:
    return git(cwd, *args).returncode == 0


def file_diff(root: Path, name: str) -> bytes:
    """The file's diff against HEAD, empty when there is nothing to check."""
    tracked = succeeds(root, "ls-files", "--error-unmatch", "--", name)
    if not tracked:
        if succeeds(root, "check-ignore", "--quiet", "--", name):
            return b""

    has_head = succeeds(root, "rev-parse", "--verify", "--quiet", "HEAD")
    comparable = tracked and has_head
    if comparable:
        result = git(root, "diff", *DIFF_FLAGS, "HEAD", "--", name)
        expected: Tuple[int, ...] = (0,)
    else:
        # A new file. `--no-index` exits 1 when the two sides differ.
        result = git(root, "diff", "--no-index", *DIFF_FLAGS, "--", os.devnull, name)
        expected = (0, 1)
    if result.returncode not in expected:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout


def tool() -> List[str]:
    home = os.environ.get("TRIGGER_BASED_CONTEXT_INJECTION_HOME")
    if home:
        return [sys.executable, "-c", BOOTSTRAP, home]
    command = shutil.which("trigger-based-context-injection")
    if not command:
        raise RuntimeError("the trigger-based-context-injection command is not on your PATH")
    return [command]


def matched_instructions(root: Path, instructions: str, diff: bytes) -> List[Dict[str, Any]]:
    result = subprocess.run(
        [*tool(), "check", "--instructions", instructions, "--format", "json", "--body"],
        cwd=root,
        input=diff,
        capture_output=True,
        timeout=TIMEOUT,
    )
    # 1 means lint findings; the matches are still valid.
    reported = result.returncode in (0, 1) and bool(result.stdout)
    if not reported:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return json.loads(result.stdout)["matched"]


def describe(name: str, matched: List[Dict[str, Any]]) -> str:
    parts = [f"Written instructions that apply to the changes in {name}:"]
    for instruction in matched:
        parts.append(f"\n## {instruction['id']}: {instruction.get('description', '')}")
        lines = [str(hit["line"]) for hit in instruction.get("why", []) if hit.get("line")]
        if lines:
            parts.append(f"Triggered at line {', '.join(lines)}.")
        if instruction.get("body"):
            parts.append(instruction["body"].strip())
    text = "\n".join(parts)
    if len(text) > MAX_CONTEXT:
        text = text[:MAX_CONTEXT] + "\n[cut: run `trigger-based-context-injection check --body` for the rest]"
    return text


def context_for(event: Dict[str, Any]) -> Optional[str]:
    tool_input = event.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not file_path:
        return None
    path = (Path(event.get("cwd") or ".") / file_path).resolve()
    if not path.is_file():
        return None

    top = git(path.parent, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return None
    root = Path(os.fsdecode(top.stdout.rstrip(b"\n"))).resolve()
    instructions = os.environ.get("TRIGGER_BASED_CONTEXT_INJECTION_INSTRUCTIONS", ".instructions")
    if not (root / instructions).is_dir():
        return None

    name = path.relative_to(root).as_posix()
    diff = file_diff(root, name)
    if not diff:
        return None
    matched = matched_instructions(root, instructions, diff)
    return describe(name, matched) if matched else None


def main() -> int:
    try:
        context = context_for(json.load(sys.stdin))
        if context:
            output = {"hookEventName": "PostToolUse", "additionalContext": context}
            print(json.dumps({"hookSpecificOutput": output}))
    except Exception as error:  # an advisory hook must not disturb the session
        print(f"trigger-based-context-injection hook: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
