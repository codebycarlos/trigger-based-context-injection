# Contributing

[docs/spec.md](docs/spec.md) says how rulematch behaves. A change in behaviour updates
the specification in the same change.

## Constraints

- Python 3.9+ standard library only, with no dependencies.
- No model calls, network access, or subprocesses in the package.
- Dependencies point one way: `rules` and `diff` import no sibling module, `match`
  imports both, `lint` imports those three, and `cli` imports all.
- `match.py` is the only evaluator and does no I/O.
- Within one JSON output version, fields are only added.

## Tests

Tests use `unittest` and live in `tests/`. From the repository root, run:

```sh
python3 -m unittest discover -s tests
```

A bug fix comes with a test that fails without it.

## Examples and rules

Write invented examples. Do not copy rules or code from a private codebase.
