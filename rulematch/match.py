"""The one evaluator behind check, explain and example tests. No I/O."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from .diff import FileChange
from .rules import Example, Rule


@dataclass(frozen=True)
class Hit:
    path: str
    glob: Optional[str]  # None when the rule has no paths
    side: Optional[str] = None
    line: Optional[int] = None
    pattern: Optional[str] = None
    text: Optional[str] = None


@dataclass(frozen=True)
class Trace:
    """How one rule fared against one file."""

    path: str
    hits: Tuple[Hit, ...]
    failed: Optional[str]  # None if it applied, else "paths", "exclude", "patterns" or "unless"

    @property
    def applies(self) -> bool:
        raise NotImplementedError


@dataclass(frozen=True)
class Match:
    rule: Rule
    hits: Tuple[Hit, ...]  # every hit, sorted by path, line, side; cli caps them


def evaluate_file(rule: Rule, change: FileChange) -> Trace:
    raise NotImplementedError


def match_rule(rule: Rule, changes: Sequence[FileChange]) -> Optional[Match]:
    """Return None if the rule does not apply. `always` applies to any non-empty diff."""
    raise NotImplementedError


def match_rules(rules: Sequence[Rule], changes: Sequence[FileChange]) -> Tuple[Match, ...]:
    """Matches sorted by rule id."""
    raise NotImplementedError


def example_change(example: Example) -> FileChange:
    """The one-file change an example stands for, so lint uses the same evaluator."""
    raise NotImplementedError
