# Trigger-based context injection

**This is a technique for giving an AI model only the instructions that matter for the change you
just made.** The technique is the main thing here, and you can build it into your own tools. The
command in this repo is one small example of it.

It works like this:

1. You write each instruction once and say when it applies. That condition is the "trigger".
2. Something changes, for example you edit a file.
3. Regular code (not the model) checks the change against every trigger.
4. Only the instructions whose triggers match get added to what the model reads (its "context").

Why bother? If you hand a model all of your instructions at once, it can miss the one your change
actually needs.

Say you want a rollback plan (how to undo it) any time someone drops a database column. You write
that instruction once, along with the words to look out for, e.g. `DROP COLUMN`. A change to a `.sql`
file adds those words, so the instruction gets picked. A change that doesn't add them, like fixing a
typo on another line, leaves it out.

This repo explains the technique and comes with a small command-line tool that does it for one case:
changes to text files you keep in git. It doesn't call a model and it doesn't plug into chat apps.

![A change that drops a database column triggers three of five instructions, and only those three reach the model](docs/images/how-it-works.svg)

## How you would use it

You can run the command by hand, but normally something else runs it for you:

| Where | What happens |
|---|---|
| Your own script, skill or plugin | Runs `check --body` and pops the output into the prompt |
| An assistant's hook (a script it runs at set moments) | Adds the instructions that match while the assistant is working |
| A Git pre-commit hook | Stops the commit if one of your instructions has a mistake in it, and shows what matched |
| A CI job (checks that run on your server) | Lists what matched on each pull request |

Any assistant or model that can read text will work with it. The only AI integration that's ready to
use so far is the one for [Claude Code](integrations/claude-code/). There's also a
[pre-commit hook](integrations/pre-commit/) and a [CI example](integrations/ci/), no AI involved in
either.

## Use cases

Code review is the most common one:

- A database change adds `DROP COLUMN` -> ask how it would be restored.
- A test loses an assertion -> ask why.
- A line builds a shell command from input -> explain how to do it safely.

It also works for other text you keep in git:

- A settings file turns debug mode on.
- A recipe adds nuts -> name the allergen.
- A price list changes -> say whether VAT is included.

These are all in the [example instructions](examples/instructions/), along with a few more.

## Why not your assistant's own rule files?

Often you should use those. Claude Code, Cursor and Copilot can all load rules by file path. This is
for when a file path is too broad. It checks the lines that actually changed, shows you why each instruction
was picked, and runs in CI.

## Try it

You'll need git and Python 3.9 or later. There's nothing to install:

```sh
git clone https://github.com/codebycarlos/trigger-based-context-injection.git
cd trigger-based-context-injection
python3 -m trigger_based_context_injection check --instructions examples/instructions --diff examples/diffs/data.diff
```

A `.diff` file is a saved list of changes. All this does is print text. It doesn't contact any AI or change any files.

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

For each instruction you can see the file, the file path pattern (a "glob") and the line that
triggered it. Add `--body` if you also want the text of each instruction, ready to
paste into a prompt.

## Write an instruction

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

## Use it on your project

[Install the command](docs/guide.md#install). Then, from a git repo that has at least one commit:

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

## Limits

- It's only matching text, one line at a time. It can pick an instruction that doesn't matter, or miss
  one that does.
- There has to be a change. Asking a question or writing a plan won't trigger anything.
- Someone has to write the instructions and keep them up to date.
- Whether it makes a model follow the instructions more often hasn't been measured.

## Guide, spec and contributing

The [guide](docs/guide.md) goes through the commands, triggers and the linter. There's also a list of
[related tools](docs/spec.md#what-already-exists), the [specification](docs/spec.md), how to go about
[contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).
