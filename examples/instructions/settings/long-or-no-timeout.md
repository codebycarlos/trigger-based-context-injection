---
description: Give every wait a sensible time limit
paths:
  - '**/.env*'
  - '**/{settings,config}*.{py,json,yaml,yml,toml,ini}'
added:
  - '(?i)^\s*(export\s+)?["'']?\w*timeout\w*["'']?\s*[:=]\s*["'']?(0|-1|none|null|\d{6,})["'']?\s*,?\s*(#.*)?$'
match:
  - '.env: REQUEST_TIMEOUT=600000'
  - 'app/settings.py: TIMEOUT = None'
skip:
  - '.env: REQUEST_TIMEOUT=30'
  - 'app/settings.py: TIMEOUT = 0.5'
---
A very long or missing time limit can leave people waiting and tie up the app. Ask what the longest
normal wait is and set the limit a little above it. Check the unit, and what 0 or None means here.
