<h1 align="center">
  <img src="docs/images/readme/icon.svg" width="56" alt=""><br>
  Trigger-based context injection
</h1>

<p align="center">
  Give an AI model only the instructions that matter for the change in front of it.<br>
  You say when each one applies. Ordinary code checks your diff and picks them, not the model.
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#with-the-command-alone">Command alone</a> ·
  <a href="#with-your-ai-tool">With your AI tool</a> ·
  <a href="examples/instructions/">Examples</a> ·
  <a href="#limits">Limits</a> ·
  <a href="#docs">Docs</a>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/hero-dark.png">
  <img src="docs/images/readme/hero-light.png" width="880" alt="A change drops a database column. Code checks five triggers, picks two, and the model reads only those two instructions.">
</picture>
</p>

## Install

You need git and Python 3.9 or later.

```sh
pip install git+https://github.com/codebycarlos/trigger-based-context-injection.git@v0.3.0
```

If `pip` refuses, [use a virtual environment](docs/guide.md#install). Then try it in a git repo that has at least one commit:

```sh
mkdir .instructions
curl -o .instructions/destructive-sql.md https://raw.githubusercontent.com/codebycarlos/trigger-based-context-injection/v0.3.0/examples/instructions/data/destructive-sql.md
echo 'DROP TABLE drafts;' > cleanup.sql
git add -N cleanup.sql
git diff HEAD | trigger-based-context-injection check --body
```

It prints the instruction, why it was picked and its text.

<details>
<summary>Remove the trial files</summary>

```sh
git rm --cached cleanup.sql && rm cleanup.sql .instructions/destructive-sql.md && rmdir .instructions
```

</details>

## With the command alone

The command reads a diff and prints text. It never contacts an AI, so any tool that reads text can use the result. The blue pictures need nothing else.

### Your instructions file keeps growing, and the model reads all of it

Files like `AGENTS.md` and `CLAUDE.md` are usually read in full on every task. You usually pay for all that text, and the one line you need can get lost in it.

Here, each instruction is a small markdown file in `.instructions/` that [says when it applies](docs/guide.md#how-triggers-work). If one applies to every change, give it `always: true`.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/split-dark.png">
  <img src="docs/images/readme/split-light.png" width="880" alt="An instruction file. The top says when it applies, examples in the middle test that, and the text at the bottom is what the model reads.">
</picture>
</p>

Copy [this one](examples/instructions/data/destructive-sql.md) or start from the [other examples](examples/instructions/).

### The same file needs different instructions for different edits

Claude Code, Cursor and Copilot can already load instructions by file path. If that is enough for you, use it.

This also looks at the lines you [added or removed](docs/guide.md#how-triggers-work). It can notice what is missing too, such as [code that changed without a test](docs/guide.md#how-triggers-work).

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/lines-dark.png">
  <img src="docs/images/readme/lines-light.png" width="880" alt="Two edits to the same test file. Adding a sleep picks one instruction, and removing an assertion picks a different one.">
</picture>
</p>

You can keep the path rules you have. It [reads all three formats](docs/spec.md#importing-path-only-instruction-formats), by path only.

### You can't tell why an instruction was used, or why it wasn't

`check` names the file, the line and the pattern behind each match. `explain` shows the first condition that failed.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/why-dark.png">
  <img src="docs/images/readme/why-light.png" width="880" alt="The check command showing the line that triggered an instruction, above the explain command showing that no added line matched another one.">
</picture>
</p>

### A trigger is wrong, and nothing tells you

[`lint`](docs/guide.md#the-linter) tests each trigger against the examples you wrote beside it. It also reports triggers that would match almost anything.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/lint-dark.png">
  <img src="docs/images/readme/lint-light.png" width="880" alt="The lint command listing five weak instructions, including a pattern that matches 87% of ordinary code lines and a misspelt key.">
</picture>
</p>

## With your AI tool

| Where | What you get |
|---|---|
| Any tool that reads text | The output of `check --body`, or [JSON](docs/spec.md#output) with `--format json` |
| [Claude Code plugin](integrations/claude-code/) | Matching instructions as it edits, and a review you can ask for |
| [Git pre-commit hook](integrations/pre-commit/pre-commit) | The matches for each commit. It blocks the commit if an instruction has a mistake |
| [GitHub Actions example](integrations/ci/github-actions.yml) | The matches for each pull request, in the job summary |

So far, the plugin is the only ready-made AI integration, and it is what the amber pictures show. Neither the hook nor the workflow calls an AI. They print the matches for people to read.

### The AI should know while it edits, not afterwards

After each file edit, the plugin compares the file with your last commit and [gives Claude the instructions that match](integrations/claude-code/README.md#while-it-edits). It never blocks an edit.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/editing-dark.png">
  <img src="docs/images/readme/editing-light.png" width="880" alt="Claude adds a subprocess call, and is given the instruction to pass its arguments as a list.">
</picture>
</p>

### You want a review that follows your own instructions

Ask Claude to "review my current changes". The [review skill](integrations/claude-code/skills/review-with-instructions/SKILL.md) runs the check first, then asks Claude to name the instruction behind each point.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/review-dark.png">
  <img src="docs/images/readme/review-light.png" width="880" alt="A made-up review with two points, each naming the instruction it came from.">
</picture>
</p>

### Add the plugin

[Install the command](#install) first, then run these in Claude Code:

```text
/plugin marketplace add codebycarlos/trigger-based-context-injection
/plugin install trigger-based-context-injection@trigger-based-context-injection
```

It uses the instructions in your project's `.instructions/` folder. Claude reads their text, so only use it in projects you trust.

## Limits

- It matches text and doesn't understand code, so it can pick the wrong instruction or miss one.
- It needs a change to look at. Asking a question won't trigger anything.
- Someone has to write the instructions and keep them up to date.
- Nobody has measured yet whether it makes a model follow instructions better.

## Docs

[Guide](docs/guide.md) · [Specification](docs/spec.md) · [Related tools](docs/spec.md#what-already-exists) · [Contributing](CONTRIBUTING.md)

Before 1.0, a new minor version may change how things behave. [Releases](https://github.com/codebycarlos/trigger-based-context-injection/releases) lists them.

<details>
<summary>Work on the code</summary>

It uses the Python standard library only. From a checkout, run the tests with:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```

</details>

## Licence

[MIT](LICENSE).

This is an independent project, not made or endorsed by the companies behind the tools it names.
