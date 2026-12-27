# Claude Code

This folder holds everything specific to Claude Code. The rest of the project works with any
assistant.

This folder is a plugin. It adds two things: instructions while Claude edits, and a review you can
ask for.

## Install

1. [Install the command](../../docs/guide.md#install) so it's on your `PATH`.
2. In Claude Code, run:

   ```text
   /plugin marketplace add codebycarlos/trigger-based-context-injection
   /plugin install trigger-based-context-injection@trigger-based-context-injection
   ```

3. Put your instructions in `.instructions/` in your project. In projects without that folder, the
   hook does nothing.

Instruction text from a project is shown to Claude, so only use it in projects you trust.

## Ask for a review

Ask Claude to "review my current changes".

## While it edits

The hook runs after each file edit, not before. It compares that file with the last commit and
adds the triggered instructions to what Claude reads.

When Claude adds a `shell=True` line to `src/run.py`, with the
[`no-shell-true` example](../../examples/instructions/python/no-shell-true.md) in `.instructions/`,
the hook hands it this:

```text
Written instructions that apply to the changes in src/run.py:
- no-shell-true: Pass subprocess arguments as a list (line 2)

## no-shell-true
Pass arguments as a list so that no shell parses them.
```

- It sees edits made with the Edit, Write and NotebookEdit tools, not files changed by shell
  commands.
- It adds an instruction again on each matching edit.
- It reads the names of your other changed files too, so `unless_changed` works. With an older
  installed command it only sees the edited file.
- It lists every match first, then as much instruction text as fits in about 8,000 characters,
  and names the files it left out.
- It runs the check in its own process when `python3` can import the package, and otherwise runs
  the command.
- If it fails, or an instruction is broken, it shows you a message.
