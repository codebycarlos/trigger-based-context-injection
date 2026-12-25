---
description: Say why an assertion was removed
paths:
  - 'tests/**/*.py'
removed:
  - '^\s*assert\b'
match:
  - 'tests/test_a.py: -    assert total == 3'
  - 'tests/unit/test_b.py: -assert ok'
skip:
  - 'tests/test_a.py:     assert total == 3'
  - 'src/a.py: -assert ok'
---
A removed assertion can hide a lost check.
