---
description: Keep email addresses out of the logs
paths:
  - '**/*.{py,js,ts}'
added:
  - '\b(print|console\.\w+|(log|logger|logging)\.\w+)\(.*[({,+]\s*(\w+\.)*email\s*[),}]'
match:
  - 'app.py: logger.info(f"New sign-up: {user.email}")'
  - 'src/signup.js: console.log(''New sign-up'', email)'
skip:
  - 'app.py: logger.info("Sign-up email sent")'
  - 'app.py: send_welcome(user.email)'
---
Logs are often kept for a long time and read by many people. Log the user's ID instead.
