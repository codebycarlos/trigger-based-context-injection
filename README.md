# Trigger-based context injection

**This is a technique for giving an AI model only the instructions that matter for the change you
just made.**

## The problem

AI tools read a limited amount of text at once, called the "context". Put every rule you have into
it and it fills up quickly. It's also more expensive, since you usually pay for every bit of text the
model reads (measured in "tokens"), and the one rule your change needs can get lost among the rest.

## How it works

1. You write each instruction once and say when it applies. That condition is the "trigger".
2. You change something, for example you edit a file.
3. Regular code (not the model) checks the change against every trigger.
4. Only the instructions that match get given to the model.

Say you want a rollback plan (how to undo it) any time someone drops a database column. The trigger
is the words `DROP COLUMN` in a `.sql` file. Add those words and the model gets the instruction. Fix
a typo somewhere else and it doesn't.

![A change that drops a database column triggers three of five instructions, and only those three reach the model](docs/images/how-it-works.svg)

## Isn't this what `CLAUDE.md` or `AGENTS.md` do?

Files like `CLAUDE.md` and `AGENTS.md` are usually read in full every time, whatever you're working
on. Some tools can also load rules by file path, such as Claude Code's `.claude/rules`, Cursor's
rules and Copilot's instruction files. If that's enough for you, use it.

This technique goes a step further and looks at the lines you actually changed, so two edits to the
same file can get different instructions. It also tells you why each one was picked.

## What you could use it for

- A database change adds `DROP COLUMN` -> ask how the data would be restored.
- A test loses an assertion (a check) -> ask why.
- A recipe adds nuts -> name the allergen.
- A price list changes -> say whether VAT is included.

There are more in the [example instructions](examples/instructions/).

## Try it

This repo includes a small command-line tool that does steps 3 and 4, so you can see it working.
You'll need git and Python 3.9 or later, and there's nothing to install:

```sh
git clone https://github.com/codebycarlos/trigger-based-context-injection.git
cd trigger-based-context-injection
PYTHONPATH=src python3 -m trigger_based_context_injection check --instructions examples/instructions --diff examples/diffs/data.diff
```

It reads an example change and prints the instructions that match, and why. It doesn't contact any
AI or change any files.

## Go further

- [Getting started](docs/getting-started.md): write an instruction and use it on your project.
- [Guide](docs/guide.md): every command, trigger and the linter (which checks your instructions for
  mistakes).
- [Claude Code](integrations/claude-code/): the one ready-made AI integration so far. Any tool that
  reads text can use the output.
- [Pre-commit hook](integrations/pre-commit/) and [CI example](integrations/ci/): run it on every
  commit or pull request.
- [Specification](docs/spec.md) and [related tools](docs/spec.md#what-already-exists).
- [Contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).

## Limits

- It only matches text, one line at a time, so it can pick the wrong instruction or miss one.
- There has to be a change. Asking a question won't trigger anything.
- Someone has to write the instructions and keep them up to date.
- Nobody has measured yet whether it makes a model follow instructions better.
