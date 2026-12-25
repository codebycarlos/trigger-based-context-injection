---
description: Migrations need a second reviewer
paths:
  - 'migrations/**'
match:
  - 'migrations/0001_init.sql'
  - 'migrations/old/0002_add.sql'
skip:
  - 'src/migrations.py'
---
Ask for a second review before merging a migration.
