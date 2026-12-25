"""Unified diff parsing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


class DiffError(ValueError):
    """The input is not a diff we can read."""


@dataclass(frozen=True)
class Line:
    side: str  # "added" or "removed"
    number: int  # new-file number for added, old-file number for removed
    text: str  # without the diff marker or line ending


@dataclass(frozen=True)
class FileChange:
    old_path: Optional[str]  # None for a new file
    new_path: Optional[str]  # None for a deleted file
    lines: Tuple[Line, ...] = ()
    binary: bool = False

    @property
    def paths(self) -> Tuple[str, ...]:
        """Distinct paths, new path first."""
        raise NotImplementedError


def decode_path(token: str) -> str:
    """Decode a path as Git writes it, including C-style quoting."""
    raise NotImplementedError


def parse_diff(text: str) -> Tuple[FileChange, ...]:
    """Parse a unified diff. Empty or blank input gives an empty tuple.

    Raises DiffError for malformed hunks, combined diffs or non-diff input.
    """
    raise NotImplementedError
