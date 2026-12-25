---
description: Do not ask npm for whatever version is newest
paths:
  - '**/package.json'
added:
  - '"[^"]+"\s*:\s*"(latest|\*)"'
match:
  - 'package.json:     "lodash": "latest",'
  - 'web/package.json:     "vite": "*"'
skip:
  - 'package.json:     "lodash": "^4.17.21",'
  - 'package.json:     "build": "tsc -p *.json",'
---
Name a version range, such as `^4.17.21`. With `latest` or `*`, a fresh install without a lock file
can bring in a new major version that breaks the project.
