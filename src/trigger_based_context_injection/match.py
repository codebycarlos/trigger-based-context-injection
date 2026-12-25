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
from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Iterator, List, Optional, Pattern, Sequence, Tuple, TypeVar

from .diff import FileChange, Line
from .instructions import Example, Glob, Instruction, InstructionError

try:  # Python 3.11+
    from re import _parser as sre_parse  # type: ignore[attr-defined]
except ImportError:
    import sre_parse  # type: ignore[no-redef]

# CPU seconds. A single search is stopped after between one and two of these.
SEARCH_BUDGET = 1.0
TEXT_TICKS = 5  # a search over all of a file's lines gets this many budgets

Result = TypeVar("Result")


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
    # None if it applied, else "others", "paths", "exclude", "patterns" or "unless"
    failed: Optional[str]
    unchecked: bool = False  # applied on its path alone; the lines are unknown

    @property
    def applies(self) -> bool:
        return self.failed is None


@dataclass(frozen=True)
class Match:
    instruction: Instruction
    hits: Tuple[Hit, ...]  # every hit, sorted by path, line, side; cli caps them
    unchecked: bool = False  # no file applied with its lines tested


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
        self.stalled = 0
        self.ticks = 1
        self.current: Optional[Pattern[str]] = None

    def tick(self, signum: int, frame: Any) -> None:
        if self.current is not None:
            self.stalled = self.stalled + 1 if self.seen == self.count else 0
            if self.stalled >= self.ticks:
                where = "one line" if self.ticks == 1 else "one file's lines"
                raise MatchError(
                    f"pattern {self.current.pattern!r} took too long on {where} "
                    "(catastrophic backtracking?)"
                )
        self.seen = self.count

    def run(self, pattern: Pattern[str], work: Callable[[], Result], ticks: int = 1) -> Result:
        if not self.armed and _is_risky(pattern.pattern, pattern.flags):
            raise MatchError(
                f"pattern {pattern.pattern!r} nests unbounded repeats and cannot be "
                "time-limited here"
            )
        self.count += 1
        self.stalled = 0
        self.ticks = ticks
        self.current = pattern
        try:
            return work()
        finally:
            self.current = None

    def search(self, pattern: Pattern[str], text: str) -> bool:
        return self.run(pattern, lambda: pattern.search(text) is not None)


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


def _text_start(
    instruction: Instruction, pattern: Pattern[str], lines: Sequence[Line], dog: _Watchdog
) -> Tuple[Optional[Line], bool]:
    """Search the joined lines. Return (line the first standing match starts on, cancelled).

    `unless` cancels a match when it hits any line the match covers.
    """
    text = "\n".join(line.text for line in lines)
    starts: List[int] = [0]
    for line in lines[:-1]:
        starts.append(starts[-1] + len(line.text) + 1)

    def work() -> Tuple[Optional[Line], bool]:
        cancelled = False
        for found in pattern.finditer(text):
            first = bisect_right(starts, found.start()) - 1
            last = bisect_right(starts, max(found.start(), found.end() - 1))
            if any(u.search(line.text) for line in lines[first:last] for u in instruction.unless):
                cancelled = True
                continue
            return lines[first], cancelled
        return None, cancelled

    for unless in instruction.unless:  # refuse a risky one before it runs inside `work`
        dog.run(unless, lambda: None)
    return dog.run(pattern, work, TEXT_TICKS)


def _pattern_hits(
    instruction: Instruction, change: FileChange, path: str, glob: Optional[str], dog: _Watchdog
) -> Tuple[List[Hit], bool]:
    """Every hit on the file's lines, and whether `unless` cancelled any."""
    hits = []
    cancelled = False
    for line in change.lines:
        pattern, was_cancelled = _line_pattern(instruction, line, dog)
        cancelled = cancelled or was_cancelled
        if pattern is not None:
            hits.append(Hit(path, glob, line.side, line.number, pattern, line.text))
    for side, patterns in (("added", instruction.added_text), ("removed", instruction.removed_text)):
        lines = [line for line in change.lines if line.side == side]
        for one in patterns if lines else ():
            start, was_cancelled = _text_start(instruction, one, lines, dog)
            cancelled = cancelled or was_cancelled
            if start is not None:
                hits.append(Hit(path, glob, side, start.number, one.pattern, start.text))
    return hits, cancelled


def _evaluate(
    instruction: Instruction, change: FileChange, changes: Sequence[FileChange], dog: _Watchdog
) -> Trace:
    name = change.paths[0]
    if instruction.always:
        return Trace(name, (), None)

    if any(
        _matching_glob(instruction.unless_changed, path)
        for other in changes
        for path in other.paths
    ):
        return Trace(name, (), "others")

    for path in change.paths:
        enough = _matching_glob(instruction.any_change, path)
        if enough and _matching_glob(instruction.exclude, path) is None:
            return Trace(name, (Hit(path, enough.source),), None)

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
    if not instruction.has_patterns:
        return Trace(name, (Hit(path, source),), None)
    if change.lines_unknown:
        return Trace(name, (Hit(path, source),), None, unchecked=True)

    hits, cancelled = _pattern_hits(instruction, change, path, source, dog)
    if hits:
        return Trace(name, tuple(sorted(hits, key=_hit_order)), None)
    return Trace(name, (), "unless" if cancelled else "patterns")


def _hit_order(hit: Hit) -> Tuple[str, int, str]:
    return hit.path, hit.line or 0, hit.side or ""


def evaluate_file(
    instruction: Instruction, change: FileChange, changes: Optional[Sequence[FileChange]] = None
) -> Trace:
    """`changes` is the whole diff, for conditions on other files; default just this one."""
    with _watchdog() as dog:
        return _evaluate(instruction, change, (change,) if changes is None else changes, dog)


def match_instruction(instruction: Instruction, changes: Sequence[FileChange]) -> Optional[Match]:
    """Return None if the instruction does not apply.

    `always` applies to any non-empty diff, and with `empty_diff` to an empty one too.
    """
    if not changes and instruction.always and instruction.empty_diff:
        return Match(instruction, ())
    with _watchdog() as dog:
        traces = [_evaluate(instruction, change, changes, dog) for change in changes]
    applied = [trace for trace in traces if trace.applies]
    if not applied:
        return None
    hits = (hit for trace in applied for hit in trace.hits)
    unchecked = all(trace.unchecked for trace in applied)
    return Match(instruction, tuple(sorted(hits, key=_hit_order)), unchecked)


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
        rows = (example.text or "").split("\n")
        lines = tuple(Line(example.side, number, row) for number, row in enumerate(rows, 1))
    return FileChange(example.path, example.path, lines)
