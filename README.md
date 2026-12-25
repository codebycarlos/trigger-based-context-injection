# Trigger-based context injection

Put the right notes in front of an AI assistant because of what changed, not because it
thought to look.

## The problem

Teams write down conventions and hard-won warnings for their AI tools. Getting them to the
model usually goes one of two ways:

- **Load everything.** It fills the context window with notes about code you are not touching,
  and the model can easily ignore the one it needed.
- **Fetch on demand.** The model decides what to read, or file paths decide. A model does not
  look up a warning it does not know it needs, and a path cannot tell a `DROP COLUMN` from a
  comment edit.

## The technique

Each note carries its own triggers: file paths, plus patterns for added or removed lines.
The tool reads a diff and returns only the notes it triggers, each with the reason. No model
is involved in choosing, so the same diff always gets the same notes.

```mermaid
flowchart LR
    diff["A diff<br/>adds DROP COLUMN<br/>in migrations/"] --> match{"Which triggers<br/>match?"}
    match -->|yes| a["destructive-sql"]
    match -->|yes| b["migration-review"]
    match -->|always| c["describe-the-change"]
    match -.->|no| d["no-print, no-inner-html<br/>and the other topics"]
    a --> context["Context:<br/>only these three"]
    b --> context
    c --> context
```

## Quick start

From a checkout of this repository, with Python 3.9 or later and nothing to install:

```sh
python3 -m trigger_based_context_injection check --rules examples/rules --diff examples/diffs/data.diff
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

Add `--body` to include each note's text, ready to put in a prompt.

## A topic

A note is called a topic (a "rule" on the command line). This is
[`destructive-sql.md`](examples/rules/data/destructive-sql.md):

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

- It is text matching, one line at a time. It can return an irrelevant note or miss a relevant
  one.
- It needs a diff. Nothing is triggered while you are only planning or asking questions, and
  the Claude Code hook speaks after an edit, not before.
- Someone has to write the triggers and keep them current.
- We have not measured whether it makes an assistant follow the notes more often.

## Use it on your project

Put topics in `.rules/`, [install the command](docs/guide.md#install), then run this from
your project's root:

```sh
git diff HEAD | trigger-based-context-injection check --body
```

The [guide](docs/guide.md) covers triggers, the linter and AI tool hooks. See also the
[specification](docs/spec.md), [contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).
