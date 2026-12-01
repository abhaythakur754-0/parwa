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


test.describe('live provider dashboard checks', () => {
  // The browser test enters a real API key. Do not capture screenshots or traces
  // that could retain form state or request bodies if the provider rejects it.
  test.use({ trace: 'off', screenshot: 'off' });

  test('customer can connect, verify, reload, and disconnect SendGrid against the real provider API', async ({ page, context }) => {
    const apiKey = process.env.SENDGRID_API_KEY?.trim();
    test.skip(!apiKey, 'Configure the SENDGRID_API_KEY GitHub Secret to run the live SendGrid check.');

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

    await page.goto('/dashboard/integrations');
    const sendgridCard = page.getByTestId('integration-card-sendgrid');
    await expect(sendgridCard.getByRole('button', { name: 'Connect' })).toBeVisible();

    await sendgridCard.getByRole('button', { name: 'Connect' }).click();
    await expect(page.getByText('Connect SendGrid')).toBeVisible();
    await page.getByPlaceholder('sk_••••••••••••').fill(apiKey as string);

    const createResponsePromise = page.waitForResponse((response) =>
      new URL(response.url()).pathname === '/api/superglue/systems'
      && response.request().method() === 'POST',
    );
    const providerTestPromise = page.waitForResponse((response) =>
      new URL(response.url()).pathname === '/api/superglue/systems/sendgrid/test'
      && response.request().method() === 'POST',
    );

    await page.getByRole('button', { name: 'Connect & Verify' }).click();

    const createResponse = await createResponsePromise;
    expect(createResponse.status()).toBe(201);

    const providerTestResponse = await providerTestPromise;
    expect(providerTestResponse.status()).toBe(200);
    const providerTestResult = await providerTestResponse.json();
    expect(providerTestResult.works, 'SendGrid must accept the read-only account check').toBe(true);

    const connectedButton = sendgridCard.getByRole('button', { name: 'Connected — Click to disconnect' });
    await expect(connectedButton).toBeVisible({ timeout: 30000 });

    // Verify the persisted connection is still visible after a full page reload.
    await page.reload();
    await expect(
      page.getByTestId('integration-card-sendgrid').getByRole('button', { name: 'Connected — Click to disconnect' }),
    ).toBeVisible({ timeout: 30000 });

    const deleteResponsePromise = page.waitForResponse((response) =>
      new URL(response.url()).pathname === '/api/superglue/systems/sendgrid'
      && response.request().method() === 'DELETE',
    );
    await page.getByTestId('integration-card-sendgrid')
      .getByRole('button', { name: 'Connected — Click to disconnect' }).click();

    const deleteResponse = await deleteResponsePromise;
    expect(deleteResponse.status()).toBe(200);
    await expect(
      page.getByTestId('integration-card-sendgrid').getByRole('button', { name: 'Connect' }),
    ).toBeVisible({ timeout: 30000 });
  });
});
