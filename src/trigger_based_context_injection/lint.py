"""Reject invalid, broad, narrow, untested and failing triggers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List, Pattern, Sequence, Tuple

from .match import MatchError, _watchdog, evaluate_file, example_change, match_instruction
from .instructions import Glob, Instruction, InstructionSet

CODES = ("invalid", "broad", "narrow", "untested", "failed")
ALLOWABLE = ("broad", "narrow", "untested")
CATCH_ALL_SHARE = 0.75  # globs matching more than this share of PROBE_PATHS are broad
PROBE_PATHS = tuple(
    "README.md Makefile LICENSE ops/Dockerfile a.py tools/setup.cfg src/app.py src/pkg/util.py"
    " src/index.ts web/ui/Button.tsx web/site.css web/page.html cmd/main.go lib/core.rs"
    " app/models/user.rb db/schema.sql scripts/build.sh docs/guide.md config/app.yml"
    " package.json tests/test_app.py assets/logo.svg bin/run api/v1/Server.java".split()
)
WINDOW = 3  # corpus lines joined to test a pattern that spans lines
WINDOW_SHARE = 0.50  # an `added_text` pattern hitting more windows than this is broad
LIST_SHARE = 0.40  # the same limit for all of an instruction's patterns together
UNLESS_SHARE = 0.50  # `unless` cancelling more than this would silence the instruction
OTHER_FILE_SHARE = 0.90  # the limit when `paths` only names files unlike CORPUS
CODE_SUFFIXES = tuple(
    ".py .js .jsx .ts .tsx .go .java .rs .rb .sql .sh .html .css .json .yml .yaml .md".split()
)
BROAD_SHARE = 0.20  # a pattern hitting more than this share of CORPUS is broad
# Invented lines in several languages.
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


def _finding(instruction: Instruction, code: str, detail: str) -> Finding:
    return Finding(instruction.id, instruction.file, code, detail)


def _is_code(glob: Glob) -> bool:
    """Whether the glob can name the kind of file CORPUS is drawn from."""
    for segments in glob.alternatives:
        name = segments[-1]
        suffix = name[name.rfind(".") :] if "." in name else ""
        if suffix in CODE_SUFFIXES or (not suffix and ("*" in name or "?" in name)):
            return True
        if "*" in suffix or "?" in suffix:
            return True
    return False


def _shares(patterns: Sequence[Pattern[str]]) -> Tuple[List[float], float]:
    """The share of CORPUS each pattern hits, and the share any of them hits."""
    with _watchdog() as dog:
        hits = [{i for i, line in enumerate(CORPUS) if dog.search(p, line)} for p in patterns]
    union = set().union(*hits)
    return [len(one) / len(CORPUS) for one in hits], len(union) / len(CORPUS)


def _catch_all(globs: Sequence[Glob]) -> List[str]:
    matched = sum(1 for path in PROBE_PATHS if any(g.matches(path) for g in globs))
    if matched / len(PROBE_PATHS) > CATCH_ALL_SHARE:
        return ["glob %s" % ", ".join(g.source for g in globs)]
    return []


def _broad_text(patterns: Sequence[Pattern[str]]) -> List[str]:
    windows = ["\n".join(CORPUS[i : i + WINDOW]) for i in range(len(CORPUS) - WINDOW + 1)]
    details = []
    with _watchdog() as dog:
        for pattern in patterns:
            share = sum(bool(dog.search(pattern, window)) for window in windows) / len(windows)
            if share > WINDOW_SHARE:
                details.append(
                    "pattern %s matches %.0f%% of runs of %d ordinary code lines"
                    % (pattern.pattern, share * 100, WINDOW)
                )
    return details


def check_broad(instruction: Instruction) -> Tuple[Finding, ...]:
    details = []
    patterns = instruction.added + instruction.removed
    if instruction.any_change:
        details += _catch_all(instruction.any_change)
    details += _broad_text(instruction.added_text + instruction.removed_text)
    if not instruction.has_patterns and instruction.paths:
        details += _catch_all(instruction.paths)
    elif patterns:
        other = bool(instruction.paths) and not any(map(_is_code, instruction.paths))
        limit = OTHER_FILE_SHARE if other else BROAD_SHARE
        shares, together = _shares(patterns)
        for pattern, share in zip(patterns, shares):
            if share > limit:
                details.append(
                    "pattern %s matches %.0f%% of ordinary code lines"
                    % (pattern.pattern, share * 100)
                )
        if not details and len(patterns) > 1 and together > max(limit, LIST_SHARE):
            details.append(
                "the patterns together match %.0f%% of ordinary code lines" % (together * 100)
            )
    return tuple(_finding(instruction, "broad", d) for d in details)


def _deep_paths(segments: Sequence[str]) -> List[str]:
    """Invented paths that fit a glob, with `**` standing for one and two folders."""
    paths = []
    for folders in (["zq1"], ["zq1", "zq2"]):
        out: List[str] = []
        for segment in segments:
            out += folders if segment == "**" else [segment.replace("*", "zq").replace("?", "z")]
        paths.append("/".join(out))
    return paths


def _check_exclusions(instruction: Instruction) -> List[str]:
    """`exclude` and `unless` entries that cancel most of what the instruction is for."""
    details = []
    if instruction.exclude:
        for glob in instruction.paths + instruction.any_change:
            paths = [p for s in glob.alternatives if "**" in s for p in _deep_paths(s)]
            if paths and all(any(x.matches(p) for x in instruction.exclude) for p in paths):
                details.append("exclude cancels everything below folders in glob " + glob.source)
    if instruction.unless:
        for pattern, share in zip(instruction.unless, _shares(instruction.unless)[0]):
            if share > UNLESS_SHARE:
                details.append(
                    "unless pattern %s cancels %.0f%% of ordinary code lines"
                    % (pattern.pattern, share * 100)
                )
    return details


def check_narrow(instruction: Instruction) -> Tuple[Finding, ...]:
    """Triggers no `match` example exercises. Imported instructions cannot carry examples."""
    if instruction.format != "native":
        return ()
    details = []
    changes = [example_change(e) for e in instruction.match]
    bare = replace(
        instruction, paths=(), exclude=(), any_change=(), unless_changed=(),
        added=(), removed=(), added_text=(), removed_text=(), unless=(),
    )
    for glob in instruction.paths + instruction.any_change:
        only = replace(bare, paths=(glob,))
        if not any(evaluate_file(only, c).applies for c in changes):
            details.append("glob %s is satisfied by no match example" % glob.source)
    for side, patterns in (("added", instruction.added), ("removed", instruction.removed)):
        for pattern in patterns:
            with _watchdog() as dog:
                hit = any(
                    e.side == side and any(dog.search(pattern, t) for t in (e.text or "").split("\n"))
                    for e in instruction.match
                )
            if not hit:
                details.append("%s pattern %s hits no match example" % (side, pattern.pattern))
    for side, patterns in (
        ("added", instruction.added_text),
        ("removed", instruction.removed_text),
    ):
        for pattern in patterns:
            with _watchdog() as dog:
                hit = any(e.side == side and dog.search(pattern, e.text or "") for e in instruction.match)
            if not hit:
                details.append("%s_text pattern %s hits no match example" % (side, pattern.pattern))
    details += _check_exclusions(instruction)
    return tuple(_finding(instruction, "narrow", d) for d in details)


def check_untested(instruction: Instruction) -> Tuple[Finding, ...]:
    if instruction.always or instruction.format != "native":
        return ()
    details = []
    if len({(e.path, e.side, e.text) for e in instruction.match}) < 2:
        details.append("fewer than two distinct match examples")
    if not instruction.skip:
        details.append("no skip example")
    return tuple(_finding(instruction, "untested", d) for d in details)


def check_examples(instruction: Instruction) -> Tuple[Finding, ...]:
    """`failed` findings, using match.example_change and match.match_instruction."""
    details = []
    for examples, expected, problem in (
        (instruction.match, True, "match example does not apply: "),
        (instruction.skip, False, "skip example applies: "),
    ):
        for example in examples:
            if (match_instruction(instruction, (example_change(example),)) is not None) != expected:
                details.append(problem + example.raw)
    return tuple(_finding(instruction, "failed", d) for d in details)


def lint_instruction(instruction: Instruction) -> Tuple[Finding, ...]:
    """All findings for one instruction, after applying its `allow` entries."""
    allowed = {code for code, _ in instruction.allow if code in ALLOWABLE}
    findings = (
        check_broad(instruction)
        + check_narrow(instruction)
        + check_untested(instruction)
        + check_examples(instruction)
    )
    return tuple(f for f in findings if f.code not in allowed)


def lint_instructions(instruction_set: InstructionSet) -> Tuple[Finding, ...]:
    """Findings for all instructions, broken ones as `invalid`, sorted by id, code, detail."""
    findings = [Finding(b.id, b.file, "invalid", b.error) for b in instruction_set.broken]
    for instruction in instruction_set.instructions:
        try:
            findings.extend(lint_instruction(instruction))
        except MatchError as error:
            findings.append(_finding(instruction, "invalid", str(error)))
    return tuple(sorted(findings, key=lambda f: (f.id, f.code, f.detail)))
