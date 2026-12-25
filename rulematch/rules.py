"""Rule files: frontmatter, imports of path-only formats, globs and examples."""

from __future__ import annotations

import difflib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Pattern, Sequence, Tuple, Union

Value = Union[str, bool, List[str]]

FORMATS = ("native", "claude", "cursor", "copilot")

_LIST_KEYS = ("paths", "exclude", "added", "removed", "unless", "match", "skip", "allow")
_KEYS = ("description", "always") + _LIST_KEYS
_TRIGGER_KEYS = ("paths", "exclude", "added", "removed", "unless")
_ALLOWABLE = ("broad", "narrow", "untested")
_KEY_LINE = re.compile(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?\Z")
_ITEM_LINE = re.compile(r"([ \t]*)-(?:[ \t]+(.*))?\Z")
_QUOTED = re.compile(r"""'(?:[^']|'')*'|"(?:[^"\\]|\\.)*\"""")
_MAX_BRACE_ALTERNATIVES = 256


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
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")
    if lines[0].rstrip() != "---":
        return "", "\n".join(lines)
    for index in range(1, len(lines)):
        if lines[index].rstrip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1 :])
    raise RuleError("frontmatter is not closed with ---")


def parse_frontmatter(source: str) -> Dict[str, Value]:
    """Parse the strict YAML subset. Raises RuleError."""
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
            raise RuleError("cannot read frontmatter line: %r" % line)
        key, raw = found.group(1), (found.group(2) or "").strip()
        if key not in _KEYS:
            closest = difflib.get_close_matches(key, _KEYS, n=1, cutoff=0.0)[0]
            raise RuleError("unknown key %r, did you mean %r?" % (key, closest))
        if key in result:
            raise RuleError("duplicate key %r" % key)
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
                    raise RuleError("uneven list indentation under %r" % key)
                indent = item.group(1)
                items.append(_scalar((item.group(2) or "").strip()))
                index += 1
            if not items:
                raise RuleError("key %r has no value" % key)
            result[key] = items
    return result


def _is_blank(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _scalar(raw: str) -> str:
    if not raw:
        raise RuleError("empty value")
    if raw[0] in "'\"":
        if not _QUOTED.fullmatch(raw):
            raise RuleError("badly quoted value: %s" % raw)
        if raw[0] == "'":
            return raw[1:-1].replace("''", "'")
        try:
            return str(json.loads(raw))
        except ValueError:
            raise RuleError("bad escape in double-quoted value: %s" % raw) from None
    if raw[0] in "[]{}&*!|>%@`," or " #" in raw:
        raise RuleError("quote this value: %s" % raw)
    return raw


def _inline_list(raw: str) -> List[str]:
    if not raw.endswith("]"):
        raise RuleError("inline list is not closed: %s" % raw)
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
            raise RuleError("expected a comma in list: %s" % raw)
        position = len(inner) - len(rest[1:].lstrip())
    return items


def parse_foreign_frontmatter(source: str) -> Dict[str, Value]:
    """Parse another tool's frontmatter leniently."""
    result: Dict[str, Value] = {}
    open_key = None
    for line in source.split("\n"):
        line = line.rstrip()
        if _is_blank(line):
            continue
        item = _ITEM_LINE.match(line)
        if item and open_key:
            existing = result.get(open_key)
            items = existing if isinstance(existing, list) else []
            items.append(_unquote((item.group(2) or "").strip()))
            result[open_key] = items
            continue
        found = _KEY_LINE.match(line)
        if not found:
            open_key = None
            continue
        key, raw = found.group(1), (found.group(2) or "").strip()
        open_key = None if raw else key
        if not raw:
            result[key] = ""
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


def _split_commas(text: str) -> List[str]:
    """Split on commas that are not inside braces."""
    parts = [""]
    depth = 0
    for char in text:
        if char == "," and depth == 0:
            parts.append("")
            continue
        depth += {"{": 1, "}": -1}.get(char, 0)
        parts[-1] += char
    return [part.strip() for part in parts if part.strip()]


def compile_glob(source: str) -> Glob:
    """Compile a root-anchored glob. Raises RuleError."""
    pattern = source.lstrip("/")
    if not pattern or pattern.endswith("/"):
        raise RuleError("glob %r matches no file" % source)
    alternatives = [_translate_glob(one) for one in _expand_braces(pattern, source)]
    return Glob(source, re.compile(r"\A(?:%s)\Z" % "|".join(alternatives), re.DOTALL))


def _expand_braces(pattern: str, source: str) -> List[str]:
    opening = pattern.find("{")
    if opening < 0:
        if "}" in pattern:
            raise RuleError("unbalanced brace in glob %r" % source)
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
        raise RuleError("unbalanced brace in glob %r" % source)
    head, tail = pattern[:opening], pattern[index + 1 :]
    bounds = commas + [index]
    expanded: List[str] = []
    for start, end in zip(bounds, bounds[1:]):
        expanded += _expand_braces(head + pattern[start + 1 : end] + tail, source)
        if len(expanded) > _MAX_BRACE_ALTERNATIVES:
            raise RuleError("too many brace alternatives in glob %r" % source)
    return expanded


def _translate_glob(pattern: str) -> str:
    segments = pattern.split("/")
    out = ""
    for position, segment in enumerate(segments):
        last = position == len(segments) - 1
        if segment == "**":
            if not last:
                out += "(?:[^/]*/)*"
            else:
                out += ".+" if position else ".*"
            continue
        for char in re.sub(r"\*+", "*", segment):
            out += {"*": "[^/]*", "?": "[^/]"}.get(char, re.escape(char))
        if not last:
            out += "/"
    return out


def parse_example(raw: str) -> Example:
    """Parse "path", "path: line" or "path: -line". Raises RuleError."""
    path, colon, rest = raw.partition(":")
    path = path.strip()
    if not path:
        raise RuleError("example has no path: %r" % raw)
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


def parse_rule(text: str, rule_id: str, file: str, format: str = "native") -> Union[Rule, SkippedRule]:
    """Build one rule from file contents. Raises RuleError."""
    if format not in FORMATS:
        raise RuleError("unknown rule format %r" % format)
    front, rule_body = split_frontmatter(text)
    rule_body = rule_body.lstrip("\n")
    if format != "native":
        return _foreign_rule(parse_foreign_frontmatter(front), rule_body, rule_id, file, format)

    data = parse_frontmatter(front)
    lists: Dict[str, List[str]] = {}
    for key in _LIST_KEYS:
        value = data.get(key, [])
        if not isinstance(value, list):
            raise RuleError("%r must be a list" % key)
        lists[key] = value
    description = data.get("description", "")
    if not isinstance(description, str):
        raise RuleError("'description' must be a string")
    always = data.get("always", False)
    if not isinstance(always, bool):
        raise RuleError("'always' must be true or false")

    if always:
        clashes = [key for key in _TRIGGER_KEYS if key in data]
        if clashes:
            raise RuleError("'always' cannot be combined with %s" % ", ".join(clashes))
    elif not (lists["paths"] or lists["added"] or lists["removed"]):
        raise RuleError("no trigger: add paths, added or removed, or set always: true")
    if lists["unless"] and not (lists["added"] or lists["removed"]):
        raise RuleError("'unless' needs 'added' or 'removed'")

    allow = []
    for entry in lists["allow"]:
        code, _, reason = (part.strip() for part in entry.partition(":"))
        if code not in _ALLOWABLE or not reason:
            raise RuleError(
                "allow entries are 'code: reason' with code %s: %r" % (", ".join(_ALLOWABLE), entry)
            )
        allow.append((code, reason))

    return Rule(
        id=rule_id,
        file=file,
        format=format,
        description=description,
        body=rule_body,
        paths=tuple(compile_glob(one) for one in lists["paths"]),
        exclude=tuple(compile_glob(one) for one in lists["exclude"]),
        added=_compile_patterns(lists["added"]),
        removed=_compile_patterns(lists["removed"]),
        unless=_compile_patterns(lists["unless"]),
        always=always,
        match=tuple(parse_example(one) for one in lists["match"]),
        skip=tuple(parse_example(one) for one in lists["skip"]),
        allow=tuple(allow),
    )


def _compile_patterns(sources: Sequence[str]) -> Tuple[Pattern[str], ...]:
    compiled = []
    for source in sources:
        try:
            compiled.append(re.compile(source))
        except (re.error, OverflowError, RecursionError) as error:
            raise RuleError("bad regex %r: %s" % (source, error)) from None
    return tuple(compiled)


def _foreign_rule(
    data: Dict[str, Value], body: str, rule_id: str, file: str, format: str
) -> Union[Rule, SkippedRule]:
    key = {"claude": "paths", "cursor": "globs", "copilot": "applyTo"}[format]
    value = data.get(key, "")
    if isinstance(value, list):
        sources = [one for one in value if one]
    else:
        sources = _split_commas(value) if isinstance(value, str) else []

    if format == "claude":
        always = key not in data
    elif format == "cursor":
        always = str(data.get("alwaysApply", "")).lower() == "true"
    else:
        always = sources == ["**"]
    if not always and not sources:
        return SkippedRule(rule_id, file, "no %s, so there is no path to match" % key)

    globs = []
    for source in [] if always else sources:
        if format != "claude" and "/" not in source:
            globs.append(Glob(source, compile_glob("**/" + source).regex))
        else:
            globs.append(compile_glob(source))
    description = data.get("description", "")
    return Rule(
        id=rule_id,
        file=file,
        format=format,
        description=description if isinstance(description, str) else "",
        body=body,
        paths=tuple(globs),
        always=always,
    )


def load_rules(directories: Sequence[Path]) -> RuleSet:
    """Load every rule under the directories.

    Raises RuleError for a missing directory, no rule files or a duplicate id.
    """
    rules: List[Rule] = []
    broken: List[BrokenRule] = []
    skipped: List[SkippedRule] = []
    seen: Dict[str, str] = {}
    for directory in map(Path, directories):
        if not directory.is_dir():
            raise RuleError("rules directory not found: %s" % directory)
        found = sorted(
            Path(root) / name
            for root, _, names in os.walk(directory)
            for name in names
            if name.endswith((".md", ".mdc"))
        )
        if not found:
            raise RuleError("no rule files in %s" % directory)
        for path in found:
            rule_id = path.relative_to(directory).with_suffix("").as_posix()
            file = path.as_posix()
            if rule_id in seen:
                raise RuleError("duplicate rule id %r: %s and %s" % (rule_id, seen[rule_id], file))
            seen[rule_id] = file
            try:
                text = path.read_text(encoding="utf-8")
                parsed = parse_rule(text, rule_id, file, detect_format(path))
            except OSError as error:
                raise RuleError("cannot read %s: %s" % (file, error)) from None
            except UnicodeDecodeError:
                broken.append(BrokenRule(rule_id, file, "not valid UTF-8"))
            except RuleError as error:
                broken.append(BrokenRule(rule_id, file, str(error)))
            else:
                if isinstance(parsed, SkippedRule):
                    skipped.append(parsed)
                else:
                    rules.append(parsed)
    return RuleSet(
        tuple(sorted(rules, key=lambda rule: rule.id)),
        tuple(sorted(broken, key=lambda rule: rule.id)),
        tuple(sorted(skipped, key=lambda rule: rule.id)),
    )
