---
description: Has a pattern no example exercises
added:
  - '\beval\('
  - '\bexecfile\('
match:
  - 'a.py: eval(x)'
  - 'b.py: eval(y)'
skip:
  - 'a.py: evaluate(x)'
---
Too narrow.
