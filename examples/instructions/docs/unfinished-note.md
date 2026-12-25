---
description: Finish or explain a TODO left in a document
paths:
  - '**/*.md'
added:
  - '\b(TODO|TBC|FIXME)\b'
match:
  - 'README.md: TODO: explain how to reset your password.'
  - 'docs/party.md: The venue is TBC.'
skip:
  - 'README.md: Our to-do list app keeps your shopping in one place.'
  - 'docs/party.md: -TODO: book the venue.'
---
Readers cannot act on a note to yourself. Fill in the missing detail now. If you can't yet, say
what is missing, who will add it and by when.
