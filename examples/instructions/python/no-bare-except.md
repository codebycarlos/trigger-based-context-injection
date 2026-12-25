---
description: Name the exception you catch
paths:
  - '**/*.py'
added:
  - '^\s*except\s*:'
match:
  - 'a.py: except:'
  - 'src/b.py:     except :'
skip:
  - 'a.py: except ValueError:'
---
A bare except also catches KeyboardInterrupt.
