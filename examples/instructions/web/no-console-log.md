---
description: Take out console.log before you commit
paths:
  - '**/*.{js,jsx,ts,tsx}'
exclude:
  - 'scripts/**'
added:
  - '^\s*console\.log\('
match:
  - 'web/cart.js:   console.log(basket)'
  - 'src/Login.tsx: console.log(''here'', user)'
skip:
  - 'web/cart.js:   console.error(err)'
  - 'scripts/seed.js: console.log(''Seeded'')'
---
Remove debugging messages. They clutter the console and can show people's data.
