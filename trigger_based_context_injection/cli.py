"""Arguments, input, rendering and exit codes."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .diff import DiffError, parse_diff
from .lint import Finding, lint_rules
from .match import Match, Trace, evaluate_file, match_rules
from .rules import RuleError, RuleSet, SkippedRule, load_rules

DEFAULT_RULES = ".rules"
MAX_HITS = 5
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2


CONDITIONS = ("paths", "exclude", "patterns", "unless")


def build_parser() -> argparse.ArgumentParser:
    rules = argparse.ArgumentParser(add_help=False)
    rules.add_argument(
        "--rules",
        action="append",
        metavar="DIR",
        help="rules directory, may repeat (default: %s)" % DEFAULT_RULES,
    )
    diff = argparse.ArgumentParser(add_help=False)
    diff.add_argument("--diff", metavar="FILE", help="unified diff to read (default: stdin)")
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--format", choices=("json", "text"), default="text")

    parser = argparse.ArgumentParser(
        prog="trigger-based-context-injection",
        description="Which written rules apply to this diff, and why.",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.required = True

    check = commands.add_parser(
        "check", parents=[rules, diff, output], help="match rules against a diff and lint them"
    )
    check.add_argument("--body", action="store_true", help="include rule text in the output")
    check.set_defaults(run=cmd_check)

    lint = commands.add_parser("lint", parents=[rules, output], help="reject weak triggers")
    lint.set_defaults(run=cmd_lint)

    explain = commands.add_parser(
        "explain", parents=[rules, diff], help="show why one rule did or did not apply"
    )
    explain.add_argument("rule_id", metavar="RULE_ID")
    explain.set_defaults(run=cmd_explain)
    return parser


def read_diff(path: Optional[str]) -> str:
    """Read the named file, or stdin when path is None or "-"."""
    # Bytes, so that newline translation never splits a changed line at a bare "\r".
    if path is None or path == "-":
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is None:
            return sys.stdin.read()
        data = buffer.read()
    else:
        data = Path(path).read_bytes()
    return data.decode("utf-8", errors="replace")


def to_report(
    matches: Sequence[Match],
    findings: Sequence[Finding],
    skipped: Sequence[SkippedRule],
    include_body: bool = False,
) -> Dict[str, Any]:
    """The versioned JSON structure from the spec."""
    matched: List[Dict[str, Any]] = []
    for match in sorted(matches, key=lambda item: item.rule.id):
        entry: Dict[str, Any] = {
            "id": match.rule.id,
            "file": match.rule.file,
            "description": match.rule.description,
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
        if include_body:
            entry["body"] = match.rule.body
        matched.append(entry)
    return {
        "version": 1,
        "matched": matched,
        "findings": [
            {"id": f.id, "file": f.file, "code": f.code, "detail": f.detail} for f in findings
        ],
        "skipped": [{"id": s.id, "file": s.file, "reason": s.reason} for s in skipped],
    }


def _clean(value: str) -> str:
    """Escape control characters, so diff or rule text cannot drive the terminal."""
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
    for rule in report["matched"]:
        title = rule["id"]
        if rule["description"]:
            title += ": " + rule["description"]
        out.append(_clean(title))
        if not rule["why"]:
            out.append("  always applies")
        out.extend(_hit_line(hit) for hit in rule["why"])
        more = rule["total"] - len(rule["why"])
        if more > 0:
            out.append("  ... and %d more" % more)
        if rule.get("body", "").strip():
            out.append("")
            out.extend("    " + _clean(line) for line in rule["body"].strip().splitlines())
        out.append("")
    if not report["matched"]:
        out.extend(["No rules matched.", ""])
    if report["findings"]:
        out.append("Findings:")
        out.extend(_finding_line(finding) for finding in report["findings"])
        out.append("")
    if report["skipped"]:
        out.append("Skipped:")
        out.extend(_clean("  %(id)s: %(reason)s  [%(file)s]" % s) for s in report["skipped"])
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def render_explain(rule_id: str, traces: Sequence[Trace]) -> str:
    out = [_clean("Rule %s" % rule_id)]
    if not traces:
        out.append("The diff is empty, so nothing can match.")
    for trace in traces:
        verdict = "applies" if trace.failed is None else "does not apply"
        out.extend(["", _clean("%s: %s" % (trace.path, verdict))])
        status = "pass"
        for name in CONDITIONS:
            if name == trace.failed:
                out.append("  %-8s  FAILED (first failure)" % name)
                status = "not reached"
            else:
                out.append("  %-8s  %s" % (name, status))
        if trace.failed is None:
            out.extend(
                _hit_line(vars(hit)) for hit in trace.hits[:MAX_HITS] if hit.line is not None
            )
            if len(trace.hits) > MAX_HITS:
                out.append("  ... and %d more" % (len(trace.hits) - MAX_HITS))
    return "\n".join(out) + "\n"


def _load(args: argparse.Namespace) -> RuleSet:
    return load_rules([Path(directory) for directory in args.rules or [DEFAULT_RULES]])


def _emit(report: Dict[str, Any], output_format: str) -> int:
    if output_format == "json":
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(render_text(report))
    return EXIT_FINDINGS if report["findings"] else EXIT_OK


def cmd_check(args: argparse.Namespace) -> int:
    ruleset = _load(args)
    changes = parse_diff(read_diff(args.diff))
    report = to_report(
        match_rules(ruleset.rules, changes),
        lint_rules(ruleset),
        ruleset.skipped,
        include_body=args.body,
    )
    return _emit(report, args.format)


def cmd_lint(args: argparse.Namespace) -> int:
    ruleset = _load(args)
    report = to_report((), lint_rules(ruleset), ruleset.skipped)
    if args.format == "json":
        return _emit(report, args.format)
    findings = report["findings"]
    lines = [_finding_line(finding).strip() for finding in findings]
    lines.extend(_clean("skipped  %s: %s" % (s.id, s.reason)) for s in ruleset.skipped)
    lines.append(
        "%d rules checked, %d findings" % (len(ruleset.rules) + len(ruleset.broken), len(findings))
    )
    sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_FINDINGS if findings else EXIT_OK


def cmd_explain(args: argparse.Namespace) -> int:
    ruleset = _load(args)
    rule_id = args.rule_id
    findings = [f for f in to_report((), lint_rules(ruleset), ())["findings"] if f["id"] == rule_id]
    rule = next((r for r in ruleset.rules if r.id == rule_id), None)
    if rule is None:
        for skipped in ruleset.skipped:
            if skipped.id == rule_id:
                raise RuleError("rule %s was skipped: %s" % (rule_id, skipped.reason))
        if not any(broken.id == rule_id for broken in ruleset.broken):
            known = [r.id for r in ruleset.rules] + [b.id for b in ruleset.broken]
            close = difflib.get_close_matches(rule_id, known, n=1)
            hint = ", did you mean %s?" % close[0] if close else ""
            raise RuleError("unknown rule %s%s" % (rule_id, hint))
    else:
        changes = parse_diff(read_diff(args.diff))
        traces = [evaluate_file(rule, change) for change in changes]
        sys.stdout.write(render_explain(rule_id, traces))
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
    except (RuleError, DiffError, OSError, UnicodeError) as error:
        sys.stderr.write("trigger-based-context-injection: %s\n" % _clean(str(error)))
        return EXIT_USAGE
