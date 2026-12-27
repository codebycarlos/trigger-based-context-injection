# Trigger-based context injection

**This is a technique for giving an AI model only the instructions that matter for a change, such
as one you're asking it to review.**

## The problem

AI tools read a limited amount of text at once, called the "context". Put every instruction you have into
it and it fills up quickly. It's also more expensive, since you usually pay for every bit of text the
model reads (measured in "tokens"), and the one instruction your change needs can get lost among the rest.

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
on. Some tools can also load instructions by file path, such as Claude Code's `.claude/rules`, Cursor's
rules and Copilot's instruction files. If that's enough for you, use it.

This technique goes a step further and looks at the lines you actually changed, so two edits to the
same file can get different instructions. It also tells you why each one was picked.

## What you could use it for

The main use is making sure a skill or agent is given your instructions for the change in front of it, such
as a code review.

Without this, a review skill can load every instruction, or hope the model picks the right ones to
read. With it, code checks the diff and hands the model each instruction whose trigger matches.

For example, you ask for a review of a change that drops a database column and removes an assertion
(a check) from a test:

1. The review skill runs the check on the diff.
2. The check matches the instructions for destructive SQL and removed assertions.
3. The model reviews the change with those in front of it, and names the instruction behind each
   point.

The Claude Code plugin includes this as a
[review skill](integrations/claude-code/skills/review-with-instructions/SKILL.md), and a hook that
gives Claude the matching instructions while it edits. There are more
[example instructions](examples/instructions/) too.

## Getting started

You'll need git and Python 3.9 or later.

### Install

```sh
pip install git+https://github.com/codebycarlos/trigger-based-context-injection.git@v0.3.0
```

If `pip` refuses, the [guide](docs/guide.md#install) shows how to use a virtual environment.

### Try it

From a git repo that has at least one commit:

```sh
mkdir .instructions
curl -o .instructions/destructive-sql.md https://raw.githubusercontent.com/codebycarlos/trigger-based-context-injection/v0.3.0/examples/instructions/data/destructive-sql.md
echo 'DROP TABLE drafts;' > cleanup.sql
git add -N cleanup.sql
git diff HEAD | trigger-based-context-injection check --body
```

You should see the instruction, why it was picked and its text. It only prints: it doesn't contact
any AI. To remove the trial files afterwards:

```sh
git rm --cached cleanup.sql && rm cleanup.sql .instructions/destructive-sql.md && rmdir .instructions
```

### Write your own instruction

Each instruction is a markdown file. For example, this is
[`destructive-sql.md`](examples/instructions/data/destructive-sql.md):

```markdown
---
description: Dropping data needs a rollback plan
paths:
  - '**/*.sql'
added:
  - '(?i)\bdrop\s+(table|column)\b'
match:
  - 'migrations/1.sql: DROP TABLE drafts;'
  - 'db/x.sql: alter table t drop column c;'
skip:
  - 'db/x.sql: CREATE TABLE drafts (id int);'
---
Write down how to restore what is dropped.
```

- `paths`: the files it's about.
- `added`: patterns that an added line has to match.
- `match` and `skip`: examples that should and shouldn't trigger it. Write at least two `match` and
  one `skip`, and `lint` will check them for you.
- The text at the bottom is what the model gets to read.

If an instruction applies to every change, use `always: true` instead of triggers.

## Go further

- [Guide](docs/guide.md): every command, trigger and the linter (which checks your instructions for
  mistakes).
- [Claude Code plugin](integrations/claude-code/): the one ready-made AI integration so far. Any tool that
  reads text can use the output.
- [Pre-commit hook](integrations/pre-commit/) and [CI example](integrations/ci/): run it on every
  commit or pull request.
- [Specification](docs/spec.md) and [related tools](docs/spec.md#what-already-exists).
- [Contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).

## Limits

- It only matches text in changed lines, so it can pick the wrong instruction or miss one.
- There has to be a change. Asking a question won't trigger anything.
- Someone has to write the instructions and keep them up to date.
- Nobody has measured yet whether it makes a model follow instructions better.
