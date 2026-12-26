"""Unified diff parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property
from typing import List, Optional, Tuple

# Ten digits at most: a longer number is not a diff, and `int` refuses very long ones.
_HUNK = re.compile(r"@@ -([0-9]{1,10})(?:,([0-9]{1,10}))? \+([0-9]{1,10})(?:,([0-9]{1,10}))? @@")
# How `--submodule=log` and `=diff` announce a submodule, with no `diff --git` line.
_SUBMODULE = re.compile(r"Submodule (.+?) [0-9a-f]+\.{2,3}[0-9a-f]+(?: \([^)]*\))?:?$")
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
_ESCAPE = re.compile(rb"\\([0-3][0-7]{2}|.)", re.DOTALL)
_ESCAPES = {
    b"a": b"\a", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
    b"t": b"\t", b"v": b"\v", b"\\": b"\\", b'"': b'"',
}
# Old and new prefixes Git writes by default, with mnemonicPrefix, and with -R.
_PREFIXES = {("a/", "b/")}
for _old, _new in (("a", "b"), ("i", "w"), ("c", "w"), ("c", "i"), ("o", "w"), ("1", "2")):
    _PREFIXES |= {(_old + "/", _new + "/"), (_new + "/", _old + "/")}
_DEV_NULL = "/dev/null"
_MAIL = re.compile(r"From [0-9a-f]{40,64} ")  # starts a `git format-patch` message
# What Git can write on the line after `diff --git`.
_GIT_HEADERS = (
    "index ", "new file mode ", "deleted file mode ", "old mode ", "similarity index ",
    "dissimilarity index ", "rename from ", "copy from ", "--- ",
)
_STAT_TOTAL = re.compile(r" [0-9]+ files? changed")
_STAT_SUMMARY = re.compile(r" (?:create mode|delete mode|mode change|rename|copy|rewrite) ")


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
    lines_unknown: bool = False  # from a list of paths, so no pattern can be tested

    @property
    def paths(self) -> Tuple[str, ...]:
        """Distinct paths, new path first."""
        found = (self.new_path, self.old_path)
        return tuple(dict.fromkeys(p for p in found if p is not None))

    @cached_property
    def longest_line(self) -> int:
        return max((len(line.text) for line in self.lines), default=0)


def decode_path(token: str) -> str:
    """Decode a path as Git writes it, including C-style quoting."""
    if not token.startswith('"'):
        return token
    if not _QUOTED.fullmatch(token):
        raise DiffError(f"badly quoted path: {token}")

    def unescape(found: "re.Match[bytes]") -> bytes:
        code = found.group(1)
        if len(code) == 3:
            return bytes([int(code, 8)])
        if code not in _ESCAPES:
            raise DiffError(f"unknown escape in path: {token}")
        return _ESCAPES[code]

    raw = token[1:-1].encode("utf-8", "surrogateescape")
    # Octal escapes are bytes, so decode only after all of them are replaced.
    return _ESCAPE.sub(unescape, raw).decode("utf-8", "replace")


def _header_path(value: str) -> str:
    """The path on a `---` or `+++` line, without any tab-separated timestamp."""
    quoted = _QUOTED.match(value)
    return decode_path(quoted.group() if quoted else value.split("\t", 1)[0])


def _strip_prefixes(old: str, new: str) -> Tuple[Optional[str], Optional[str]]:
    """Remove the a/ and b/ style prefixes; /dev/null becomes None."""
    for old_prefix, new_prefix in _PREFIXES:
        if (old == _DEV_NULL or old.startswith(old_prefix)) and (
            new == _DEV_NULL or new.startswith(new_prefix)
        ):
            return (
                None if old == _DEV_NULL else old[len(old_prefix):],
                None if new == _DEV_NULL else new[len(new_prefix):],
            )
    return (None if old == _DEV_NULL else old, None if new == _DEV_NULL else new)


def _is_noprefix(rest: str) -> bool:
    """Prefixed names always differ, so identical halves mean there are no prefixes."""
    middle = len(rest) // 2
    return len(rest) % 2 == 1 and rest[middle] == " " and rest[:middle] == rest[middle + 1 :]


def _git_line_paths(rest: str) -> Tuple[Optional[str], Optional[str]]:
    """Paths from a `diff --git` line, or (None, None) if they are ambiguous."""
    quoted = _QUOTED.match(rest)
    if quoted:
        old, new = quoted.group(), rest[quoted.end() + 1:]
    elif rest.endswith('"') and ' "' in rest:
        old, _, tail = rest.partition(' "')
        new = '"' + tail
    else:
        # Unquoted paths may hold spaces. An unrenamed file repeats its name,
        # so the separating space is exactly in the middle.
        middle = len(rest) // 2
        if _is_noprefix(rest):
            return rest[:middle], rest[middle + 1:]
        if len(rest) % 2 and rest[middle] == " ":
            old, new = rest[:middle], rest[middle + 1:]
            stripped = _strip_prefixes(old, new)
            if stripped[0] == stripped[1]:
                return stripped
        if rest.count(" ") == 1:
            old, new = rest.split(" ")
        elif rest.startswith("a/") and rest.count(" b/") == 1:
            old, _, tail = rest.partition(" b/")
            new = "b/" + tail
        else:
            return (None, None)
    old, new = decode_path(old), decode_path(new)
    return (old, new) if old == new else _strip_prefixes(old, new)


class _File:
    """One file section while it is being read."""

    def __init__(self, git: bool, old: Optional[str] = None, new: Optional[str] = None):
        self.git = git
        self.old = old
        self.new = new
        self.lines: List[Line] = []
        self.binary = False
        self.added_file = False
        self.deleted_file = False
        self.described = False  # saw anything beyond the `diff --git` line
        self.named = False  # saw `---` and `+++`
        self.hunks = 0
        self.renamed = False  # names came from `rename` or `copy` lines
        self.noprefix = False  # the `diff --git` line shows diff.noprefix
        self.unknown_prefix = False  # two names that differ by something unrecognised

    def finish(self) -> FileChange:
        old = None if self.added_file else self.old
        new = None if self.deleted_file else self.new
        if old is None and new is None:
            raise DiffError("cannot tell which file a section changes")
        if self.git and not self.described:
            raise DiffError(f"nothing follows the header for {new or old}")
        if self.named and not self.hunks:
            raise DiffError(f"no hunks for {new or old}")
        if self.git and self.unknown_prefix and not self.renamed:
            raise DiffError(
                f"cannot tell the path prefixes of {new or old}; "
                "run Git with --src-prefix=a/ --dst-prefix=b/"
            )
        # NUL means binary or UTF-16 content shown as text, which patterns cannot read.
        binary = self.binary or any("\x00" in line.text for line in self.lines)
        return FileChange(old, new, tuple(self.lines), binary)


def _without_bom(text: str, number: int) -> str:
    """A byte order mark on a file's first line would defeat `^` patterns."""
    return text[1:] if number == 1 and text.startswith("\ufeff") else text


def _read_hunk(rows: List[str], index: int, current: _File) -> int:
    """Read the hunk whose header is rows[index]; return the next unread index."""
    header = _HUNK.match(rows[index])
    if not header:
        raise DiffError(f"bad hunk header on line {index + 1}")
    old_number, new_number = int(header.group(1)), int(header.group(3))
    old_left = 1 if header.group(2) is None else int(header.group(2))
    new_left = 1 if header.group(4) is None else int(header.group(4))
    index += 1
    # Counting lines means content such as "++x" or "-- x" is never a header.
    while old_left or new_left:
        if index == len(rows):
            raise DiffError("the diff ends in the middle of a hunk")
        row = rows[index]
        marker = row[:1] or " "  # some tools strip the space from blank context
        content = row[1:]
        if marker == "+" and new_left:
            current.lines.append(Line("added", new_number, _without_bom(content, new_number)))
            new_number += 1
            new_left -= 1
        elif marker == "-" and old_left:
            current.lines.append(Line("removed", old_number, _without_bom(content, old_number)))
            old_number += 1
            old_left -= 1
        elif marker == " " and old_left and new_left:
            old_number += 1
            new_number += 1
            old_left -= 1
            new_left -= 1
        elif marker != "\\":
            raise DiffError(f"unexpected hunk line {index + 1}")
        index += 1
    while index < len(rows) and rows[index].startswith("\\"):
        index += 1
    current.hunks += 1
    return index


def _follows_diffstat(rows: List[str], index: int) -> bool:
    index -= 1
    while index >= 0 and (not rows[index] or _STAT_SUMMARY.match(rows[index])):
        index -= 1
    return index >= 0 and _STAT_TOTAL.match(rows[index]) is not None


def _patch_start(rows: List[str], index: int) -> int:
    """Where the diff begins in the mail message starting at rows[index].

    The commit message may quote `diff --git` lines, or whole diffs. The real one
    has a Git header after it and, unless `--no-stat` was used, a diffstat before
    it. Returns the next message, or the end, if there is no diff.
    """
    first = None
    index += 1
    while index < len(rows) and not _MAIL.match(rows[index]):
        following = rows[index + 1] if index + 1 < len(rows) else ""
        if rows[index].startswith("diff --git ") and following.startswith(_GIT_HEADERS):
            if _follows_diffstat(rows, index):
                return index
            if first is None:
                first = index
        index += 1
    return index if first is None else first


def parse_diff(text: str) -> Tuple[FileChange, ...]:
    """Parse a unified diff. Empty or blank input gives an empty tuple.

    Raises DiffError for malformed hunks, combined diffs or non-diff input.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.strip():
        return ()
    # Not splitlines(): form feeds and U+2028 are ordinary content.
    rows = [row[:-1] if row.endswith("\r") else row for row in text.split("\n")]
    if rows[-1] == "":
        rows.pop()

    changes: List[FileChange] = []
    current: Optional[_File] = None

    def close() -> None:
        nonlocal current
        if current is not None:
            changes.append(current.finish())
            current = None

    index = 0
    while index < len(rows):
        row = rows[index]
        following = rows[index + 1] if index + 1 < len(rows) else ""
        if _MAIL.match(row):
            close()
            index = _patch_start(rows, index)
            continue
        if row.startswith(("diff --cc ", "diff --combined ", "@@@ ")):
            raise DiffError("combined (merge) diffs are not supported")
        if row.startswith("diff --git "):
            close()
            rest = row[len("diff --git "):]
            current = _File(True, *_git_line_paths(rest))
            current.noprefix = _is_noprefix(rest)
            # Quoted names are left to the `---` lines; the pair above handles them.
            names = [] if '"' in rest else rest.split(" ")
            current.unknown_prefix = (
                len(names) == 2
                and names[0] != names[1]
                and _strip_prefixes(*names) == (names[0], names[1])
            )
        elif row.startswith("--- ") and following.startswith("+++ "):
            third = rows[index + 2] if index + 2 < len(rows) else ""
            opens_git = current is not None and current.git and not current.named
            if opens_git or third.startswith("@@"):
                if not opens_git:
                    close()
                    current = _File(False)
                old, new = _header_path(row[4:]), _header_path(following[4:])
                if current.renamed:
                    pass  # `rename from` and `rename to` never carry prefixes
                elif current.noprefix:
                    current.old = None if old == _DEV_NULL else old
                    current.new = None if new == _DEV_NULL else new
                else:
                    current.old, current.new = _strip_prefixes(old, new)
                    if old != new and (current.old, current.new) == (old, new) and _DEV_NULL not in (old, new):
                        current.unknown_prefix = True
                current.named = current.described = True
                index += 2
                continue
        elif row.startswith("@@"):
            if current is None or not current.named:
                raise DiffError(f"hunk without file headers on line {index + 1}")
            index = _read_hunk(rows, index, current)
            continue
        elif _SUBMODULE.match(row):
            close()
            name = _SUBMODULE.match(row).group(1)  # type: ignore[union-attr]
            changes.append(FileChange(name, name))
        elif row.startswith("Binary files ") and row.endswith(" differ"):
            if current is None or not current.git:
                close()
                names = row[len("Binary files "):-len(" differ")]
                old, _, new = names.partition(" and ")
                current = _File(False, *_strip_prefixes(decode_path(old), decode_path(new)))
            current.binary = current.described = True
        elif current is None:
            pass  # commit messages, diffstats and the like
        elif current.hunks:
            if row.startswith(("+", "-", " ")) and row not in ("-- ", "--"):
                raise DiffError(f"more lines than the hunk header counts, line {index + 1}")
            close()
        elif row == "GIT binary patch":
            current.binary = current.described = True
            # Base85 data can start with any marker; skip to the next file.
            while index + 1 < len(rows) and not (
                rows[index + 1].startswith("diff --") or _MAIL.match(rows[index + 1])
            ):
                index += 1
            close()
        elif row.startswith(("rename from ", "copy from ")):
            current.old = decode_path(row.split(" from ", 1)[1])
            current.renamed = True
            current.described = True
        elif row.startswith(("rename to ", "copy to ")):
            current.new = decode_path(row.split(" to ", 1)[1])
            current.described = True
        elif row.startswith("new file mode "):
            current.added_file = current.described = True
        elif row.startswith("deleted file mode "):
            current.deleted_file = current.described = True
        elif row.startswith(
            ("index ", "old mode ", "new mode ", "similarity index ", "dissimilarity index ")
        ):
            current.described = True
        else:
            close()
        index += 1
    close()
    if not changes:
        raise DiffError("no file changes found; is this a unified diff?")
    return tuple(changes)


def parse_path_list(text: str) -> Tuple[FileChange, ...]:
    """One changed path per line, as `git diff --name-only` writes them.

    Raises DiffError when the input is a diff.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    paths = []
    for row in text.split("\n"):
        row = row[:-1] if row.endswith("\r") else row
        if row.startswith(("diff --git ", "@@ ")):
            raise DiffError("this is a diff, not a list of paths; pass it with --diff")
        if not row.strip():
            continue
        path = decode_path(row)
        while path.startswith("./"):
            path = path[2:]
        paths.append(path)
    return tuple(FileChange(p, p, lines_unknown=True) for p in dict.fromkeys(paths))
