"""Rule files: frontmatter, imports of path-only formats, globs and examples."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Pattern, Sequence, Tuple, Union

Value = Union[str, bool, List[str]]

FORMATS = ("native", "claude", "cursor", "copilot")


class RuleError(ValueError):
    """A rule file, glob, regex or example is invalid."""


@dataclass(frozen=True)
class Example:
    raw: str
    path: str
    side: Optional[str]  # "added", "removed", or None for a bare path
    text: Optional[str]


@dataclass(frozen=True)
class Glob:
    source: str  # as written in the rule file
    regex: Pattern[str]


@dataclass(frozen=True)
class Rule:
    id: str
    file: str
    format: str  # one of FORMATS
    description: str = ""
    body: str = ""
    paths: Tuple[Glob, ...] = ()
    exclude: Tuple[Glob, ...] = ()
    added: Tuple[Pattern[str], ...] = ()
    removed: Tuple[Pattern[str], ...] = ()
    unless: Tuple[Pattern[str], ...] = ()
    always: bool = False
    match: Tuple[Example, ...] = ()
    skip: Tuple[Example, ...] = ()
    allow: Tuple[Tuple[str, str], ...] = ()  # (code, reason)


@dataclass(frozen=True)
class BrokenRule:
    id: str
    file: str
    error: str


@dataclass(frozen=True)
class SkippedRule:
    id: str
    file: str
    reason: str


@dataclass(frozen=True)
class RuleSet:
    rules: Tuple[Rule, ...]  # sorted by id
    broken: Tuple[BrokenRule, ...] = ()
    skipped: Tuple[SkippedRule, ...] = ()


def split_frontmatter(text: str) -> Tuple[str, str]:
    """Return (frontmatter, body). Frontmatter is "" when there is none."""
    raise NotImplementedError


def parse_frontmatter(source: str) -> Dict[str, Value]:
    """Parse the strict YAML subset. Raises RuleError."""
    raise NotImplementedError


def parse_foreign_frontmatter(source: str) -> Dict[str, Value]:
    """Parse another tool's frontmatter leniently."""
    raise NotImplementedError


def compile_glob(source: str) -> Glob:
    """Compile a root-anchored glob. Raises RuleError."""
    raise NotImplementedError


def parse_example(raw: str) -> Example:
    """Parse "path", "path: line" or "path: -line". Raises RuleError."""
    raise NotImplementedError


def detect_format(path: Path) -> str:
    """Return one of FORMATS from the file's name and location."""
    raise NotImplementedError


def parse_rule(text: str, rule_id: str, file: str, format: str = "native") -> Union[Rule, SkippedRule]:
    """Build one rule from file contents. Raises RuleError."""
    raise NotImplementedError


def load_rules(directories: Sequence[Path]) -> RuleSet:
    """Load every rule under the directories.

    Raises RuleError for a missing directory, no rule files or a duplicate id.
    """
    raise NotImplementedError
