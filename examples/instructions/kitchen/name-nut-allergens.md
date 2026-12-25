---
description: A recipe that gains nuts needs an allergen note
paths:
  - 'recipes/**/*.{md,txt}'
added:
  - '(?i)(?<!pine )\b((wal|hazel|pea)?nuts?|(almond|cashew|pecan|pistachio|macadamia)s?|marzipan|praline|frangipane)\b'
match:
  - 'recipes/brownies.md: 100g chopped walnuts'
  - 'recipes/sauces/satay.txt: 3 tbsp peanut butter'
skip:
  - 'recipes/custard.md: a pinch of nutmeg'
  - 'recipes/soup.md: 1 butternut squash'
---
Check that the recipe has an allergen note naming each nut it now uses. Name peanuts separately from tree nuts such as almonds or walnuts.
