# Guide

Trigger-based context injection picks the topics a diff triggers. The command line and the
folder name say "rule" for what these pages call a topic.

## Install

From a checkout of this repository:

```sh
python3 -m venv ~/.venvs/trigger-based-context-injection
~/.venvs/trigger-based-context-injection/bin/pip install /path/to/trigger-based-context-injection
source ~/.venvs/trigger-based-context-injection/bin/activate
```

Or skip installing. Set `PYTHONPATH=/path/to/trigger-based-context-injection`, then type
`python3 -m trigger_based_context_injection` wherever this page says
`trigger-based-context-injection`.

## Use

Run these from your project's root. Topics are markdown files in `.rules/`.

| Command | What it does |
|---|---|
| `git diff HEAD \| trigger-based-context-injection check` | Topics triggered by your uncommitted changes to tracked files |
| `git diff main... \| trigger-based-context-injection check` | Topics triggered by the commits on your branch |
| `git diff HEAD \| trigger-based-context-injection explain no-shell-true` | Which conditions of one topic passed or failed |
| `trigger-based-context-injection lint` | Problems in the topics themselves |

`--rules DIR` reads another folder and may be repeated. `--diff FILE` reads a saved diff.
`--format json` gives `check` and `lint` machine-readable output.

| Exit code | Meaning |
|---|---|
| 0 | No linter findings, whether or not anything matched |
| 1 | At least one linter finding |
| 2 | It could not run: bad usage, bad diff, or a missing, empty or linked rules folder |

A pipe hides a failed `git diff`, which then looks like an empty diff, so scripts need
`set -o pipefail`.

## Feeding an AI's context

`check --body` prints the matched topics with their text, ready to put in a prompt. Add
`--format json` if your own code builds the prompt.

For Claude Code, [`integrations/claude-code/`](../integrations/claude-code/) has a hook that
does this after each file edit: it diffs that file against the last commit and adds the
triggered topics to the assistant's context. Merge `settings.example.json` into your
project's `.claude/settings.json` and put your checkout's path in it. When the assistant adds
the `shell=True` line to `src/run.py`, the hook hands it this:

```text
Written rules that apply to the changes in src/run.py:

## no-shell-true: Pass subprocess arguments as a list
Triggered at line 2.
Never build a shell string from input. Pass the arguments as a list.
```

[`integrations/`](../integrations/) also has a Git pre-commit hook and an example GitHub
Actions workflow. Each file says how to install it.

## How triggers work

| Key | The topic is picked when |
|---|---|
| `paths` | A changed file matches one of these globs |
| `exclude` | ...and matches none of these |
| `added`, `removed` | ...and an added or removed line matches one of these regular expressions |
| `unless` | ...on a line that does not also match one of these |
| `always: true` | The diff is not empty |

One file has to pass every condition. Unchanged lines never count. `match` and `skip` are
examples that must and must not trigger. The [specification](spec.md) has the details.

It also reads Claude Code (`.claude/rules`), Cursor (`*.mdc`) and Copilot
(`*.instructions.md`) files, using their paths only. Point `--rules` at their folder. The
[specification](spec.md#importing-path-only-rule-formats) says where the matching may
differ from each tool's.

## The linter

`trigger-based-context-injection lint` checks each trigger against its examples and a small
built-in sample of code. From a checkout of this repository:

```sh
trigger-based-context-injection lint --rules examples/weak-rules
```

```text
broad  broad: pattern \w matches 87% of ordinary code lines  [examples/weak-rules/broad.md]
failed  failed: skip example applies: a.py: model.eval()  [examples/weak-rules/failed.md]
invalid  invalid: unknown key 'path', did you mean 'paths'?  [examples/weak-rules/invalid.md]
narrow  narrow: added pattern \bexecfile\( hits no match example  [examples/weak-rules/narrow.md]
untested  untested: fewer than two distinct match examples  [examples/weak-rules/untested.md]
untested  untested: no skip example  [examples/weak-rules/untested.md]
5 rules checked, 6 findings
```

`check` runs the linter too. A topic with a finding still matches, unless the finding is
`invalid`. `allow: ['broad: reason']` silences `broad`, `narrow` or `untested` for one topic.

## Limits

- Patterns see one changed line at a time.
- A trigger is text matching. It does not understand the code, so it can pick a topic that
  does not matter or miss one that does.
- The linter's judgements are estimates. It does not measure triggers against your
  repository.
- The Claude Code hook sees edits made with the Edit, Write and NotebookEdit tools, not
  files changed by shell commands. It adds a topic again on each matching edit, and truncates
  what it adds at 8,000 characters.
- A new file that Git does not track yet is not in `git diff HEAD`.
- A regular expression that backtracks too long stops the run. This protection is partial
  outside Unix, so trust topic files as you trust code.
- Matching by path and content is not new. The
  [specification](spec.md#what-already-exists) lists related tools.
