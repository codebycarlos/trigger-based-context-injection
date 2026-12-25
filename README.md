# Trigger-based context injection

Give an AI model the right instructions because of what is happening, not because it thought to look.

## The problem

People write down instructions, warnings and know-how for AI models. Getting them to the
model usually goes one of two ways:

- **Load everything.** The context window fills with instructions about things that are not
  happening, and the model can easily ignore the one it needed.
- **Fetch on demand.** The model decides what to read. It does not look up a warning it does
  not know it needs.

## The technique

Each instruction states its own triggers: conditions on the input in front of the model.
Before the model sees that input, plain code checks the triggers and adds only the
instructions that match, each with the reason. The model has no say in the choice, so the same
input always gets the same instructions.

![A change that drops a database column triggers three of five instructions, and only those three reach the model](docs/images/how-it-works.svg)

The input can be anything you can write a condition against: a code change, a message, a
document, a tool call.

## What this tool covers

This is an implementation for changes to text files. Its input is a diff, and its triggers
are file paths and patterns for added or removed lines.

Code review is the obvious use: a change that adds `DROP COLUMN` in `migrations/` brings in
the instruction about rollback plans, and a comment edit does not. It works the same way on any
text kept in git, such as configuration, infrastructure or documentation.

## Quick start

From a checkout of this repository, with Python 3.9 or later and nothing to install:

```sh
python3 -m trigger_based_context_injection check --instructions examples/instructions --diff examples/diffs/data.diff
```

```text
data/destructive-sql: Dropping data needs a rollback plan
  migrations/0007_drop_drafts.sql:1  (glob **/*.sql, added line matches (?i)\bdrop\s+(table|column)\b)
      ALTER TABLE notes DROP COLUMN draft;

data/migration-review: Migrations need a second reviewer
  migrations/0006_tags.sql  (glob migrations/**)
  migrations/0007_drop_drafts.sql  (glob migrations/**)

review/describe-the-change: Say what the change is for
  always applies
```

Add `--body` to include each instruction's text, ready to put in a prompt.

## An instruction

An instruction is a markdown file. This is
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

`match` and `skip` are examples that must and must not trigger, and `lint` checks them.

## Limits

- It is text matching, one line at a time. It can return an irrelevant instruction or miss a
  relevant one.
- This tool needs a diff. It triggers nothing from a question or a plan, and its Claude Code
  hook speaks after an edit, not before.
- Someone has to write the triggers and keep them current.
- We have not measured whether it makes an assistant follow the instructions more often.

## Use it on your project

Put instructions in `.instructions/`, [install the command](docs/guide.md#install), then run
this from your project's root:

```sh
git diff HEAD | trigger-based-context-injection check --body
```

The [guide](docs/guide.md) covers triggers, the linter and AI tool hooks. See also the
[specification](docs/spec.md), [contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).
