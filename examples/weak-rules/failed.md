---
description: A skip example applies
added:
  - '\beval\('
match:
  - 'a.py: eval(x)'
  - 'b.py: eval(y)'
skip:
  - 'a.py: model.eval()'
---
Wrong.
