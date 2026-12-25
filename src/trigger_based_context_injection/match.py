"""The one evaluator behind check, explain and example tests. No I/O.

Python's ``re`` has no timeout, so one bad pattern can backtrack for hours. Every
search here runs under a CPU-time watchdog where the platform has one (Unix, main
thread). Elsewhere, patterns with a risky shape are refused before they run; that
check is a heuristic and misses some slow patterns. Either way the result is a
MatchError, never an instruction that silently stops matching.
"""

from __future__ import annotations

import re
import signal
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterator, Optional, Pattern, Sequence, Tuple

from .diff import FileChange, Line
from .instructions import Example, Glob, Instruction, InstructionError

try:  # Python 3.11+
    from re import _parser as sre_parse  # type: ignore[attr-defined]
except ImportError:
    import sre_parse  # type: ignore[no-redef]

# CPU seconds. A single search is stopped after between one and two of these.
SEARCH_BUDGET = 1.0


class MatchError(InstructionError):
    """A pattern could not be run safely."""


@dataclass(frozen=True)
class Hit:
    path: str
    glob: Optional[str]  # None when the instruction has no paths
    side: Optional[str] = None
    line: Optional[int] = None
    pattern: Optional[str] = None
    text: Optional[str] = None


@dataclass(frozen=True)
class Trace:
    """How one instruction fared against one file."""

    path: str
    hits: Tuple[Hit, ...]
    failed: Optional[str]  # None if it applied, else "paths", "exclude", "patterns" or "unless"

    @property
    def applies(self) -> bool:
        return self.failed is None


@dataclass(frozen=True)
class Match:
    instruction: Instruction
    hits: Tuple[Hit, ...]  # every hit, sorted by path, line, side; cli caps them


def _nodes(value: Any) -> Iterator[Tuple[Any, Any]]:
    """Every (opcode, argument) pair in a parsed pattern, depth first."""
    if isinstance(value, sre_parse.SubPattern):
        for op, argument in value:
            yield op, argument
            yield from _nodes(argument)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _nodes(item)


def _has_separator(body: Any) -> bool:
    """Whether each pass through a repeated body must consume a fixed character."""
    for op, argument in body:
        if op is sre_parse.LITERAL:
            return True
        if op is sre_parse.SUBPATTERN and _has_separator(argument[-1]):
            return True
    return False


@lru_cache(maxsize=None)
def _is_risky(source: str, flags: int) -> bool:
    """An unbounded repeat inside another, with nothing fixed to split the passes."""
    repeats = (sre_parse.MAX_REPEAT, sre_parse.MIN_REPEAT)

    def unbounded(op: Any, argument: Any) -> bool:
        return op in repeats and argument[1] == sre_parse.MAXREPEAT

    return any(
        unbounded(op, argument)
        and not _has_separator(argument[2])
        and any(unbounded(*inner) for inner in _nodes(argument[2]))
        for op, argument in _nodes(sre_parse.parse(source, flags))
    )


class _Watchdog:
    """Runs searches, stopping one that is still going a whole tick later."""

    def __init__(self) -> None:
        self.armed = False
        self.count = 0
        self.seen = -1
        self.current: Optional[Pattern[str]] = None

    def tick(self, signum: int, frame: Any) -> None:
        if self.current is not None and self.seen == self.count:
            raise MatchError(
                f"pattern {self.current.pattern!r} took too long on one line "
                "(catastrophic backtracking?)"
            )
        self.seen = self.count

    def search(self, pattern: Pattern[str], text: str) -> bool:
        if not self.armed and _is_risky(pattern.pattern, pattern.flags):
            raise MatchError(
                f"pattern {pattern.pattern!r} nests unbounded repeats and cannot be "
                "time-limited here"
            )
        self.count += 1
        self.current = pattern
        try:
            return pattern.search(text) is not None
        finally:
            self.current = None


@contextmanager
def _watchdog() -> Iterator[_Watchdog]:
    dog = _Watchdog()
    # CPU time, so a loaded machine does not cause false timeouts. A timer that
    # someone else is already using is left alone.
    usable = (
        hasattr(signal, "setitimer")
        and threading.current_thread() is threading.main_thread()
        and signal.getitimer(signal.ITIMER_VIRTUAL)[0] == 0
    )
    if not usable:
        yield dog
        return
    previous = signal.signal(signal.SIGVTALRM, dog.tick)
    try:
        signal.setitimer(signal.ITIMER_VIRTUAL, SEARCH_BUDGET, SEARCH_BUDGET)
        dog.armed = True
        yield dog
    finally:
        signal.setitimer(signal.ITIMER_VIRTUAL, 0)
        signal.signal(signal.SIGVTALRM, signal.SIG_DFL if previous is None else previous)


def _matching_glob(globs: Sequence[Glob], path: str) -> Optional[Glob]:
    return next((glob for glob in globs if glob.matches(path)), None)


def _line_pattern(instruction: Instruction, line: Line, dog: _Watchdog) -> Tuple[Optional[str], bool]:
    """Return (first pattern that hits the line, whether `unless` cancelled it)."""
    patterns = instruction.added if line.side == "added" else instruction.removed
    for pattern in patterns:
        if dog.search(pattern, line.text):
            if any(dog.search(unless, line.text) for unless in instruction.unless):
                return None, True
            return pattern.pattern, False
    return None, False


def _evaluate(instruction: Instruction, change: FileChange, dog: _Watchdog) -> Trace:
    name = change.paths[0]
    if instruction.always:
        return Trace(name, (), None)

    # A rename or copy has two paths; one of them must pass both tests by itself.
    included = False
    for path in change.paths:
        glob = _matching_glob(instruction.paths, path)
        if instruction.paths and glob is None:
            continue
        included = True
        if _matching_glob(instruction.exclude, path) is None:
            break
    else:
        return Trace(name, (), "exclude" if included else "paths")

    source = glob.source if glob else None
    if not instruction.added and not instruction.removed:
        return Trace(name, (Hit(path, source),), None)

    hits = []
    cancelled = False
    for line in change.lines:
        pattern, was_cancelled = _line_pattern(instruction, line, dog)
        cancelled = cancelled or was_cancelled
        if pattern is not None:
            hits.append(Hit(path, source, line.side, line.number, pattern, line.text))
    if hits:
        return Trace(name, tuple(sorted(hits, key=_hit_order)), None)
    return Trace(name, (), "unless" if cancelled else "patterns")


def _hit_order(hit: Hit) -> Tuple[str, int, str]:
    return hit.path, hit.line or 0, hit.side or ""


def evaluate_file(instruction: Instruction, change: FileChange) -> Trace:
    with _watchdog() as dog:
        return _evaluate(instruction, change, dog)


def match_instruction(instruction: Instruction, changes: Sequence[FileChange]) -> Optional[Match]:
    """Return None if the instruction does not apply. `always` applies to any non-empty diff."""
    with _watchdog() as dog:
        traces = [_evaluate(instruction, change, dog) for change in changes]
    applied = [trace for trace in traces if trace.applies]
    if not applied:
        return None
    hits = (hit for trace in applied for hit in trace.hits)
    return Match(instruction, tuple(sorted(hits, key=_hit_order)))


def match_instructions(
    instructions: Sequence[Instruction], changes: Sequence[FileChange]
) -> Tuple[Match, ...]:
    """Matches sorted by instruction id."""
    ordered = sorted(instructions, key=lambda r: r.id)
    matches = (match_instruction(instruction, changes) for instruction in ordered)
    return tuple(match for match in matches if match is not None)


def example_change(example: Example) -> FileChange:
    """The one-file change an example stands for, so lint uses the same evaluator."""
    lines: Tuple[Line, ...] = ()
    if example.side is not None:
        lines = (Line(example.side, 1, example.text or ""),)
    return FileChange(example.path, example.path, lines)
