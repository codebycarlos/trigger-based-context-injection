# Guide

Trigger-based context injection picks the instructions a diff triggers.

## Install

Install a released version, so an update can't change things under you:

```sh
pip install git+https://github.com/codebycarlos/trigger-based-context-injection.git@v0.2.0
```

[Releases](https://github.com/codebycarlos/trigger-based-context-injection/releases) lists the versions.
Before 1.0, a new minor version may change how things behave.

To work from a checkout instead:

```sh
python3 -m venv ~/.venvs/trigger-based-context-injection
~/.venvs/trigger-based-context-injection/bin/pip install /path/to/trigger-based-context-injection
source ~/.venvs/trigger-based-context-injection/bin/activate
```

Replace `/path/to/` with where your checkout is, and run the `source` line again in each new
terminal.

Or skip installing. Set `PYTHONPATH=/path/to/trigger-based-context-injection/src`, then type
`python3 -m trigger_based_context_injection` wherever this page says
`trigger-based-context-injection`.

## Use

Run these from your project's root. Instructions are markdown files in `.instructions/`,
and an instruction's name is its file name without `.md`. In the table, use your main branch's name
for `main`. If git is set to always use colour, run `git diff --no-color HEAD`.

| Command | What it does |
|---|---|
| `git diff HEAD \| trigger-based-context-injection check` | Instructions triggered by your uncommitted changes to tracked files |
| `git diff main... \| trigger-based-context-injection check` | Instructions triggered by the commits on your branch |
| `git diff HEAD \| trigger-based-context-injection explain no-shell-true` | Which conditions of one instruction passed or failed |
| `trigger-based-context-injection lint` | Problems in the instructions themselves |

`--instructions DIR` reads another folder and may be repeated. `--diff FILE` reads a saved diff.
`--format json` gives `check` and `lint` machine-readable output.

| Exit code | Meaning |
|---|---|
| 0 | No linter findings, whether or not anything matched |
| 1 | At least one linter finding |
| 2 | It could not finish: bad usage, bad diff, an instruction that could not run, or a missing, empty or linked instructions folder |

If your Git settings change the path prefixes, add `--src-prefix=a/ --dst-prefix=b/`. Add
`--text` if a `-diff` attribute hides files.

A pipe hides a failed `git diff`, which then looks like an empty diff, so scripts need
`set -o pipefail`.

## Feeding an AI's context

`check --body` prints the matched instructions with their text, ready to put in a prompt. Add
`--format json` if your own code builds the prompt.

[`integrations/`](../integrations/) has a Git pre-commit hook, which blocks a commit when an
instruction has a mistake, and an example GitHub Actions workflow. For Claude Code there is also
[a plugin](../integrations/claude-code/).

## How triggers work

| Key | The instruction is picked when |
|---|---|
| `paths` | A changed file matches one of these globs |
| `exclude` | ...and matches none of these |
| `added`, `removed` | ...and an added or removed line matches one of these regular expressions |
| `added_text`, `removed_text` | ...or all the added, or removed, lines together match one, so a pattern can span lines |
| `unless` | ...on a line that does not also match one of these |
| `flags` | Changes how the patterns read: `multiline`, `ascii` |
| `any_change` | A changed file matches one of these globs, whatever its lines say |
| `unless_changed` | ...and no file in the diff matches one of these |
| `always: true` | The diff is not empty |
| `empty_diff: true` | With `always`, even when the diff is empty |

Apart from `any_change`, which is enough by itself, and `unless_changed`, which looks at the
whole diff, one file has to pass every condition. Unchanged lines never count. `match` and `skip` are
examples that must and must not trigger. The [specification](spec.md) has the details.

This one asks for a test when code changes and no test does:

```yaml
paths: ['src/**/*.py']
unless_changed: ['tests/**']
```

And this one catches an error being ignored over two lines:

```yaml
paths: ['**/*.py']
added_text: ['except\b.*:\n\s*pass\b']
```

If all you have is a list of changed files, pass it with `--changed-files`. Patterns cannot be
tested without the lines, so those instructions are picked by path and marked as not checked.

It also reads Claude Code (`.claude/rules`), Cursor (`*.mdc`) and Copilot
(`*.instructions.md`) files, using their paths only. Point `--instructions` at their folder. The
[specification](spec.md#importing-path-only-instruction-formats) says where the matching may
differ from each tool's.

## The linter

`trigger-based-context-injection lint` checks each trigger against its examples and a small
built-in sample of code. From a checkout of this repository:

```sh
trigger-based-context-injection lint --instructions examples/weak-instructions
```

```text
broad  broad: pattern \w matches 87% of ordinary code lines  [examples/weak-instructions/broad.md]
failed  failed: skip example applies: a.py: model.eval()  [examples/weak-instructions/failed.md]
invalid  invalid: unknown key 'path', did you mean 'paths'?  [examples/weak-instructions/invalid.md]
narrow  narrow: added pattern \bexecfile\( hits no match example  [examples/weak-instructions/narrow.md]
untested  untested: fewer than two distinct match examples  [examples/weak-instructions/untested.md]
untested  untested: no skip example  [examples/weak-instructions/untested.md]
5 instructions checked, 6 findings
```

`check` runs the linter too. An instruction with a finding still matches, unless the finding is
`invalid`. `allow: ['broad: reason']` silences `broad`, `narrow` or `untested` for one instruction.

## Limits

- Patterns see only changed lines. `added_text` joins them, including lines that are far apart
  in the file.
- A trigger is text matching. It does not understand the code, so it can pick an instruction that
  does not matter or miss one that does.
- The linter's judgements are estimates. It does not measure triggers against your
  repository.
- Patterns cannot read binary or UTF-16 files, and see only the first 10,000 characters of a
  line. Both are listed under `Not checked:`.
- A new file that Git does not track yet is not in `git diff HEAD`.
- A run stops searching after 15 seconds (`--time-limit` changes this) and names each
  instruction it did not check.
- A regular expression that backtracks too long stops the run. This protection is partial
  outside Unix, so trust instruction files as you trust code.
- Matching by path and content is not new. The
  [specification](spec.md#what-already-exists) lists related tools.
