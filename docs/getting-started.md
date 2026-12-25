# Getting started

How to write your first instruction and try it on your own project.

## Write an instruction

Each instruction is a markdown file. For example, this is
[`destructive-sql.md`](../examples/instructions/data/destructive-sql.md):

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

## Use it on your project

[Install the command](guide.md#install). Then, from a git repo that has at least one commit:

```sh
mkdir .instructions
cp /path/to/trigger-based-context-injection/examples/instructions/data/destructive-sql.md .instructions/
echo 'DROP TABLE drafts;' > cleanup.sql
git add -N cleanup.sql
git diff HEAD | trigger-based-context-injection check --body
```

You should see the instruction and its text. To get rid of the trial file afterwards:

```sh
git rm --cached cleanup.sql && rm cleanup.sql
```
