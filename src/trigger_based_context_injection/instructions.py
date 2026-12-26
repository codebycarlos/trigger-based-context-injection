"""Instruction files: frontmatter, imports of path-only formats, globs and examples."""

from __future__ import annotations

import json
import os
import re
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Pattern, Sequence, Tuple, Union

Value = Union[str, bool, List[str]]

FORMATS = ("native", "claude", "cursor", "copilot")

_PATTERN_KEYS = ("added", "removed", "added_text", "removed_text")
_TRIGGER_KEYS = (
    ("paths", "exclude", "any_change") + _PATTERN_KEYS + ("unless", "unless_changed", "flags")
)
_LIST_KEYS = _TRIGGER_KEYS + ("match", "skip", "allow")
_BOOL_KEYS = ("always", "empty_diff")
_KEYS = ("description",) + _BOOL_KEYS + _LIST_KEYS
_FLAGS = {"ascii": re.ASCII, "multiline": re.MULTILINE}
_ALLOWABLE = ("broad", "narrow", "untested")
_KEY_LINE = re.compile(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?\Z")
_ITEM_LINE = re.compile(r"([ \t]*)-(?:[ \t]+(.*))?\Z")
_QUOTED = re.compile(r"""'(?:[^']|'')*'|"(?:[^"\\]|\\.)*\"""")
_MAX_BRACE_ALTERNATIVES = 256
_MAX_BRACES = 32
_MAX_GLOB_LENGTH = 500
_PATH_KEYS = ("paths", "globs", "applyTo")
_NULLS = ("null", "Null", "NULL", "~")
_FOREIGN_KEY_LINE = re.compile(
    r"""(?:"([^"]+)"|'([^']+)'|([A-Za-z_][\w-]*))[ \t]*:(?:[ \t]+(.*))?\Z"""
)


class InstructionError(ValueError):
    """An instruction file, glob, regex or example is invalid."""


@dataclass(frozen=True)
class Example:
    raw: str
    path: str
    side: Optional[str]  # "added", "removed", or None for a bare path
    text: Optional[str]


def _match_segment(pattern: str, name: str) -> bool:
    """`*` and `?` within one segment, without exponential backtracking."""
    if "*" not in pattern and "?" not in pattern:
        return pattern == name
    p = n = 0
    star, mark = -1, 0
    while n < len(name):
        if p < len(pattern) and pattern[p] == "*":
            star, mark = p, n
            p += 1
        elif p < len(pattern) and pattern[p] in ("?", name[n]):
            p += 1
            n += 1
        elif star >= 0:
            mark += 1
            p, n = star + 1, mark
        else:
            return False
    return not pattern[p:].strip("*")


def _match_segments(pattern: Sequence[str], names: Sequence[str]) -> bool:
    """The same walk one level up, where `**` spans any number of segments."""
    # Most globs fail on the file name, so try that before walking the folders.
    if pattern[-1] != "**" and not _match_segment(pattern[-1], names[-1]):
        return False
    p = n = 0
    star, mark = -1, 0
    while n < len(names):
        if p < len(pattern) and pattern[p] == "**":
            star, mark = p, n
            p += 1
        elif p < len(pattern) and _match_segment(pattern[p], names[n]):
            p += 1
            n += 1
        elif star >= 0:
            mark += 1
            p, n = star + 1, mark
        else:
            return False
    return all(segment == "**" for segment in pattern[p:])


@dataclass(frozen=True)
class Glob:
    source: str  # as written in the instruction file
    alternatives: Tuple[Tuple[str, ...], ...]  # segments, braces expanded

    def matches(self, path: str) -> bool:
        names = path.split("/")
        return any(_match_segments(one, names) for one in self.alternatives)


@dataclass(frozen=True)
class Instruction:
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
    any_change: Tuple[Glob, ...] = ()  # an alternative to the patterns
    added_text: Tuple[Pattern[str], ...] = ()  # over all of a file's added lines
    removed_text: Tuple[Pattern[str], ...] = ()
    unless_changed: Tuple[Glob, ...] = ()  # tested against every file in the diff
    empty_diff: bool = False

    @property
    def has_patterns(self) -> bool:
        return bool(self.added or self.removed or self.added_text or self.removed_text)


@dataclass(frozen=True)
class BrokenInstruction:
    id: str
    file: str
    error: str


@dataclass(frozen=True)
class SkippedInstruction:
    id: str
    file: str
    reason: str


@dataclass(frozen=True)
class InstructionSet:
    instructions: Tuple[Instruction, ...]  # sorted by id
    broken: Tuple[BrokenInstruction, ...] = ()
    skipped: Tuple[SkippedInstruction, ...] = ()


def split_frontmatter(text: str) -> Tuple[str, str]:
    """Return (frontmatter, body). Frontmatter is "" when there is none."""
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")
    if lines[0].rstrip() != "---":
        return "", "\n".join(lines)
    for index in range(1, len(lines)):
        if lines[index].rstrip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1 :])
    raise InstructionError("frontmatter is not closed with ---")


def parse_frontmatter(source: str) -> Dict[str, Value]:
    """Parse the strict YAML subset. Raises InstructionError."""
    result: Dict[str, Value] = {}
    lines = source.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        index += 1
        if _is_blank(line):
            continue
        found = _KEY_LINE.match(line)
        if not found:
            raise InstructionError("cannot read frontmatter line: %r" % line)
        key, raw = found.group(1), (found.group(2) or "").strip()
        if key not in _KEYS:
            raise InstructionError("unknown key %r, %s" % (key, _key_hint(key)))
        if key in result:
            raise InstructionError("duplicate key %r" % key)
        if raw.startswith("["):
            result[key] = _inline_list(raw)
        elif raw:
            value = _scalar(raw)
            result[key] = value == "true" if raw in ("true", "false") else value
        else:
            items: List[str] = []
            indent = None
            while index < len(lines):
                following = lines[index].rstrip()
                if _is_blank(following):
                    index += 1
                    continue
                item = _ITEM_LINE.match(following)
                if not item:
                    break
                if indent is not None and item.group(1) != indent:
                    raise InstructionError("uneven list indentation under %r" % key)
                indent = item.group(1)
                items.append(_scalar((item.group(2) or "").strip()))
                index += 1
            if not items:
                raise InstructionError("key %r has no value" % key)
            result[key] = items
    return result


def _key_hint(key: str) -> str:
    import difflib  # only needed for a mistake, and slow to import

    if key in _PATH_KEYS:
        return "did you mean 'paths'?"
    close = difflib.get_close_matches(key, _KEYS, n=1)
    return "did you mean %r?" % close[0] if close else "use one of: " + ", ".join(_KEYS)


def _is_blank(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _scalar(raw: str) -> str:
    if not raw:
        raise InstructionError("empty value")
    if raw[0] in "'\"":
        if not _QUOTED.fullmatch(raw):
            raise InstructionError("badly quoted value: %s" % raw)
        if raw[0] == "'":
            return raw[1:-1].replace("''", "'")
        try:
            return str(json.loads(raw))
        except ValueError:
            raise InstructionError("bad escape in double-quoted value: %s" % raw) from None
    if raw[0] in "[]{}&*!|>%@`," or " #" in raw:
        raise InstructionError("quote this value: %s" % raw)
    return raw


def _inline_list(raw: str) -> List[str]:
    if not raw.endswith("]"):
        raise InstructionError("inline list is not closed: %s" % raw)
    inner = raw[1:-1].strip()
    items: List[str] = []
    position = 0
    while position < len(inner):
        quoted = _QUOTED.match(inner, position)
        if quoted:
            end = quoted.end()
        else:
            end = inner.find(",", position)
            end = len(inner) if end < 0 else end
        items.append(_scalar(inner[position:end].strip()))
        rest = inner[end:].lstrip()
        if not rest:
            break
        if not rest.startswith(","):
            raise InstructionError("expected a comma in list: %s" % raw)
        position = len(inner) - len(rest[1:].lstrip())
    return items


def parse_foreign_frontmatter(source: str) -> Dict[str, Value]:
    """Parse another tool's frontmatter leniently.

    A path value that cannot be read raises InstructionError: it must not look absent.
    """
    result: Dict[str, Value] = {}
    open_key = None
    rows = iter(source.split("\n"))
    for line in rows:
        line = line.rstrip()
        if _is_blank(line):
            continue
        item = _ITEM_LINE.match(line)
        if item and open_key:
            existing = result.get(open_key)
            items = existing if isinstance(existing, list) else []
            raw = (item.group(2) or "").strip()
            if open_key in _PATH_KEYS:
                items.extend(_path_list("" if _strip_comment(raw) in _NULLS else raw))
            else:
                items.append(_unquote(_strip_comment(raw)))
            result[open_key] = items
            continue
        found = _FOREIGN_KEY_LINE.match(line)
        if not found:
            open_key = None
            continue
        key = found.group(1) or found.group(2) or found.group(3)
        raw = _strip_comment((found.group(4) or "").strip())
        if key in _PATH_KEYS:
            if raw.startswith("["):
                while raw.count("[") > raw.count("]"):
                    following = next(rows, None)
                    if following is None:
                        raise InstructionError("the list for %r is not closed" % key)
                    raw += " " + _strip_comment(following.strip())
                raw = raw.rstrip()
            elif raw.startswith(("|", ">")):
                raise InstructionError("write %r on one line or as a list" % key)
            elif raw in _NULLS:
                raw = ""
        open_key = None if raw else key
        if not raw:
            result[key] = ""
        elif key in _PATH_KEYS:
            listed = raw.startswith("[") and raw.endswith("]")
            if listed:
                result[key] = _path_list(raw[1:-1])
            elif len(_split_commas(raw)) > 1 and ("'" in raw or '"' in raw):
                result[key] = _path_list(raw)
            else:
                result[key] = _unquote(raw)
        elif raw.startswith("[") and raw.endswith("]"):
            result[key] = [_unquote(part) for part in _split_commas(raw[1:-1])]
        elif raw.lower() in ("true", "false"):
            result[key] = raw.lower() == "true"
        else:
            result[key] = _unquote(raw)
    return result


def _unquote(raw: str) -> str:
    if len(raw) > 1 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return raw


def _strip_comment(raw: str) -> str:
    """Drop a ` # ...` comment that is outside quotes."""
    quote = ""
    for index, char in enumerate(raw):
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"" and (index == 0 or raw[index - 1] in " ,["):
            quote = char
        elif char == "#" and (index == 0 or raw[index - 1] in " \t"):
            return raw[:index].rstrip()
    return raw


def _path_list(raw: str) -> List[str]:
    """Globs from a value such as `a, b`, `"a", "b"` or `"a,b"`."""
    return [
        glob
        for part in _split_commas(_strip_comment(raw))
        for glob in _split_commas(_unquote(part))
    ]


def _split_commas(text: str) -> List[str]:
    """Split on commas that are not inside braces or quotes."""
    parts = [""]
    depth = 0
    quote = ""
    for char in text:
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"" and not parts[-1].strip():
            quote = char
        elif char == "," and depth == 0:
            parts.append("")
            continue
        depth += {"{": 1, "}": -1}.get(char, 0)
        parts[-1] += char
    return [part.strip() for part in parts if part.strip()]


def compile_glob(source: str) -> Glob:
    """Compile a root-anchored glob. Raises InstructionError."""
    if len(source) > _MAX_GLOB_LENGTH:
        raise InstructionError("glob is longer than %d characters" % _MAX_GLOB_LENGTH)
    if source.count("{") > _MAX_BRACES:
        raise InstructionError("more than %d braces in glob %r" % (_MAX_BRACES, source))
    alternatives = [_anchored(one, source) for one in _expand_braces(source, source)]
    return Glob(source, tuple(_segments(one) for one in alternatives))


def _anchored(pattern: str, source: str) -> str:
    """One brace alternative without its leading "/" or "./"."""
    while pattern.startswith(("/", "./")):
        pattern = pattern[pattern.index("/") + 1 :]
    if not pattern or any(part in ("", ".", "..") for part in pattern.split("/")):
        raise InstructionError("glob %r matches no file" % source)
    return pattern


def _segments(pattern: str) -> Tuple[str, ...]:
    segments = pattern.split("/")
    # A trailing `**` needs at least one more segment.
    if segments[-1] == "**" and len(segments) > 1:
        segments.append("*")
    return tuple(segments)


def _expand_braces(pattern: str, source: str) -> List[str]:
    opening = pattern.find("{")
    if opening < 0:
        if "}" in pattern:
            raise InstructionError("unbalanced brace in glob %r" % source)
        return [pattern]
    depth = 0
    commas = [opening]
    for index in range(opening, len(pattern)):
        char = pattern[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                break
        elif char == "," and depth == 1:
            commas.append(index)
    if depth or "}" in pattern[:opening]:
        raise InstructionError("unbalanced brace in glob %r" % source)
    head, tail = pattern[:opening], pattern[index + 1 :]
    bounds = commas + [index]
    expanded: List[str] = []
    for start, end in zip(bounds, bounds[1:]):
        expanded += _expand_braces(head + pattern[start + 1 : end] + tail, source)
        if len(expanded) > _MAX_BRACE_ALTERNATIVES:
            raise InstructionError("too many brace alternatives in glob %r" % source)
    return expanded


def parse_example(raw: str) -> Example:
    """Parse "path", "path: line" or "path: -line". Raises InstructionError."""
    path, colon, rest = raw.partition(":")
    path = path.strip()
    if not path:
        raise InstructionError("example has no path: %r" % raw)
    if not colon:
        return Example(raw, path, None, None)
    if rest.startswith(" "):
        rest = rest[1:]
    side = "removed" if rest.startswith("-") else "added"
    if rest.startswith(("-", "+")):
        rest = rest[1:]
    return Example(raw, path, side, rest)


def detect_format(path: Path) -> str:
    """Return one of FORMATS from the file's name and location."""
    if path.name.endswith(".mdc"):
        return "cursor"
    if path.name.endswith(".instructions.md"):
        return "copilot"
    parents = path.absolute().parts[:-1]
    if path.suffix == ".md" and (".claude", "rules") in zip(parents, parents[1:]):
        return "claude"
    return "native"


def parse_instruction(
    text: str, instruction_id: str, file: str, format: str = "native"
) -> Union[Instruction, SkippedInstruction]:
    """Build one instruction from file contents. Raises InstructionError."""
    if format not in FORMATS:
        raise InstructionError("unknown instruction format %r" % format)
    front, instruction_body = split_frontmatter(text)
    instruction_body = instruction_body.lstrip("\n")
    if format != "native":
        return _foreign_instruction(
            parse_foreign_frontmatter(front), instruction_body, instruction_id, file, format
        )

    data = parse_frontmatter(front)
    lists: Dict[str, List[str]] = {}
    for key in _LIST_KEYS:
        value = data.get(key, [])
        if not isinstance(value, list):
            raise InstructionError("%r must be a list" % key)
        lists[key] = value
    description = data.get("description", "")
    if not isinstance(description, str):
        raise InstructionError("'description' must be a string")
    switches = {key: data.get(key, False) for key in _BOOL_KEYS}
    for key, value in switches.items():
        if not isinstance(value, bool):
            raise InstructionError("%r must be true or false" % key)
    always = bool(switches["always"])
    if switches["empty_diff"] and not always:
        raise InstructionError("'empty_diff' needs 'always: true'")

    for key in _TRIGGER_KEYS:
        if key in data and not lists[key]:
            raise InstructionError("%r is empty; remove it or give it a value" % key)

    patterned = any(lists[key] for key in _PATTERN_KEYS)
    if always:
        clashes = [key for key in _TRIGGER_KEYS if key in data]
        if clashes:
            raise InstructionError("'always' cannot be combined with %s" % ", ".join(clashes))
    elif not (lists["paths"] or patterned):
        raise InstructionError("no trigger: add paths, added or removed, or set always: true")
    for key in ("unless", "any_change", "flags"):
        if lists[key] and not patterned:
            raise InstructionError("%r needs a pattern such as 'added' or 'removed'" % key)
    flags = 0
    for name in lists["flags"]:
        if name not in _FLAGS:
            raise InstructionError("unknown flag %r, use %s" % (name, " or ".join(sorted(_FLAGS))))
        flags |= _FLAGS[name]
    globs = {
        key: tuple(compile_glob(one) for one in lists[key])
        for key in ("paths", "exclude", "any_change", "unless_changed")
    }
    patterns = {
        key: _compile_patterns(lists[key], flags) for key in _PATTERN_KEYS + ("unless",)
    }

    allow = []
    for entry in lists["allow"]:
        code, _, reason = (part.strip() for part in entry.partition(":"))
        if code not in _ALLOWABLE or not reason:
            raise InstructionError(
                "allow entries are 'code: reason' with code %s: %r" % (", ".join(_ALLOWABLE), entry)
            )
        allow.append((code, reason))

    return Instruction(
        id=instruction_id,
        file=file,
        format=format,
        description=description,
        body=instruction_body,
        always=always,
        empty_diff=bool(switches["empty_diff"]),
        **globs,
        **patterns,
        match=tuple(parse_example(one) for one in lists["match"]),
        skip=tuple(parse_example(one) for one in lists["skip"]),
        allow=tuple(allow),
    )


# Removed before looking for syntax that Python 3.9 rejects and later versions accept.
_CLASS_OR_ESCAPE = re.compile(r"\\.|\[\^?\]?(?:\\.|[^\]\\])*\]", re.DOTALL)
_NEW_SYNTAX = re.compile(r"(?:[*+?]|\{\d*,?\d*\})\+|\(\?>")


def _compile_patterns(sources: Sequence[str], flags: int) -> Tuple[Pattern[str], ...]:
    compiled = []
    for source in sources:
        try:
            with warnings.catch_warnings():
                # Python 3.9 and 3.10 only warn about a flag such as `(?i)` mid-pattern.
                warnings.simplefilter("error", DeprecationWarning)
                compiled.append(re.compile(source, flags))
            if _NEW_SYNTAX.search(_CLASS_OR_ESCAPE.sub("_", source)):
                raise ValueError("possessive repeats and atomic groups need Python 3.11")
        except (
            re.error, ValueError, OverflowError, RecursionError, DeprecationWarning
        ) as error:
            raise InstructionError("bad regex %r: %s" % (source, error)) from None
    return tuple(compiled)


def _foreign_instruction(
    data: Dict[str, Value], body: str, instruction_id: str, file: str, format: str
) -> Union[Instruction, SkippedInstruction]:
    key = {"claude": "paths", "cursor": "globs", "copilot": "applyTo"}[format]
    value = data.get(key, "")
    if isinstance(value, list):
        sources = [one for one in value if one]
    else:
        sources = _split_commas(value) if isinstance(value, str) else []

    everything = len(sources) == 1 and sources[0] in ("**", "**/*")
    if format == "claude":
        always = key not in data
    elif format == "cursor":
        always = str(data.get("alwaysApply", "")).lower() == "true" or everything
    else:
        always = everything
    if not always and not sources:
        return SkippedInstruction(instruction_id, file, "no %s, so there is no path to match" % key)

    globs = []
    for source in [] if always else sources:
        glob = compile_glob(source)
        # Copilot reads `*.py` as the current folder only. Elsewhere a name with no "/" is
        # found at any depth. A leading "/" has a "/", so `/*.md` stays in the root.
        if format != "copilot":
            anywhere: List[Tuple[str, ...]] = []
            for one in _expand_braces(source, source):
                anywhere += compile_glob(one if "/" in one else "**/" + one).alternatives
            glob = Glob(source, tuple(anywhere))
        globs.append(glob)
    description = data.get("description", "")
    return Instruction(
        id=instruction_id,
        file=file,
        format=format,
        description=description if isinstance(description, str) else "",
        body=body,
        paths=tuple(globs),
        always=always,
    )


_OUTSIDE = "link points outside the instructions directory; pass its target with --instructions"


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
    except (ValueError, OSError, RuntimeError):  # RuntimeError: a link loop
        return False
    return True


def _linked_part(directory: Path) -> Optional[Path]:
    """The first symlink in an instructions directory as named, if any.

    Every part of a path below the working directory is checked, so that a link
    committed to a repository is not followed. Above it only the last part is,
    because system folders are often links.
    """
    path = Path(os.path.abspath(directory)) if directory.is_absolute() else directory
    if path.is_absolute():
        try:
            path = path.relative_to(os.getcwd())
        except ValueError:
            return path if path.is_symlink() else None
    for length in range(1, len(path.parts) + 1):
        part = Path(*path.parts[:length])
        if part.name != ".." and part.is_symlink():
            return part
    return None


def _cannot_list(error: OSError) -> None:
    # os.walk skips unreadable folders by default, which would drop their instructions.
    raise InstructionError("cannot read %s: %s" % (error.filename, error.strerror))


def load_instructions(directories: Sequence[Path]) -> InstructionSet:
    """Load every instruction under the directories.

    Raises InstructionError for a missing, linked or unreadable directory, no instruction files
    or a duplicate id.
    """
    instructions: List[Instruction] = []
    broken: List[BrokenInstruction] = []
    skipped: List[SkippedInstruction] = []
    seen: Dict[str, str] = {}
    for directory in map(Path, directories):
        link = _linked_part(directory)
        if link is not None:
            raise InstructionError(
                "instructions directory %s goes through a symlink (%s); "
                "pass the real folder with --instructions"
                % (directory, link)
            )
        if not directory.is_dir():
            raise InstructionError("instructions directory not found: %s" % directory)
        root = directory.resolve()
        found = []
        refused: List[BrokenInstruction] = []
        for folder, subfolders, names in os.walk(directory, onerror=_cannot_list):
            # Links are not walked: an inside target is already loaded by its own
            # path, and an outside one could expose any readable file.
            for name in subfolders:
                link = Path(folder) / name
                if link.is_symlink() and not _inside(link, root):
                    instruction_id = link.relative_to(directory).as_posix() + "/"
                    refused.append(BrokenInstruction(instruction_id, link.as_posix(), _OUTSIDE))
            found += [Path(folder) / name for name in names if name.endswith((".md", ".mdc"))]
        found.sort()
        if not found and not refused:
            raise InstructionError("no instruction files in %s" % directory)
        broken += sorted(refused, key=lambda instruction: instruction.id)
        for path in found:
            instruction_id = path.relative_to(directory).with_suffix("").as_posix()
            file = path.as_posix()
            if instruction_id in seen:
                raise InstructionError(
                    "duplicate instruction id %r: %s and %s"
                    % (instruction_id, seen[instruction_id], file)
                )
            seen[instruction_id] = file
            if not _inside(path, root):
                broken.append(BrokenInstruction(instruction_id, file, _OUTSIDE))
                continue
            # A FIFO or device would block or never end.
            if not path.is_file():
                broken.append(BrokenInstruction(instruction_id, file, "not a regular file"))
                continue
            try:
                text = path.read_text(encoding="utf-8")
                parsed = parse_instruction(text, instruction_id, file, detect_format(path))
            except OSError as error:
                raise InstructionError("cannot read %s: %s" % (file, error)) from None
            except UnicodeDecodeError:
                broken.append(BrokenInstruction(instruction_id, file, "not valid UTF-8"))
            except InstructionError as error:
                broken.append(BrokenInstruction(instruction_id, file, str(error)))
            else:
                if isinstance(parsed, SkippedInstruction):
                    skipped.append(parsed)
                else:
                    instructions.append(parsed)
    return InstructionSet(
        tuple(sorted(instructions, key=lambda instruction: instruction.id)),
        tuple(sorted(broken, key=lambda instruction: instruction.id)),
        tuple(sorted(skipped, key=lambda instruction: instruction.id)),
    )
