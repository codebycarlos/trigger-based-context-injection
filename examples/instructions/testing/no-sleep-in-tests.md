---
description: Wait for the thing, not for a length of time
paths:
  - '**/*.{test,spec}.{js,ts,jsx,tsx}'
  - '**/test_*.py'
added:
  - '\.waitForTimeout\(|\bnew Promise\b.*\bsetTimeout\('
  - '\b(time|asyncio)\.sleep\((?!0\))'
match:
  - 'e2e/checkout.spec.ts: await page.waitForTimeout(2000)'
  - 'tests/test_email.py: time.sleep(5)'
skip:
  - 'e2e/checkout.spec.ts: await expect(page.getByText(''Paid'')).toBeVisible()'
  - 'tests/test_email.py: await asyncio.sleep(0)'
---
A fixed sleep is too short on a slow day and wasted time on a fast one. Wait for the result you
expect, with a time limit, or use a fake clock.
