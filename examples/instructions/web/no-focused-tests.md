---
description: Do not commit a focused test
paths:
  - '**/*.test.{js,ts}'
added:
  - '\b(describe|it|test)\.only\('
match:
  - 'web/list.test.ts: it.only(''adds'', () => {'
  - 'a.test.js: describe.only(''list'', () => {'
skip:
  - 'web/list.test.ts: it(''adds'', () => {'
---
A focused test silently skips the rest of the file.
