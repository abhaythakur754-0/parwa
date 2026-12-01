import { expect, test } from '@playwright/test';

test('real Chromium browser reaches the test backend through the Next.js API proxy', async ({ page }) => {
  await page.goto('/');

  const result = await page.evaluate(async () => {
    const response = await fetch('/api/health', { cache: 'no-store' });
    return {
      httpStatus: response.status,
      body: await response.json(),
    };
  });

  expect(result.httpStatus, 'The browser request must reach the backend health endpoint').toBe(200);
  expect(result.body.version, 'The response must come from this workflow\'s isolated test backend').toBe('browser-e2e-test');
  expect(result.body.status).toEqual(expect.any(String));
  expect(result.body.timestamp).toEqual(expect.any(String));
  expect(result.body.subsystems).toEqual(expect.any(Object));
});
