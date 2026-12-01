import { expect, test } from '@playwright/test';

test('authenticated customer can load the integrations dashboard using the isolated backend', async ({ page, context }) => {
  const accessToken = process.env.E2E_ACCESS_TOKEN;
  const userJson = process.env.E2E_USER_JSON;
  expect(accessToken, 'The workflow must seed an authenticated test user').toBeTruthy();
  expect(userJson, 'The workflow must provide the seeded user profile').toBeTruthy();

  const user = JSON.parse(userJson as string);
  await context.addCookies([{
    name: 'parwa_at',
    value: accessToken as string,
    url: 'http://localhost:3000',
    httpOnly: true,
    sameSite: 'Lax',
  }]);
  await page.addInitScript((profile) => {
    window.localStorage.setItem('parwa_user', JSON.stringify(profile));
  }, user);

  const apiStatuses = new Map<string, number>();
  page.on('response', (response) => {
    const pathname = new URL(response.url()).pathname;
    if ([
      '/api/auth/me-proxy',
      '/api/superglue/systems/catalog',
      '/api/superglue/systems',
      '/api/integrations',
      '/api/integrations/analyze',
      '/api/integrations/analyze/stored',
    ].includes(pathname)) {
      apiStatuses.set(pathname, response.status());
    }
  });

  await page.goto('/dashboard/integrations');

  await expect(page.getByRole('heading', { name: 'Integrations', exact: true })).toBeVisible();
  await expect(page.getByText('Connect Your Apps')).toBeVisible();
  await expect(page.getByText('Powered by Superglue')).toBeVisible();
  await expect(page.getByRole('heading', { name: /All Integrations/ })).toBeVisible();
  await expect(page.getByText('Shopify').first()).toBeVisible();

  // This isolated workflow intentionally has no external CRM Analyser key.
  // The dashboard must report that honestly instead of displaying fake recommendations.
  await expect(page.getByText(/CRM Analyser unavailable/i).first()).toBeVisible({ timeout: 30000 });

  for (const pathname of [
    '/api/auth/me-proxy',
    '/api/superglue/systems/catalog',
    '/api/superglue/systems',
    '/api/integrations',
    '/api/integrations/analyze',
    '/api/integrations/analyze/stored',
  ]) {
    await expect.poll(() => apiStatuses.get(pathname), {
      message: pathname + ' must be served by the isolated test backend',
      timeout: 30000,
    }).toBe(200);
  }

  // The analysis endpoint persists its result. A second page load must display that saved result.
  await page.reload();
  await expect(page.getByText('Your Integration Recommendations')).toBeVisible({ timeout: 30000 });
});


test('customer can authorize and disconnect Gmail from the dashboard through Superglue OAuth', async ({ page, context }) => {
  const accessToken = process.env.E2E_ACCESS_TOKEN;
  const userJson = process.env.E2E_USER_JSON;
  expect(accessToken, 'The workflow must seed an authenticated test user').toBeTruthy();
  expect(userJson, 'The workflow must provide the seeded user profile').toBeTruthy();

  const user = JSON.parse(userJson as string);
  await context.addCookies([{
    name: 'parwa_at',
    value: accessToken as string,
    url: 'http://localhost:3000',
    httpOnly: true,
    sameSite: 'Lax',
  }]);
  await page.addInitScript((profile) => {
    window.localStorage.setItem('parwa_user', JSON.stringify(profile));
  }, user);

  const apiStatuses = new Map<string, number>();
  page.on('response', (response) => {
    const pathname = new URL(response.url()).pathname;
    if (pathname.startsWith('/api/superglue/systems')) {
      apiStatuses.set(response.request().method() + ' ' + pathname, response.status());
    }
  });

  await page.goto('/dashboard/integrations');
  const gmailCard = page.getByTestId('integration-card-gmail');
  await expect(gmailCard.getByRole('button', { name: 'Connect' })).toBeVisible();

  await gmailCard.getByRole('button', { name: 'Connect' }).click();
  await expect(page.getByText('Secure OAuth authorization')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Authorize with Gmail' })).toBeEnabled();

  const popupPromise = page.waitForEvent('popup');
  await page.getByRole('button', { name: 'Authorize with Gmail' }).click();
  const popup = await popupPromise;
  await popup.waitForURL(/\/mock\/oauth\/authorize\?state=/, { timeout: 30000 });
  await popup.waitForLoadState('domcontentloaded');
  await expect(
    popup.getByRole('heading', { name: 'Google account authorized for PARWA test.' }),
  ).toBeVisible({ timeout: 30000 });

  await expect(
    gmailCard.getByRole('button', { name: 'Connected — Click to disconnect' }),
  ).toBeVisible({ timeout: 30000 });

  for (const key of [
    'POST /api/superglue/systems',
    'POST /api/superglue/systems/gmail/oauth/start',
    'GET /api/superglue/systems/gmail/oauth/status',
    'POST /api/superglue/systems/gmail/test',
  ]) {
    await expect.poll(() => apiStatuses.get(key), {
      message: key + ' must complete through the real PARWA backend',
      timeout: 30000,
    }).toBe(key.startsWith('POST /api/superglue/systems') && key.endsWith('/systems') ? 201 : 200);
  }

  await gmailCard.getByRole('button', { name: 'Connected — Click to disconnect' }).click();
  await expect(gmailCard.getByRole('button', { name: 'Connect' })).toBeVisible({ timeout: 30000 });
  await expect.poll(() => apiStatuses.get('DELETE /api/superglue/systems/gmail')).toBe(200);
});


