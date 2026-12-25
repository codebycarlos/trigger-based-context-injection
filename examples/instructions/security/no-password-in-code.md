---
description: Keep passwords out of the code
paths:
  - '**/*.{py,js,ts}'
added:
  - '(?i)password\s*[=:]\s*[''"][^''"]+[''"]'
match:
  - 'app.py: password = "your-password-here"'
  - 'src/db.js: const config = { password: ''changeme'' }'
skip:
  - 'app.py: password = os.environ["APP_PASSWORD"]'
  - 'app.py: if password == "":'
---
Read the password from an environment variable or a secrets manager. If a real one has already
been committed, change it, because deleting the line leaves it in the git history.
