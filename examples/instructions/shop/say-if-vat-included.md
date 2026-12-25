---
description: A new price should say whether it includes VAT
paths:
  - 'menus/**/*.{md,txt}'
  - 'price-lists/**/*.{md,txt}'
added:
  - '£\s?\d'
  - '\b\d{1,2}p\b'
match:
  - 'menus/lunch.md: Leek and potato soup £5.50'
  - 'price-lists/bakery.txt: Bread roll 60p'
skip:
  - 'menus/lunch.md: Soup of the day, served with bread'
  - 'menus/lunch.md: -Cheese toastie £6.00'
---
Check that the reader can tell whether the new or changed price includes VAT. If the file does not say, ask. Do not guess.
