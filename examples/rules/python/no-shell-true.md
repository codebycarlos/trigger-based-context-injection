---
description: Pass subprocess arguments as a list
paths:
  - 'src/**/*.py'
exclude:
  - 'src/vendor/**'
added:
  - '\bsubprocess\.\w+\(.*shell=True'
unless:
  - '# shell-ok'
match:
  - 'src/a.py: subprocess.run(cmd, shell=True)'
  - 'src/jobs/b.py: subprocess.call(x, shell=True)'
skip:
  - 'src/a.py: subprocess.run(["ls"])'
  - 'src/vendor/c.py: subprocess.run(cmd, shell=True)'
  - 'src/a.py: subprocess.run(cmd, shell=True)  # shell-ok'
---
Pass arguments as a list so that no shell parses them.
