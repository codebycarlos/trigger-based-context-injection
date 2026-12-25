---
description: Do not swallow an error
paths:
  - '**/*.{js,jsx,ts,tsx}'
added:
  - '\bcatch\s*(\([^()]*\))?\s*\{\s*\}'
  - '\.catch\(\s*(\(\s*\w*\s*\)|\w+)\s*=>\s*\{\s*\}\s*\)'
match:
  - 'web/save.js: try { save(draft) } catch (e) {}'
  - 'src/api.ts:   sendReport().catch(() => {})'
skip:
  - 'web/save.js: } catch (e) { showError(e) }'
  - 'src/api.ts:   sendReport().catch(showError)'
---
Handle the error, pass it on, or add a comment saying why it is safe to ignore.
