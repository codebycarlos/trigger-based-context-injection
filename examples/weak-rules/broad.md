---
description: Matches almost every line
added:
  - '\w'
match:
  - 'a.py: x = 1'
  - 'b.py: return x'
skip:
  - 'a.py: ()'
---
Too broad.
