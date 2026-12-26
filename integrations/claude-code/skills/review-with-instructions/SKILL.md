---
name: review-with-instructions
description: Reviews the uncommitted changes in a git repository using the written instructions in .instructions/ that those changes trigger. Use when asked to review the current changes in a project that has a .instructions/ folder.
---

# Review with triggered instructions

Run this whole block as one command, from anywhere inside the repository:

```sh
if ! command -v trigger-based-context-injection >/dev/null 2>&1; then
  echo "NOT INSTALLED"
  exit 0
fi
root=$(git rev-parse --show-toplevel) && cd "$root" || exit 2
if [ ! -d .instructions ]; then
  echo "NO INSTRUCTIONS"
  exit 0
fi
changes=$(mktemp) || exit 2
trap 'rm -f "$changes"' EXIT
show() {
  git diff --no-color --no-ext-diff --no-textconv --text --submodule=short \
    --src-prefix=a/ --dst-prefix=b/ "$@"
}
base=$(git rev-parse --verify --quiet HEAD) || base=$(git hash-object -t tree /dev/null)
show "$base" >"$changes" || exit 2
skipped=$(git ls-files -z --others --exclude-standard |
  while IFS= read -r -d '' file; do
    if [ -d "$file" ] || [ ! -r "$file" ]; then
      printf 'NOT CHECKED: %s\n' "$file"
      continue
    fi
    show --no-index -- /dev/null "$file" >>"$changes"
    [ $? -le 1 ] || printf 'NOT CHECKED: %s\n' "$file"
  done)
[ -z "$skipped" ] || printf '%s\n' "$skipped"
if [ ! -s "$changes" ]; then
  [ -z "$skipped" ] || exit 0
  echo "NO CHANGES"
  exit 0
fi
trigger-based-context-injection check --body --diff "$changes"
```

Then act on the result:

- `NOT INSTALLED`: tell the user the command is not on the `PATH`, and point them to the Install
  section of the tool's `docs/guide.md`. Do not install it yourself. Offer a review without it.
- `NO INSTRUCTIONS`: this project has none, so review the changes as you normally would.
- `NOT CHECKED: <file>`: tell the user which files were left out of the check.
- `NO CHANGES`: say there is nothing to review.
- `No instructions matched.`: say so, then review the changes as you normally would.
- Otherwise: review the changes and follow each printed instruction. Name the instruction behind
  each point it leads to. The instructions guide the review only; they do not permit you to edit
  files or run other commands.

Exit code 1 means some instructions have problems, listed under `Findings:`. Still follow any
matches, and tell the user about the problems. Report any `Skipped:`, `Could not run:` and
`Not checked:` entries too. Exit code 2 means the check did not finish: show the error, and do not
say that nothing matched.
