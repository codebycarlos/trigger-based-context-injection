"""Reject invalid, broad, narrow, untested and failing triggers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from .rules import Rule, RuleSet

CODES = ("invalid", "broad", "narrow", "untested", "failed")
ALLOWABLE = ("broad", "narrow", "untested")
CATCH_ALL_GLOBS = ("**", "**/*", "*/**")
BROAD_SHARE = 0.20  # a pattern hitting more than this share of CORPUS is broad
CORPUS: Tuple[str, ...] = ()  # ordinary code lines, filled by the lint owner


@dataclass(frozen=True)
class Finding:
    id: str
    file: str
    code: str  # one of CODES
    detail: str


def check_broad(rule: Rule) -> Tuple[Finding, ...]:
    raise NotImplementedError


def check_narrow(rule: Rule) -> Tuple[Finding, ...]:
    raise NotImplementedError


def check_untested(rule: Rule) -> Tuple[Finding, ...]:
    raise NotImplementedError


def check_examples(rule: Rule) -> Tuple[Finding, ...]:
    """`failed` findings, using match.example_change and match.match_rule."""
    raise NotImplementedError


def lint_rule(rule: Rule) -> Tuple[Finding, ...]:
    """All findings for one rule, after applying its `allow` entries."""
    raise NotImplementedError


def lint_rules(ruleset: RuleSet) -> Tuple[Finding, ...]:
    """Findings for all rules, broken ones as `invalid`, sorted by id, code, detail."""
    raise NotImplementedError
