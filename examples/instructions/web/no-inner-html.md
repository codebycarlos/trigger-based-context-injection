---
description: Do not assign innerHTML
paths:
  - 'web/**/*.{js,ts}'
added:
  - '\.innerHTML\s*='
match:
  - 'web/app.js: el.innerHTML = name'
  - 'web/src/list.ts: row.innerHTML=html'
skip:
  - 'web/app.js: el.textContent = name'
  - 'web/app.js: if (el.innerHTML !== cached) return'
---
Use textContent, or build the nodes.
