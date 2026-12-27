"""Arguments, input, rendering and exit codes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import __version__
from .diff import DiffError, FileChange, parse_diff, parse_path_list
from .lint import Finding, lint_instruction, lint_instructions
from .match import MAX_LINE, TIME_LIMIT, Match, Trace, evaluate_file, match_instructions
from .instructions import (
    Instruction,
    InstructionError,
    InstructionSet,
    SkippedInstruction,
    load_instructions,
)

DEFAULT_INSTRUCTIONS = ".instructions"
MAX_HITS = 5
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2


CONDITIONS = ("others", "paths", "exclude", "patterns", "unless")


def build_parser() -> argparse.ArgumentParser:
    instructions = argparse.ArgumentParser(add_help=False)
    instructions.add_argument(
        "--instructions",
        action="append",
        metavar="DIR",
        help="instructions directory, may repeat (default: %s)" % DEFAULT_INSTRUCTIONS,
    )
    diff = argparse.ArgumentParser(add_help=False)
    source = diff.add_mutually_exclusive_group()
    source.add_argument("--diff", metavar="FILE", help="unified diff to read (default: stdin)")
    source.add_argument(
        "--changed-files",
        metavar="FILE",
        help='list of changed paths, one per line, instead of a diff ("-" for stdin)',
    )
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--format", choices=("json", "text"), default="text")

    parser = argparse.ArgumentParser(
        prog="trigger-based-context-injection",
        description="Which written instructions apply to this diff, and why.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.required = True

    check = commands.add_parser(
        "check",
        parents=[instructions, diff, output],
        help="match instructions against a diff and lint them",
    )
    check.add_argument("--body", action="store_true", help="include instruction text in the output")
    check.add_argument(
        "--also-changed",
        metavar="FILE",
        help="list of other changed paths, counted only for unless_changed",
    )
    check.add_argument(
        "--time-limit",
        type=float,
        default=TIME_LIMIT,
        metavar="SECONDS",
        help="stop searching after this long (default: %(default)g)",
    )
    check.set_defaults(run=cmd_check)

    lint = commands.add_parser("lint", parents=[instructions, output], help="reject weak triggers")
    lint.set_defaults(run=cmd_lint)

    explain = commands.add_parser(
        "explain", parents=[instructions, diff], help="show why one instruction did or did not apply"
    )
    explain.add_argument("instruction_id", metavar="INSTRUCTION_ID")
    explain.set_defaults(run=cmd_explain)
    return parser


def read_diff(path: Optional[str]) -> str:
    """Read the named file, or stdin when path is None or "-"."""
    # Bytes, so that newline translation never splits a changed line at a bare "\r".
    if path is None or path == "-":
        if sys.stdin is None:
            raise DiffError("standard input is closed")
        if sys.stdin.isatty():
            raise DiffError(
                "nothing on standard input; pipe a diff into this command, "
                "for example: git diff HEAD | trigger-based-context-injection check"
            )
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is None:
            return sys.stdin.read()
        data = buffer.read()
    else:
        data = Path(path).read_bytes()
    return data.decode("utf-8", errors="replace")


def read_changes(args: argparse.Namespace) -> Sequence[FileChange]:
    if args.changed_files is not None:
        return parse_path_list(read_diff(args.changed_files))
    return parse_diff(read_diff(args.diff))


def to_report(
    matches: Sequence[Match],
    findings: Sequence[Finding],
    skipped: Sequence[SkippedInstruction],
    include_body: bool = False,
    errors: Sequence[Tuple[Instruction, str]] = (),
    gaps: Sequence[Tuple[str, str, str]] = (),
) -> Dict[str, Any]:
    """The versioned JSON structure from the spec."""
    matched: List[Dict[str, Any]] = []
    for match in sorted(matches, key=lambda item: item.instruction.id):
        entry: Dict[str, Any] = {
            "id": match.instruction.id,
            "file": match.instruction.file,
            "description": match.instruction.description,
            "why": [
                {
                    "path": hit.path,
                    "glob": hit.glob,
                    "side": hit.side,
                    "line": hit.line,
                    "pattern": hit.pattern,
                    "text": hit.text,
                }
                for hit in match.hits[:MAX_HITS]
            ],
            "total": len(match.hits),
        }
        if match.unchecked:
            entry["unchecked"] = True
        if include_body:
            entry["body"] = match.instruction.body
        matched.append(entry)
    return {
        "version": 1,
        "matched": matched,
        "findings": [
            {"id": f.id, "file": f.file, "code": f.code, "detail": f.detail} for f in findings
        ],
        "skipped": [{"id": s.id, "file": s.file, "reason": s.reason} for s in skipped],
        "errors": [{"id": i.id, "file": i.file, "detail": detail} for i, detail in errors],
        "not_checked": [
            {"id": identifier, "path": path, "reason": reason}
            for identifier, path, reason in sorted(set(gaps))
        ],
    }


def _clean(value: str) -> str:
    """Escape control characters, so diff or instruction text cannot drive the terminal."""
    return "".join(
        char if char == "\t" or char.isprintable() else repr(char)[1:-1] for char in value
    )


def _hit_line(hit: Dict[str, Any]) -> str:
    where = hit["path"]
    if hit["line"] is not None:
        where += ":%d" % hit["line"]
    reasons = []
    if hit["glob"] is not None:
        reasons.append("glob %s" % hit["glob"])
    if hit["pattern"] is not None:
        reasons.append("%s line matches %s" % (hit["side"], hit["pattern"]))
    line = "  " + where
    if reasons:
        line += "  (%s)" % ", ".join(reasons)
    # Cleaned separately: a quoted path can hold a newline and forge output lines.
    line = _clean(line)
    if hit["text"] is not None:
        line += "\n      " + _clean(hit["text"].strip())
    return line


def _finding_line(finding: Dict[str, Any]) -> str:
    return _clean("  %(code)s  %(id)s: %(detail)s  [%(file)s]" % finding)


def render_text(report: Dict[str, Any]) -> str:
    out: List[str] = []
    for instruction in report["matched"]:
        title = instruction["id"]
        if instruction["description"]:
            title += ": " + instruction["description"]
        out.append(_clean(title))
        if instruction.get("unchecked"):
            out.append("  lines not checked: only paths were given")
        if not instruction["why"]:
            out.append("  always applies")
        out.extend(_hit_line(hit) for hit in instruction["why"])
        more = instruction["total"] - len(instruction["why"])
        if more > 0:
            out.append("  ... and %d more" % more)
        if instruction.get("body", "").strip():
            out.append("")
            out.extend("    " + _clean(line) for line in instruction["body"].strip().splitlines())
        out.append("")
    if not report["matched"]:
        out.extend(["No instructions matched.", ""])
    if report["findings"]:
        out.append("Findings:")
        out.extend(_finding_line(finding) for finding in report["findings"])
        out.append("")
    if report["skipped"]:
        out.append("Skipped:")
        out.extend(_clean("  %(id)s: %(reason)s  [%(file)s]" % s) for s in report["skipped"])
        out.append("")
    if report.get("errors"):
        out.append("Could not run:")
        out.extend(_clean("  %(id)s: %(detail)s  [%(file)s]" % e) for e in report["errors"])
        out.append("")
    if report.get("not_checked"):
        out.append("Not checked:")
        out.extend(_clean("  %(id)s: %(path)s: %(reason)s" % n) for n in report["not_checked"])
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def _tried(instruction: Instruction, change: FileChange, name: str) -> str:
    """What a failed condition was tested against."""
    if name == "others":
        return "the diff changes a file matching " + ", ".join(
            g.source for g in instruction.unless_changed
        )
    paths = " and ".join(change.paths)
    if name == "paths":
        return "%s matches none of: %s" % (paths, ", ".join(g.source for g in instruction.paths))
    if name == "exclude":
        return "%s is excluded by: %s" % (paths, ", ".join(g.source for g in instruction.exclude))
    if name == "unless":
        return "every hit was cancelled by: " + ", ".join(p.pattern for p in instruction.unless)
    tried = []
    for side, patterns in (
        ("added", instruction.added + instruction.added_text),
        ("removed", instruction.removed + instruction.removed_text),
    ):
        if patterns:
            count = sum(1 for line in change.lines if line.side == side)
            tried.append(
                "none of %d %s lines match: %s"
                % (count, side, ", ".join(p.pattern for p in patterns))
            )
    return "; ".join(tried)


def render_explain(
    instruction_id: str,
    traces: Sequence[Trace],
    names: Sequence[str] = CONDITIONS[1:],
    reasons: Sequence[str] = (),
) -> str:
    out = [_clean("Instruction %s" % instruction_id)]
    if not traces:
        out.append("The diff is empty, so nothing can match.")
    for number, trace in enumerate(traces):
        verdict = "applies" if trace.failed is None else "does not apply"
        out.extend(["", _clean("%s: %s" % (trace.path, verdict))])
        status = "pass"
        for name in names:
            if name == trace.failed:
                out.append("  %-8s  FAILED (first failure)" % name)
                if reasons:
                    out.append(_clean("            " + reasons[number]))
                status = "not reached"
            else:
                out.append("  %-8s  %s" % (name, status))
        if trace.unchecked:
            out.append("  lines not checked: only paths were given")
        if trace.gap:
            out.append("  not checked: " + trace.gap)
        if trace.failed is None:
            out.extend(
                _hit_line(vars(hit)) for hit in trace.hits[:MAX_HITS] if hit.line is not None
            )
            if len(trace.hits) > MAX_HITS:
                out.append("  ... and %d more" % (len(trace.hits) - MAX_HITS))
    return "\n".join(out) + "\n"


def _load(args: argparse.Namespace) -> InstructionSet:
    directories = args.instructions or [DEFAULT_INSTRUCTIONS]
    return load_instructions([Path(directory) for directory in directories])


def _emit(report: Dict[str, Any], output_format: str) -> int:
    if output_format == "json":
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(render_text(report))
    return EXIT_FINDINGS if report["findings"] else EXIT_OK


def cmd_check(args: argparse.Namespace) -> int:
    instruction_set = _load(args)
    changes = read_changes(args)
    also_changed: List[str] = []
    if args.also_changed:
        listed = parse_path_list(read_diff(args.also_changed))
        also_changed = [change.paths[0] for change in listed]
    errors: List[Tuple[Instruction, str]] = []
    gaps: List[Tuple[str, str, str]] = []
    matches = match_instructions(
        instruction_set.instructions, changes, errors, gaps, also_changed, args.time_limit
    )
    report = to_report(
        matches,
        lint_instructions(instruction_set),
        instruction_set.skipped,
        include_body=args.body,
        errors=errors,
        gaps=gaps,
    )
    status = _emit(report, args.format)
    return EXIT_USAGE if errors else status


def cmd_lint(args: argparse.Namespace) -> int:
    instruction_set = _load(args)
    report = to_report((), lint_instructions(instruction_set), instruction_set.skipped)
    if args.format == "json":
        return _emit(report, args.format)
    findings = report["findings"]
    lines = [_finding_line(finding).strip() for finding in findings]
    lines.extend(_clean("skipped  %s: %s" % (s.id, s.reason)) for s in instruction_set.skipped)
    lines.append(
        "%d instructions checked, %d findings"
        % (len(instruction_set.instructions) + len(instruction_set.broken), len(findings))
    )
    sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_FINDINGS if findings else EXIT_OK


def cmd_explain(args: argparse.Namespace) -> int:
    instruction_set = _load(args)
    instruction_id = args.instruction_id
    instruction = next((r for r in instruction_set.instructions if r.id == instruction_id), None)
    # Only this instruction is linted, so another one's slow pattern cannot get in the way.
    one = InstructionSet(
        (), tuple(b for b in instruction_set.broken if b.id == instruction_id), ()
    )
    linted = lint_instructions(one) + (lint_instruction(instruction) if instruction else ())
    findings = to_report((), linted, ())["findings"]
    if instruction is None:
        for skipped in instruction_set.skipped:
            if skipped.id == instruction_id:
                raise InstructionError(
                    "instruction %s was skipped: %s" % (instruction_id, skipped.reason)
                )
        if not any(broken.id == instruction_id for broken in instruction_set.broken):
            known = [r.id for r in instruction_set.instructions]
            known += [b.id for b in instruction_set.broken]
            import difflib  # only needed for a mistake, and slow to import

            close = difflib.get_close_matches(instruction_id, known, n=1)
            hint = ", did you mean %s?" % close[0] if close else ""
            raise InstructionError("unknown instruction %s%s" % (instruction_id, hint))
    else:
        changes = read_changes(args)
        traces = [evaluate_file(instruction, change, changes) for change in changes]
        names = CONDITIONS if instruction.unless_changed else CONDITIONS[1:]
        if not changes and instruction.empty_diff:
            sys.stdout.write("Instruction %s\nApplies: it asks to run on an empty diff.\n" % instruction_id)
        else:
            reasons = [
                _tried(instruction, change, trace.failed) if trace.failed else ""
                for change, trace in zip(changes, traces)
            ]
            sys.stdout.write(render_explain(instruction_id, traces, names, reasons))
    if findings:
        sys.stdout.write("\nFindings:\n" + "\n".join(map(_finding_line, findings)) + "\n")
    return EXIT_FINDINGS if findings else EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as stop:  # argparse exits for --help and bad usage
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    # A console that cannot encode a character should not turn a result into a crash.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="backslashreplace")
    try:
        return args.run(args)
    except (InstructionError, DiffError, OSError, UnicodeError) as error:
        return _fail(str(error), EXIT_USAGE)
    except KeyboardInterrupt:
        return _fail("interrupted", 130)
    except Exception as error:  # exit 1 means findings, so a crash must not use it
        return _fail("internal error: %s: %s" % (type(error).__name__, error), EXIT_USAGE)


def _fail(message: str, status: int) -> int:
    if sys.stderr is not None:
        sys.stderr.write("trigger-based-context-injection: %s\n" % _clean(message))
    return status
