---
description: Check a button keeps its name
paths:
  - '**/*.{html,jsx,tsx,vue}'
removed:
  - '<button\b.*\saria-label='
match:
  - 'index.html: -<button aria-label="Close">×</button>'
  - 'src/Modal.tsx: -  <button onClick={close} aria-label="Close dialog">'
skip:
  - 'index.html: <button aria-label="Close">×</button>'
  - 'index.html: -<button type="submit">Send</button>'
---
A button that shows only an icon or a symbol needs a name that a screen reader can say. Check that this one still has visible text or an `aria-label`.
