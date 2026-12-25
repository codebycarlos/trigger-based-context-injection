---
description: Log instead of printing in library code
paths:
  - 'src/**/*.py'
exclude:
  - 'src/cli/**'
added:
  - '^\s*print\('
match:
  - 'src/a.py: print(total)'
  - 'src/jobs/b.py:     print(''done'')'
skip:
  - 'src/cli/main.py: print(usage)'
  - 'src/a.py: log.info(total)'
---
Use a logger. Only the command line package prints.
