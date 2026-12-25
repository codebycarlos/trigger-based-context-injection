"""Reject invalid, broad, narrow, untested and failing triggers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Tuple

from .match import evaluate_file, example_change, match_rule
from .rules import Rule, RuleSet

CODES = ("invalid", "broad", "narrow", "untested", "failed")
ALLOWABLE = ("broad", "narrow", "untested")
CATCH_ALL_GLOBS = ("**", "**/*", "*/**")
BROAD_SHARE = 0.20  # a pattern hitting more than this share of CORPUS is broad
# Invented lines in several languages; blank lines are tested separately.
CORPUS: Tuple[str, ...] = (
    'import os',
    'import sys',
    'from pathlib import Path',
    'from typing import List, Optional',
    'def load_settings(path):',
    '    with open(path) as handle:',
    '        return json.load(handle)',
    '    """Return the items that are still pending."""',
    '    pending = [item for item in items if not item.done]',
    '    for name, value in values.items():',
    '        if value is None:',
    '            continue',
    '        result[name] = value',
    '    return result',
    'class Invoice:',
    '    def __init__(self, total):',
    '        self.total = total',
    '    # retry once before giving up',
    '    try:',
    '        response = client.get(url, timeout=5)',
    '    except TimeoutError:',
    '        logger.warning("request timed out")',
    '        raise',
    '    else:',
    '        count += 1',
    '    while queue:',
    '        node = queue.pop()',
    '    assert result == expected',
    '    print(f"processed {count} rows")',
    '    yield chunk',
    'if __name__ == "__main__":',
    '    main()',
    "import React from 'react';",
    "import { useEffect, useState } from 'react';",
    'export function Button({ label, onClick }) {',
    '  const [open, setOpen] = useState(false);',
    '  useEffect(() => {',
    '    return () => clearTimeout(timer);',
    '  }, [timer]);',
    '  return (',
    '    <button type="button" onClick={onClick}>',
    '      {label}',
    '    </button>',
    '  );',
    '}',
    'export default Button;',
    'const total = items.reduce((sum, item) => sum + item.price, 0);',
    'let index = 0;',
    'if (!user) {',
    '  return null;',
    '}',
    '} else {',
    '  });',
    '  }',
    '    }',
    '  )',
    '];',
    '  ],',
    '{',
    '};',
    '});',
    '// keep the order stable',
    '/**',
    ' * Formats a date for the header.',
    ' */',
    'const response = await fetch(url);',
    'const data = await response.json();',
    "throw new Error('missing id');",
    'console.log(data);',
    'interface Props {',
    '  title: string;',
    '  count?: number;',
    'type Handler = (event: Event) => void;',
    'package main',
    'func (s *Server) Start(ctx context.Context) error {',
    '\tif err != nil {',
    '\t\treturn err',
    '\t}',
    '\tdefer file.Close()',
    'public class OrderService {',
    '    private final Repository repository;',
    '    @Override',
    '    public String toString() {',
    '        return name;',
    'fn main() {',
    '    let mut total = 0;',
    '    match command {',
    '        Some(value) => value,',
    'def index',
    '  @users = User.where(active: true)',
    'end',
    "require 'spec_helper'",
    'SELECT id, name FROM accounts',
    "WHERE created_at > now() - interval '1 day'",
    'ORDER BY name;',
    '#!/bin/sh',
    'set -eu',
    'echo "building"',
    'cd "$ROOT_DIR"',
    '<div class="card">',
    '  <h2>Summary</h2>',
    '</div>',
    '.card {',
    '  display: flex;',
    '  margin: 0 auto;',
    '  "name": "example",',
    '  "version": "1.0.0",',
    '  "private": true,',
    'name: build',
    'on: [push]',
    '  steps:',
    '    - run: make test',
    '# Getting started',
    'Run the tests before you open a change.',
    '- Add a note to the changelog.',
)


@dataclass(frozen=True)
class Finding:
    id: str
    file: str
    code: str  # one of CODES
    detail: str


def _finding(rule: Rule, code: str, detail: str) -> Finding:
    return Finding(rule.id, rule.file, code, detail)


def check_broad(rule: Rule) -> Tuple[Finding, ...]:
    details = []
    patterns = rule.added + rule.removed
    if not patterns:
        details += ["glob " + g.source for g in rule.paths if g.source in CATCH_ALL_GLOBS]
    for pattern in patterns:
        if pattern.search(""):
            details.append("pattern %s matches an empty line" % pattern.pattern)
            continue
        share = sum(1 for line in CORPUS if pattern.search(line)) / len(CORPUS)
        if share > BROAD_SHARE:
            details.append(
                "pattern %s matches %.0f%% of ordinary code lines" % (pattern.pattern, share * 100)
            )
    return tuple(_finding(rule, "broad", d) for d in details)


def check_narrow(rule: Rule) -> Tuple[Finding, ...]:
    """Triggers no `match` example exercises. Imported rules cannot carry examples."""
    if rule.format != "native":
        return ()
    details = []
    changes = [example_change(e) for e in rule.match]
    for glob in rule.paths:
        only = replace(rule, paths=(glob,), exclude=(), added=(), removed=(), unless=())
        if not any(evaluate_file(only, c).applies for c in changes):
            details.append("glob %s is satisfied by no match example" % glob.source)
    for side, patterns in (("added", rule.added), ("removed", rule.removed)):
        for pattern in patterns:
            if not any(e.side == side and pattern.search(e.text or "") for e in rule.match):
                details.append("%s pattern %s hits no match example" % (side, pattern.pattern))
    return tuple(_finding(rule, "narrow", d) for d in details)


def check_untested(rule: Rule) -> Tuple[Finding, ...]:
    if rule.always or rule.format != "native":
        return ()
    details = []
    if len({(e.path, e.side, e.text) for e in rule.match}) < 2:
        details.append("fewer than two distinct match examples")
    if not rule.skip:
        details.append("no skip example")
    return tuple(_finding(rule, "untested", d) for d in details)


def check_examples(rule: Rule) -> Tuple[Finding, ...]:
    """`failed` findings, using match.example_change and match.match_rule."""
    details = []
    for examples, expected, problem in (
        (rule.match, True, "match example does not apply: "),
        (rule.skip, False, "skip example applies: "),
    ):
        for example in examples:
            if (match_rule(rule, (example_change(example),)) is not None) != expected:
                details.append(problem + example.raw)
    return tuple(_finding(rule, "failed", d) for d in details)


def lint_rule(rule: Rule) -> Tuple[Finding, ...]:
    """All findings for one rule, after applying its `allow` entries."""
    allowed = {code for code, _ in rule.allow if code in ALLOWABLE}
    findings = (
        check_broad(rule) + check_narrow(rule) + check_untested(rule) + check_examples(rule)
    )
    return tuple(f for f in findings if f.code not in allowed)


def lint_rules(ruleset: RuleSet) -> Tuple[Finding, ...]:
    """Findings for all rules, broken ones as `invalid`, sorted by id, code, detail."""
    findings = [Finding(b.id, b.file, "invalid", b.error) for b in ruleset.broken]
    for rule in ruleset.rules:
        findings.extend(lint_rule(rule))
    return tuple(sorted(findings, key=lambda f: (f.id, f.code, f.detail)))
