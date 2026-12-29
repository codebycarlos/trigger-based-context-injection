# Contributing

[docs/spec.md](docs/spec.md) says how the tool behaves. A change in behaviour updates
the specification in the same change.

## Constraints

- Python 3.9+ standard library only, with no dependencies.
- No model calls, network access, or subprocesses in the package.
- Dependencies point one way: `instructions` and `diff` import no sibling module, `match`
  imports both, `lint` imports those three, and `cli` imports all.
- `match.py` is the only evaluator and does no I/O.
- Within one JSON output version, fields are only added.

## Modules

| Module | Owns |
|---|---|
| `src/trigger_based_context_injection/instructions.py` | Instruction files, frontmatter, imports, globs, examples |
| `src/trigger_based_context_injection/diff.py` | Unified diff parsing |
| `src/trigger_based_context_injection/match.py` | The one evaluator used by check, explain and example tests; no I/O |
| `src/trigger_based_context_injection/lint.py` | Findings and the line corpus |
| `src/trigger_based_context_injection/cli.py` | Arguments, I/O, rendering, exit codes |

## Tests

Tests use `unittest` and live in `tests/`. From the repository root, run:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```

A bug fix comes with a test that fails without it.

## Examples and instructions

Write invented examples. Do not copy instructions or code from a private codebase.
