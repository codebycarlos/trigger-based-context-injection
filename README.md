# Trigger-based context injection

A command-line tool that picks which of your written rules apply to a code change, so an AI
reviewer or coding assistant gets those rules and not your whole rulebook.

## Why

A long rules file is read in full on every task. It costs more, and the one rule your change needs
can get lost among the rest.

Here, each rule is its own file and says when it applies. Ordinary code, not a model, checks your
change against every rule.

## An example

This rule applies when a `.sql` file gains a line that drops a table or column:

```markdown
---
description: Dropping data needs a rollback plan
paths:
  - '**/*.sql'
added:
  - '(?i)\bdrop\s+(table|column)\b'
---
Write down how to restore what is dropped.
```

Add `DROP TABLE drafts;` to `cleanup.sql` and the tool prints:

```text
destructive-sql: Dropping data needs a rollback plan
  cleanup.sql:1  (glob **/*.sql, added line matches (?i)\bdrop\s+(table|column)\b)
      DROP TABLE drafts;

    Write down how to restore what is dropped.
```

Fix a typo somewhere else and this rule stays out.

## Isn't this what `CLAUDE.md` or `AGENTS.md` do?

Those files are usually read in full every time. Claude Code, Cursor and Copilot can also load
rules by file path, and if that is enough for you, use it. This tool also looks at the changed
lines, so two edits to the same file can get different rules.

## Try it

You need git and Python 3.9 or later.

```sh
pip install git+https://github.com/codebycarlos/trigger-based-context-injection.git@v0.2.0
```

If `pip` refuses, [use a virtual environment](docs/guide.md#install).

Then, in a git repo with at least one commit:

```sh
mkdir -p .instructions
curl -o .instructions/destructive-sql.md https://raw.githubusercontent.com/codebycarlos/trigger-based-context-injection/v0.2.0/examples/instructions/data/destructive-sql.md
echo 'DROP TABLE drafts;' > cleanup.sql
git add -N cleanup.sql
git diff HEAD | trigger-based-context-injection check --body
```

To remove the trial files:

```sh
git rm --cached cleanup.sql && rm cleanup.sql .instructions/destructive-sql.md && rmdir .instructions
```

## Use it in your workflow

The tool only prints text. It never calls an AI.

- [Claude Code plugin](integrations/claude-code/): gives Claude the matching rules as it edits, and
  adds a [review skill](integrations/claude-code/skills/review-with-instructions/SKILL.md).
- [Pre-commit hook](integrations/pre-commit/): runs on every commit.
- [CI example](integrations/ci/): runs on every pull request.
- Anything else that reads text can use the output.

![A change that drops a database column triggers three of five instructions, and only those three reach the model](docs/images/how-it-works.svg)

## Write your own rules

The tool calls rules "instructions". Put each one in a markdown file in `.instructions/`, like the
example above. The [guide](docs/guide.md) covers every trigger and command, including `lint`, which
checks your rules for mistakes. There are more [examples](examples/instructions/) to copy.

## Limits

- Triggers match file paths and the text of changed lines. They don't understand the code, so a rule
  can be picked wrongly or missed.
- It works from a change. Asking a question won't bring up a rule.
- Someone has to write the rules and keep them up to date.
- Nobody has measured yet whether it makes a model follow rules better.

## More

[Specification](docs/spec.md), [related tools](docs/spec.md#what-already-exists),
[contributing](CONTRIBUTING.md) and the [MIT licence](LICENSE).
