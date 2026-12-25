---
description: Check a changed price or date everywhere it appears
paths:
  - '**/*.md'
added:
  - '[£€]\s?\d|\$\d{2}'
  - '\b\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December)\b'
removed:
  - '[£€]\s?\d|\$\d{2}'
  - '\b\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December)\b'
match:
  - 'README.md: Tickets cost £12 each.'
  - 'docs/party.md: We meet on 14 March at 7pm.'
  - 'README.md: -Membership is £5 a month.'
  - 'docs/party.md: -Reply by 1 March.'
skip:
  - 'README.md: Bring 2 friends and a coat.'
  - 'docs/party.md: We may move the party indoors.'
---
Search the other documents for the old value and update every copy. Check that the new value is
correct, and that any total, deadline or day of the week that depends on it still agrees.
