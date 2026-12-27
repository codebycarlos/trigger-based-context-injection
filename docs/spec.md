# Trigger-based context injection specification

Trigger-based context injection answers "which of these written instructions apply to this diff,
and why". It matches file path globs and regular expressions over changed lines, and its
linter rejects weak triggers. It uses the Python 3.9+ standard library only, calls no model
and runs no network or subprocess code.

## What already exists

Checked against each project's public pages on 25 December 2026. Nothing was run.

| Tool | What its pages say |
|---|---|
| [Continue rules](https://docs.continue.dev/customize/deep-dives/rules) | Markdown rules with `globs` and a content `regex`, applied to files provided as context |
| [Hookify](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/hookify) | Markdown rules with regexes on commands, prompts, file paths and new text, run as Claude Code works; a rule can warn or block |
| [Danger JS](https://danger.systems/js/) | Checks written in JavaScript or TypeScript that can read a pull request's changed files and their diffs |
| [Semgrep](https://docs.semgrep.dev/writing-rules/testing-rules) | Code analysis rules, tested against annotated matching and non-matching code |
| [pre-commit](https://pre-commit.com/) | `check-hooks-apply` and `check-useless-excludes` catch dead triggers |
| [Claude Code](https://code.claude.com/docs/en/memory), [Cursor](https://cursor.com/docs/context/rules), [Copilot](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions) | Instruction files scoped by path |

[RuleMule](https://github.com/hjanuschka/rulemule) is in private preview and its public page
does not say how it works, so no comparison is made.

Matching by path and content is not new, and we do not claim it. What this project puts
together is a model-free answer for a diff, the reason each instruction matched, and a linter for
weak triggers. We have not shown that no other tool does the same.

## Instruction files

One markdown file per instruction in an instructions directory (default `.instructions/`, searched
recursively). The id is the path under that directory without its extension.

```markdown
---
description: Pass subprocess arguments as a list
paths: ['src/**/*.py']
exclude: ['src/vendor/**']
added: ['\bsubprocess\.\w+\(.*shell=True']
unless: ['# shell-ok']
match:
  - 'src/a.py: subprocess.run(cmd, shell=True)'
  - 'src/jobs/b.py: subprocess.call(x, shell=True)'
skip:
  - 'src/a.py: subprocess.run(["ls"])'
---
Pass arguments as a list.
```

| Key | Type | Meaning |
|---|---|---|
| `description` | string | Shown in output |
| `paths` | list of globs | File must match one; omitted means any path |
| `exclude` | list of globs | File must match none |
| `added`, `removed` | list of regexes | Patterns tested on one changed line at a time |
| `added_text`, `removed_text` | list of regexes | Patterns tested on all of a file's added, or removed, lines joined |
| `unless` | list of regexes | Cancels a hit on a line it also matches |
| `flags` | list | `multiline`, `ascii`, or both, for every pattern in the file |
| `any_change` | list of globs | Any change to one of these is enough, without a pattern |
| `unless_changed` | list of globs | Does not apply when any file in the diff matches |
| `always` | boolean | Applies to any non-empty diff; excludes every trigger key above |
| `empty_diff` | boolean | With `always`, applies to an empty diff too |
| `match`, `skip` | list of examples | Must apply, must not apply |
| `allow` | list of `code: reason` | Silences `broad`, `narrow` or `untested` for this instruction; a reason is required |

### Frontmatter subset

`key: value` with a string or `true`/`false`; inline lists `[a, b]`; block lists of
`- item`; `#` comment lines. Single-quoted strings are literal (`''` means `'`), so regex
backslashes survive. Double-quoted strings take JSON escapes. Unknown keys, duplicate keys
and any other syntax are errors, and an unknown key suggests a close known one or lists them
all. A trigger key that is present but empty is an error; `match`, `skip` and `allow` may be empty.

## Matching

- An instruction applies when **one file** passes the path test and, if the instruction has
  patterns, has changed lines that hit. Only `unless_changed` looks at other files.
- List entries are alternatives. All four pattern keys are alternatives to each other.
- `added` and `removed` are Python `re.search` over one changed line without its `+` or `-`.
  Context lines never match. Only the first 10,000 characters of a line are searched, and a cut
  is reported in `not_checked`.
- A file that Git reports as binary, or whose lines hold NUL (as UTF-16 does), cannot be read by
  patterns. It is reported in `not_checked`. Run `git diff --text` to search files that a `-diff`
  attribute hides.
- Possessive repeats, atomic groups and a global flag such as `(?i)` in the middle of a pattern
  are errors on every Python version.
- `added_text` and `removed_text` search a file's added, or removed, lines joined with a
  newline, so a pattern can span lines. Lines from separate hunks sit next to each other. A
  side with no lines is not searched. `^` and `$` mean the start and end of the joined text
  unless `flags` has `multiline`, and `.` does not cross a newline without `(?s)`. A hit is
  reported on the line where the match starts, once per pattern and file. `unless` cancels a
  match when it hits any line the match covers, and the search goes on.
- A single pattern can set its own flags inline, such as `(?m)` or `(?a)`.
- `any_change` is an alternative to the patterns: `paths` still limits where the patterns are
  tested, not `any_change`. `exclude` limits both. It needs at least one pattern, because
  without one `paths` already does this.
- `unless_changed` is tested against every path in the diff, and every path listed with
  `check --also-changed FILE`, including the file itself and
  both names of a rename.
- Without patterns, any change to a matching path applies, including delete, rename,
  binary and mode-only changes. Renames and copies test the old and new paths; either
  may qualify, and `exclude` is tested against the same path.

### Globs

Repository-root anchored, case-sensitive, matched against `/`-separated paths. `*` and `?`
stay within one segment. `**/` spans zero or more directories and a trailing `/**` matches
everything below. `{a,b}` expands to alternatives. Every other character, including `[`,
is literal. A leading `/` or `./` is ignored, in each brace alternative. A trailing `/` and
empty, `.` or `..` segments are errors. Dot files get no special treatment. A glob holds at most
500 characters and 32 braces, and expands to at most 256 alternatives.

An instruction's id is its path below its instructions folder, without the suffix. Ids must be
unique across all the folders given, so prefer one folder with subfolders.

A link inside an instructions directory that resolves outside it is `invalid`, as is anything
that is not a regular file.

An instructions directory that is itself a symlink, or is reached through one below the working
directory, is refused with exit code 2, as is a folder that cannot be listed.

## Importing path-only instruction formats

Existing instruction files load as path-only instructions, so a team can ask "which of these
apply" without rewriting them. Detection is by file name.

| Format | Files | Path key | Becomes `always` when |
|---|---|---|---|
| Claude Code | `.md` under a `.claude/rules` directory | `paths` | `paths` is absent |
| Cursor | `*.mdc` | `globs` (list or comma-separated, often unquoted) | `alwaysApply: true`, or `globs` is `**` or `**/*` |
| Copilot | `*.instructions.md` | `applyTo` (comma-separated) | `applyTo` is `**` or `**/*` |

- Foreign frontmatter is read leniently: other keys are ignored and unquoted values allowed. A
  path list may span lines. `null` or `~` means empty, and a `|` or `>` block is an error.
- `allow` is a key of this format only, so it has no effect in an imported file.
- A Cursor rule with neither `globs` nor `alwaysApply: true` is chosen by a model or by
  hand, so it is listed under `skipped`, as is a Copilot file with no `applyTo`.
- In Claude Code and Cursor files, a glob or brace alternative with no `/` is treated as
  `**/<glob>`. Claude Code documents this. For Cursor it is our assumption, and one Cursor example
  suggests `*.ts` may mean the root only, so this tool can match more than Cursor does.
- Copilot globs are root-anchored: `*.py` means the current folder only.
- `[...]` classes stay literal in every format, although Claude Code reads them as classes.
- Imported instructions have no examples, so `untested` does not apply to them.
- Continue's `regex` is not imported: it tests whole-file content, not changed lines.

## Linter

| Code | Reported when |
|---|---|
| `invalid` | Bad frontmatter, key, glob or regex, or no trigger and not `always` |
| `broad` | With no patterns, `paths` matching over 75% of a built-in list of paths; a pattern hitting over 20% of a built-in corpus of code lines, or all patterns together over 40% (90% when `paths` names only other kinds of file); an `added_text`/`removed_text` pattern hitting over 50% of runs of three corpus lines |
| `narrow` | A `paths` or `any_change` entry that no `match` example satisfies, a pattern that hits no `match` example, `exclude` cancelling everything below folders, or `unless` hitting over 50% of the corpus |
| `untested` | Fewer than two distinct `match` examples or no `skip` example (`always` and imported instructions are exempt) |
| `failed` | A `match` example does not apply, or a `skip` example does |

`invalid` and `failed` cannot be allowed. "Narrow" means unexercised by the examples, not
measured against a repository. These checks are heuristics.

An instruction that is `invalid` cannot be matched and is reported in `findings`. An instruction with any
other finding **still matches**: a lint failure never makes an instruction silently disappear.

### Examples

`path: line` is an added line. `path: -line` is a removed line. A leading `+` marks an
added line whose text starts with `-` or `+`. One space after the colon is a separator and
is not part of the line. A bare path is a change with no lines, for path-only instructions.
For several lines, double-quote the example and separate them with `\n`, as in
`"src/a.py: try:\n    pass"`. An example is a diff of one file, so to test `unless_changed`
use a `skip` example whose own path matches it.

## Command line

```
trigger-based-context-injection check   [--instructions DIR] [--diff FILE | --changed-files FILE] [--format json|text] [--body]
trigger-based-context-injection lint    [--instructions DIR] [--format json|text]
trigger-based-context-injection explain INSTRUCTION_ID [--instructions DIR] [--diff FILE | --changed-files FILE]
```

The diff is read from stdin unless `--diff` names a file, for example
`git diff main... | python3 -m trigger_based_context_injection check`. `--instructions` may repeat. `check` also lints.
`--changed-files` takes one path per line, as `git diff --name-only` writes them. With no lines
to test, an instruction that has patterns applies to every file that passes its path test and
is marked `unchecked`, so nothing is dropped in silence. An instruction with patterns and no
`paths` therefore applies to any listed file.

`--body` adds instruction text to the output. `explain` shows each condition per file, which
failed first and what it was tested against. `--version` prints the version.

Exit codes: 0 no findings (with or without matches), 1 any finding, 2 bad usage, unreadable
or malformed input, a terminal or closed standard input, a missing or empty instructions
directory, an instruction that could not be run, or an internal error; 130 interrupted. An empty
diff is valid and matches only instructions with `empty_diff: true`.

## Output

```json
{"version": 1,
 "matched": [{"id": "no-shell-true", "file": ".instructions/no-shell-true.md",
   "description": "Pass subprocess arguments as a list",
   "why": [{"path": "src/run.py", "glob": "src/**/*.py", "side": "added", "line": 12,
            "pattern": "\\bsubprocess\\.\\w+\\(.*shell=True",
            "text": "subprocess.run(c, shell=True)"}],
   "total": 1}],
 "findings": [{"id": "everything", "file": ".instructions/everything.md",
   "code": "broad", "detail": "glob **"}],
 "skipped": [],
 "errors": [],
 "not_checked": []}
```

`errors` lists instructions that could not be run, as `id`, `file` and `detail`; the others still
run and the exit code is 2. `not_checked` lists content that no pattern saw, as `id`, `path` and
`reason`; it does not change the exit code. A matched line longer than 200 characters is shown as
the part around the match, with `...` where it was cut.

A path-only hit has `null` for `side`, `line`, `pattern` and `text`; an `always` instruction has an
empty `why`. A match made only from paths, because `--changed-files` was used, has
`"unchecked": true`; the key is absent otherwise. `why` holds at most five hits per instruction and `total` counts all of them. Line
numbers come from the new file for additions and the old file for removals. Instructions are
sorted by id and hits by path, line and side. Fields are only added within a version.

## Modules

| Module | Owns |
|---|---|
| `src/trigger_based_context_injection/instructions.py` | Instruction files, frontmatter, imports, globs, examples |
| `src/trigger_based_context_injection/diff.py` | Unified diff parsing |
| `src/trigger_based_context_injection/match.py` | The one evaluator used by check, explain and example tests; no I/O |
| `src/trigger_based_context_injection/lint.py` | Findings and the line corpus |
| `src/trigger_based_context_injection/cli.py` | Arguments, I/O, rendering, exit codes |

Dependencies point one way: `instructions` and `diff` import no sibling, `match` imports both,
`lint` imports those three, `cli` imports all.

The diff parser counts hunk lines, so changed text starting `++` is not read as a header.
Submodule rows from `--submodule=log` and `=diff` count as a change to that path. Path prefixes
it does not recognise are an error, so run Git with `--src-prefix=a/ --dst-prefix=b/`.
In `git format-patch` output it skips each commit message. The diff starts at the first
`diff --git` line that has a Git header after it and a diffstat before it, or, with no
diffstat, just a Git header after it. So with `--no-stat`, a whole diff quoted in a message
is still read. It drops a byte order mark from a file's first line.
It decodes Git's quoted paths and rejects combined (merge) diffs.

## Limits, to repeat in the guide

Python `re` has no timeout, so each search runs under a CPU-time
limit (a search over a file's joined lines gets five times as long) on Unix in the main thread. Elsewhere, patterns that nest unbounded repeats are
refused, which misses some patterns that run for ever, such as `(a|a)*b`. Either case is an error
with exit code 2, never a silent non-match. A signal does not interrupt every search promptly,
which is why long lines are cut.

All the searches of one run also share a deadline of 15 wall-clock seconds, which
`check --time-limit SECONDS` changes. An instruction that still has to search after it is listed
under `errors` as not checked, with exit code 2. Trust instruction files as you trust code.

## Later, not in the first version

Breadth measured against Git history, globs checked against tracked files, `--base REF`,
path-only matching for edit hooks, a `new` command and CI annotations.
