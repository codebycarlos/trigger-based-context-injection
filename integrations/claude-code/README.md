# Claude Code

This folder holds everything specific to Claude Code. The rest of the project works with any
assistant.

First [install the command](../../docs/guide.md#install) and put your instructions in
`.instructions/` in your project.

## Ask for a review

Copy [`skills/review-with-instructions/`](skills/review-with-instructions/) into your project's
`.claude/skills/`. Start Claude Code with the command on your `PATH`, then ask it to "review my
current changes".

## Add instructions while it edits

The hook runs after each file edit, not before. It compares that file with the last commit and
adds the triggered instructions to what Claude reads. Merge
[`settings.example.json`](settings.example.json) into your project's `.claude/settings.json` and
put your checkout's path in it.

When Claude adds a `shell=True` line to `src/run.py`, the hook hands it this:

```text
Written instructions that apply to the changes in src/run.py:

## no-shell-true: Pass subprocess arguments as a list
Triggered at line 2.
Never build a shell string from input. Pass the arguments as a list.
```

- It sees edits made with the Edit, Write and NotebookEdit tools, not files changed by shell
  commands.
- It adds an instruction again on each matching edit.
- It truncates what it adds at 8,000 characters.
