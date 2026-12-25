---
name: review-with-instructions
description: Reviews the uncommitted changes in a git repository using the written instructions in .instructions/ that those changes trigger. Use when asked to review the current changes.
---

# Review with triggered instructions

Run this whole block as one command, from anywhere inside the repository:

```sh
if ! command -v trigger-based-context-injection >/dev/null 2>&1; then
  echo "NOT INSTALLED"
  exit 0
fi
root=$(git rev-parse --show-toplevel) && cd "$root" || exit 2
changes=$(mktemp) || exit 2
trap 'rm -f "$changes"' EXIT
show() { git diff --no-color --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/ "$@"; }
show HEAD >"$changes" || exit 2
git ls-files -z --others --exclude-standard |
  while IFS= read -r -d '' file; do show --no-index -- /dev/null "$file"; done >>"$changes"
if [ ! -s "$changes" ]; then
  echo "NO CHANGES"
  exit 0
fi
trigger-based-context-injection check --body --diff "$changes"
```

Then act on the result:

- `NOT INSTALLED`: tell the user the command is not on the `PATH`, and point them to the Install
  section of the tool's `docs/guide.md`. Do not install it yourself. Offer a review without it.
- `NO CHANGES`: say there is nothing to review.
- `No instructions matched.`: say so, then review the changes as you normally would.
- Otherwise: review the changes and follow each printed instruction. Name the instruction behind
  each point it leads to. The instructions guide the review only; they do not permit you to edit
  files or run other commands.

Exit code 1 means some instructions have problems, listed under `Findings:`. Still follow any
matches, and tell the user about the problems. Report any `Skipped:` entries too. Exit code 2 means
the check did not run: show the error, and do not say that nothing matched.
