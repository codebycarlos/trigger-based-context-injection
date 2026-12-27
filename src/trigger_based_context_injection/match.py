"""The one evaluator behind check, explain and example tests. No I/O.

Python's ``re`` has no timeout, so one bad pattern can backtrack for hours. Every
search here runs under a CPU-time watchdog where the platform has one (Unix, main
thread). Elsewhere, patterns with a risky shape are refused before they run; that
check is a heuristic and misses some patterns that run for ever, such as `(a|a)*b`.
Signals do not interrupt every search promptly, so only the first MAX_LINE characters
of a line are searched, and the cut is reported.

Many slow searches can each stay within that limit, so a run also has a deadline. An
instruction that reaches it is reported as not run.
"""

from __future__ import annotations

import re
import signal
import threading
import time
from bisect import bisect_right
from contextlib import contextmanager, nullcontext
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
TIME_LIMIT = 15.0  # wall-clock seconds for all the searches of one run
MAX_LINE = 10_000  # characters of a line that are searched; bounds quadratic patterns
MAX_TEXT = 200  # characters of a matched line that are reported
UNREADABLE = "binary or UTF-16 content, so patterns could not be tested"
CUT = "only the first {:,} characters of each long line were searched".format(MAX_LINE)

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
    gap: Optional[str] = None  # why some content went unsearched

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
        self.limit = 0.0
        self.deadline = float("inf")

    def check_deadline(self) -> None:
        if time.monotonic() > self.deadline:
            raise MatchError(
                f"not checked: the run reached its time limit of {self.limit:g} seconds"
            )

    def tick(self, signum: int, frame: Any) -> None:
        if self.current is not None:
            self.check_deadline()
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
        self.check_deadline()
        self.count += 1
        self.stalled = 0
        self.ticks = ticks
        self.current = pattern
        try:
            return work()
        finally:
            self.current = None

    def search(self, pattern: Pattern[str], text: str) -> Optional["re.Match[str]"]:
        # `run` without the extra calls: this is the hot path, once per line and pattern.
        if not self.armed and _is_risky(pattern.pattern, pattern.flags):
            self.run(pattern, lambda: None)  # raises
        self.check_deadline()
        self.count += 1
        self.stalled = 0
        self.ticks = 1
        self.current = pattern
        try:
            return pattern.search(text)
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


def _excerpt(text: str, position: int) -> str:
    """The part of a long line around the match, with "..." where it was cut."""
    if len(text) <= MAX_TEXT:
        return text
    start = max(0, min(position - MAX_TEXT // 4, len(text) - MAX_TEXT))
    end = start + MAX_TEXT
    return ("..." if start else "") + text[start:end] + ("..." if end < len(text) else "")


def _line_pattern(
    instruction: Instruction, line: Line, dog: _Watchdog
) -> Tuple[Optional[str], int, bool]:
    """Return (first pattern that hits the line, where, whether `unless` cancelled it)."""
    patterns = instruction.added if line.side == "added" else instruction.removed
    for pattern in patterns:
        text = line.text[:MAX_LINE]
        found = dog.search(pattern, text)
        if found:
            if any(dog.search(unless, text) for unless in instruction.unless):
                return None, 0, True
            return pattern.pattern, found.start(), False
    return None, 0, False


def _text_start(
    instruction: Instruction, pattern: Pattern[str], lines: Sequence[Line], dog: _Watchdog
) -> Tuple[Optional[Line], int, bool]:
    """Search the joined lines. Return (line the first standing match starts on, where, cancelled).

    `unless` cancels a match when it hits any line the match covers.
    """
    texts = [line.text[:MAX_LINE] for line in lines]
    text = "\n".join(texts)
    starts: List[int] = [0]
    for one in texts[:-1]:
        starts.append(starts[-1] + len(one) + 1)

    def work() -> Tuple[Optional[Line], int, bool]:
        cancelled = False
        for found in pattern.finditer(text):
            first = bisect_right(starts, found.start()) - 1
            last = bisect_right(starts, max(found.start(), found.end() - 1))
            if any(u.search(one) for one in texts[first:last] for u in instruction.unless):
                cancelled = True
                continue
            return lines[first], found.start() - starts[first], cancelled
        return None, 0, cancelled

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
        pattern, at, was_cancelled = _line_pattern(instruction, line, dog)
        cancelled = cancelled or was_cancelled
        if pattern is not None:
            hits.append(Hit(path, glob, line.side, line.number, pattern, _excerpt(line.text, at)))
    for side, patterns in (("added", instruction.added_text), ("removed", instruction.removed_text)):
        if not patterns:
            continue
        lines = [line for line in change.lines if line.side == side]
        for one in patterns if lines else ():
            start, at, was_cancelled = _text_start(instruction, one, lines, dog)
            cancelled = cancelled or was_cancelled
            if start is not None:
                hits.append(
                    Hit(path, glob, side, start.number, one.pattern, _excerpt(start.text, at))
                )
    return hits, cancelled


def _other_changed(
    instruction: Instruction, changes: Sequence[FileChange], also_changed: Sequence[str] = ()
) -> bool:
    """Whether `unless_changed` rules the instruction out. Once per diff, not once per file."""
    return bool(instruction.unless_changed) and any(
        _matching_glob(instruction.unless_changed, path)
        for path in [*(p for other in changes for p in other.paths), *also_changed]
    )


def _evaluate(
    instruction: Instruction, change: FileChange, others: bool, dog: _Watchdog
) -> Trace:
    name = change.paths[0]
    if instruction.always:
        return Trace(name, (), None)

    if others:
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
    gap = CUT if change.longest_line > MAX_LINE else None
    if hits:
        return Trace(name, tuple(sorted(hits, key=_hit_order)), None, gap=gap)
    if change.binary:
        gap = UNREADABLE
    return Trace(name, (), "unless" if cancelled else "patterns", gap=gap)


def _hit_order(hit: Hit) -> Tuple[str, int, str]:
    return hit.path, hit.line or 0, hit.side or ""


def evaluate_file(
    instruction: Instruction, change: FileChange, changes: Optional[Sequence[FileChange]] = None
) -> Trace:
    """`changes` is the whole diff, for conditions on other files; default just this one."""
    with _watchdog() as dog:
        others = _other_changed(instruction, (change,) if changes is None else changes)
        return _evaluate(instruction, change, others, dog)


def match_instruction(
    instruction: Instruction,
    changes: Sequence[FileChange],
    gaps: Optional[List[Tuple[str, str, str]]] = None,
    also_changed: Sequence[str] = (),
    dog: Optional[_Watchdog] = None,
) -> Optional[Match]:
    """Return None if the instruction does not apply.

    `gaps` collects (id, path, reason) for content that could not be searched.

    `always` applies to any non-empty diff, and with `empty_diff` to an empty one too.
    """
    if not changes and instruction.always and instruction.empty_diff:
        return Match(instruction, ())
    with _watchdog() if dog is None else nullcontext(dog) as dog:
        others = _other_changed(instruction, changes, also_changed)
        traces = [_evaluate(instruction, change, others, dog) for change in changes]
    if gaps is not None:
        gaps.extend((instruction.id, t.path, t.gap) for t in traces if t.gap)
    applied = [trace for trace in traces if trace.applies]
    if not applied:
        return None
    hits = (hit for trace in applied for hit in trace.hits)
    unchecked = all(trace.unchecked for trace in applied)
    return Match(instruction, tuple(sorted(hits, key=_hit_order)), unchecked)


def match_instructions(
    instructions: Sequence[Instruction],
    changes: Sequence[FileChange],
    errors: Optional[List[Tuple[Instruction, str]]] = None,
    gaps: Optional[List[Tuple[str, str, str]]] = None,
    also_changed: Sequence[str] = (),
    time_limit: float = TIME_LIMIT,
) -> Tuple[Match, ...]:
    """Matches sorted by instruction id.

    With `errors`, an instruction that cannot be run is added to it and the rest carry on.
    Without it, MatchError is raised.

    `also_changed` lists paths that changed but are not in `changes`, for `unless_changed`.
    After `time_limit` seconds, each instruction that still has to search cannot be run.
    """
    matches = []
    with _watchdog() as dog:
        dog.limit = time_limit
        dog.deadline = time.monotonic() + time_limit
        for instruction in sorted(instructions, key=lambda r: r.id):
            try:
                found = match_instruction(instruction, changes, gaps, also_changed, dog)
            except MatchError as error:
                if errors is None:
                    raise
                errors.append((instruction, str(error)))
                continue
            if found is not None:
                matches.append(found)
    return tuple(matches)


def example_change(example: Example) -> FileChange:
    """The one-file change an example stands for, so lint uses the same evaluator."""
    lines: Tuple[Line, ...] = ()
    if example.side is not None:
        rows = (example.text or "").split("\n")
        lines = tuple(Line(example.side, number, row) for number, row in enumerate(rows, 1))
    return FileChange(example.path, example.path, lines)
