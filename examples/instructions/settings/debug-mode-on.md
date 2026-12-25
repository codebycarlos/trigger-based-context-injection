---
description: Check that debug mode is not switched on for real users
paths:
  - '**/.env*'
  - '**/{settings,config}*.{py,json,yaml,yml,toml,ini}'
added:
  - '(?i)^\s*(export\s+)?["'']?(\w+_)?debug(_?mode)?["'']?\s*[:=]\s*["'']?(true|yes|on|1)\b'
match:
  - '.env: DEBUG=true'
  - 'app/settings.py: DEBUG = True'
skip:
  - '.env: DEBUG=false'
  - 'app/settings.py: # DEBUG = True'
---
Debug mode can show error details and private values to anyone using the app. Ask whether this
file is used in production. If it is, switch debug mode off. If it is only for local work, say so.
