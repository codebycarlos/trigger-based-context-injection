# Related tools

| Tool | What its pages say |
|---|---|
| [Continue rules](https://docs.continue.dev/customize/deep-dives/rules) | Markdown rules with `globs` and a content `regex`, applied to files provided as context |
| [Hookify](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/hookify) | Markdown rules with regexes on commands, prompts, file paths and new text, run as Claude Code works; a rule can warn or block |
| [Danger JS](https://danger.systems/js/) | Checks written in JavaScript or TypeScript that can read a pull request's changed files and their diffs |
| [Semgrep](https://docs.semgrep.dev/writing-rules/testing-rules) | Code analysis rules, tested against annotated matching and non-matching code |
| [pre-commit](https://pre-commit.com/) | `check-hooks-apply` and `check-useless-excludes` catch dead triggers |
| [Claude Code](https://code.claude.com/docs/en/memory), [Cursor](https://cursor.com/docs/context/rules), [Copilot](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions) | Instruction files scoped by path |

Matching by path and content is not new, and we do not claim it. What this project puts
together is a model-free answer for a diff, the reason each instruction matched, and a linter for
weak triggers. We have not shown that no other tool does the same.
