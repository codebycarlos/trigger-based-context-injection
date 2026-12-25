# Trigger-based context injection

**Give an AI model only the instructions that fit the change you made.**

Give a model all your instructions at once and it can miss the one your change needs. Here you write
each instruction once and say when it applies. Ordinary code, not the model, checks your changes
and picks the ones that fit. That is trigger-based context injection.

For example, you want a rollback plan (a plan to undo it) whenever someone drops a database
column. You write that instruction once, with the words to look for, such as `DROP COLUMN`. When a
change to a `.sql` file adds those words, the instruction is picked. When a change adds no such
words, for example a typo fixed on another line, it is left out.

This repository explains the idea and has a small command-line tool that does it for one case:
changes to text files kept in git. It does not call a model and does not plug into chat apps.

![A change that drops a database column triggers three of five instructions, and only those three reach the model](docs/images/how-it-works.svg)

## How you would use it

The command is the engine. Something else usually runs it for you:

| Where | What happens |
|---|---|
| Your own script, skill or plugin | Runs `check --body` and puts the output in the prompt |
| An assistant's hook | Adds the matching instructions while the assistant works |
| A Git pre-commit hook | Stops a commit when an instruction has a mistake, and shows what matched |
| A CI job | Lists what matched on each pull request |

It works with any assistant or model that reads text. The only ready-made AI integration so far
is for [Claude Code](integrations/claude-code/). The [pre-commit hook](integrations/pre-commit/)
and [CI example](integrations/ci/) involve no AI.

## Use cases

Code review is the most common one:

- A database change adds `DROP COLUMN`: ask for a way to restore it.
- A test loses an assertion: ask why.
- A line builds a shell command from input: say how to do it safely.

It works for other text you keep in git too:

- A settings file turns debug mode on.
- A recipe adds nuts: name the allergen.
- A price list changes: say whether VAT is included.

The [example instructions](examples/instructions/) cover these and more.

## Why not your assistant's own rule files?

Often you should. Claude Code, Cursor and Copilot can all load rules by file path. Use this when a
path is too broad: it checks the lines that changed, shows why each instruction was picked, and
runs in CI.

## Try it

You need git and Python 3.9 or later, with nothing to install:

```sh
git clone https://github.com/codebycarlos/trigger-based-context-injection.git
cd trigger-based-context-injection
python3 -m trigger_based_context_injection check --instructions examples/instructions --diff examples/diffs/data.diff
```

This only prints text. It contacts no AI and changes no files.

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

Each entry shows the file, the pattern for file paths (a "glob") and the line that triggered it.
Add `--body` to get each instruction's text, ready to put in a prompt.

## Write an instruction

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

- `paths`: which files it is about.
- `added`: patterns that an added line must match.
- `match` and `skip`: examples that must and must not trigger. Write at least two `match` and one
  `skip`, and `lint` checks them.
- The text underneath is what the model reads.

For an instruction that applies to every change, use `always: true` instead of triggers.

## Use it on your project

[Install the command](docs/guide.md#install). Then, in a git repository with at least one commit:

```sh
mkdir .instructions
cp /path/to/trigger-based-context-injection/examples/instructions/data/destructive-sql.md .instructions/
echo 'DROP TABLE drafts;' > cleanup.sql
git add -N cleanup.sql
git diff HEAD | trigger-based-context-injection check --body
```

You see the instruction and its text. To remove the trial file:

```sh
git rm --cached cleanup.sql && rm cleanup.sql
```

## Limits

- It is text matching, one line at a time. It can pick an instruction that does not matter or miss
  one that does.
- It needs a change. A question or a plan triggers nothing.
- Someone has to write the instructions and keep them current.
- We have not measured whether it makes a model follow the instructions more often.

## Guide, spec and contributing

The [guide](docs/guide.md) covers commands, triggers and the linter. See also
[related tools](docs/spec.md#what-already-exists), the [specification](docs/spec.md),
[contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).
