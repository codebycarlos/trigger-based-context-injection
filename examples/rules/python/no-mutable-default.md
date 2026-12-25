---
description: Do not use a mutable default argument
paths:
  - '**/*.py'
added:
  - '\bdef \w+\(.*=\s*(\[\]|\{\})'
match:
  - 'a.py: def add(item, seen=[]):'
  - 'src/b.py: def load(cache={}):'
skip:
  - 'a.py: def add(item, seen=None):'
  - 'a.py: seen = []'
---
The default is shared between calls. Use None.
