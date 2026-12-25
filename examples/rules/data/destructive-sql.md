---
description: Dropping data needs a rollback plan
paths:
  - '**/*.sql'
added:
  - '(?i)\bdrop\s+(table|column)\b'
match:
  - 'migrations/1.sql: DROP TABLE drafts;'
  - 'db/x.sql: alter table t drop column c;'
skip:
  - 'db/x.sql: CREATE TABLE drafts (id int);'
---
Write down how to restore what is dropped.
