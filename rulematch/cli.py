"""Arguments, input, rendering and exit codes."""

from __future__ import annotations

import argparse
from typing import Any, Dict, Optional, Sequence

from .lint import Finding
from .match import Match, Trace
from .rules import SkippedRule

DEFAULT_RULES = ".rules"
MAX_HITS = 5
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    raise NotImplementedError


def read_diff(path: Optional[str]) -> str:
    """Read the named file, or stdin when path is None or "-"."""
    raise NotImplementedError


def to_report(
    matches: Sequence[Match],
    findings: Sequence[Finding],
    skipped: Sequence[SkippedRule],
    include_body: bool = False,
) -> Dict[str, Any]:
    """The versioned JSON structure from the spec."""
    raise NotImplementedError


def render_text(report: Dict[str, Any]) -> str:
    raise NotImplementedError


def render_explain(rule_id: str, traces: Sequence[Trace]) -> str:
    raise NotImplementedError


def cmd_check(args: argparse.Namespace) -> int:
    raise NotImplementedError


def cmd_lint(args: argparse.Namespace) -> int:
    raise NotImplementedError


def cmd_explain(args: argparse.Namespace) -> int:
    raise NotImplementedError


def main(argv: Optional[Sequence[str]] = None) -> int:
    raise NotImplementedError
