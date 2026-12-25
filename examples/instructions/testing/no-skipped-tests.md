---
description: Say why a test is skipped
paths:
  - '**/*.{test,spec}.{js,ts,jsx,tsx}'
  - '**/test_*.py'
added:
  - '(\b(describe|it|test)\.skip|^\s*x(it|describe))\(\s*[''"`]'
  - '@(pytest\.mark|unittest)\.skip\b|\bpytest\.skip\('
match:
  - 'src/basket.test.ts: it.skip(''adds the delivery fee'', () => {'
  - 'tests/test_basket.py: @pytest.mark.skip'
skip:
  - 'src/basket.test.ts: it(''adds the delivery fee'', () => {'
  - 'tests/test_basket.py: @pytest.mark.skipif(sys.platform == ''win32'', reason=''POSIX only'')'
---
A skipped test checks nothing, and is easy to forget. Fix it or delete it. If it has to stay
skipped for now, write down why, and what needs to happen before it runs again.
