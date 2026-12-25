---
description: Pin Python packages to an exact version
paths:
  - '**/requirements*.txt'
added:
  - '^[A-Za-z0-9][A-Za-z0-9._-]*(\[[^\]]*\])?\s*($|[<>~;#])'
match:
  - 'requirements.txt: requests'
  - 'api/requirements-dev.txt: pytest>=8.0'
skip:
  - 'requirements.txt: requests==2.32.3'
  - 'requirements.txt: -r requirements-base.txt'
---
Give the exact version with `==`, so that everyone installs the same one. If a range is deliberate,
say why in the change description.
