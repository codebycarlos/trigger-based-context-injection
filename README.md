# rulematch

rulematch tells you which of your written rules apply to a diff, and why. It matches
file path globs and regular expressions over the changed lines, and its linter rejects
weak triggers. It calls no model and uses only the Python 3.9+ standard library.

## Write a rule

A rule is a markdown file in `.rules/`. Save this as `.rules/no-shell-true.md`:

```markdown
---
description: Pass subprocess arguments as a list
paths: ['src/**/*.py']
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

`match` lines are examples the rule must apply to, and `skip` lines are examples it must
not. The [specification](docs/spec.md) lists every key.

## Check a diff

rulematch runs from a checkout of this repository. From your own project, run:

```sh
export PYTHONPATH=/path/to/rulematch
git diff main... | python3 -m rulematch check --format json
```

Run it from your project's root, or pass `--rules`. `git diff main...` covers committed
changes only; use `git diff HEAD` to include work in progress. A pipe hides a failed
`git diff`, which then looks like an empty diff, so scripts need `set -o pipefail`.

If a changed file under `src/` adds `subprocess.run(c, shell=True)` at line 12, the
output is:

```json
{"version": 1,
 "matched": [{"id": "no-shell-true", "file": ".rules/no-shell-true.md",
   "description": "Pass subprocess arguments as a list",
   "why": [{"path": "src/run.py", "glob": "src/**/*.py", "side": "added", "line": 12,
            "pattern": "\\bsubprocess\\.\\w+\\(.*shell=True",
            "text": "subprocess.run(c, shell=True)"}],
   "total": 1}],
 "findings": [],
 "skipped": []}
```

## Commands

| Command | What it does |
|---|---|
| `python3 -m rulematch check` | Lists the rules that apply to a diff, and lints the rules |
| `python3 -m rulematch lint` | Lints the rules without a diff |
| `python3 -m rulematch explain RULE_ID` | Shows which conditions of one rule passed or failed |

`check` and `explain` read the diff from stdin, or from `--diff FILE`. `--rules DIR`
points at another rules directory.

| Exit code | Meaning |
|---|---|
| 0 | No findings, whether or not any rule matched |
| 1 | At least one lint finding |
| 2 | Bad usage, unreadable or malformed input, or a missing or empty rules directory |

## What the linter rejects

| Code | Problem |
|---|---|
| `invalid` | The rule file cannot be read, or has no trigger |
| `broad` | The trigger catches nearly anything |
| `narrow` | A path glob or pattern that no `match` example exercises |
| `untested` | Fewer than two `match` examples, or no `skip` example |
| `failed` | An example does not behave as the rule file says |

A rule with a finding other than `invalid` still matches, so a lint failure never hides
a rule. These checks are heuristics.

## Integrations

[`integrations/`](integrations/) has a Claude Code hook, a Git pre-commit hook and an
example GitHub Actions workflow. Each file says how to install it.

## Existing instruction files

rulematch also reads Claude Code (`.claude/rules`), Cursor (`*.mdc`), and Copilot
(`*.instructions.md`) files as path-only rules. Point `--rules` at the folder that holds
them. The [specification](docs/spec.md#importing-path-only-rule-formats) says how each
format maps, and which parts of that mapping are assumptions.

## Limits

- Patterns are line-based. A pattern cannot match across lines.
- A search that backtracks too long stops the run with exit code 2. This protection is
  partial outside Unix, so trust rule files as you trust code.
- Matching by path and content is not new. The
  [specification](docs/spec.md#what-already-exists) lists similar tools.

## License

[MIT](LICENSE). To change the code, see [CONTRIBUTING.md](CONTRIBUTING.md).
