import { expect, test, type BrowserContext } from '@playwright/test';

function seedAuthenticatedUser(context: BrowserContext) {
  const accessToken = process.env.E2E_ACCESS_TOKEN;
  const userJson = process.env.E2E_USER_JSON;
  expect(accessToken, 'The workflow must seed an authenticated test user').toBeTruthy();
  expect(userJson, 'The workflow must provide the seeded user profile').toBeTruthy();
  return { accessToken: accessToken as string, user: JSON.parse(userJson as string) };
}

test('new customer starts with CRM-only choices and does not see the wider catalogue', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  const apiStatuses = new Map<string, number>();
  page.on('response', (response) => {
    const pathname = new URL(response.url()).pathname;
    if (['/api/auth/me-proxy','/api/integrations','/api/superglue/systems','/api/superglue/systems/catalog','/api/integrations/analyze','/api/integrations/analyze/stored'].includes(pathname)) {
      apiStatuses.set(pathname, response.status());
    }
  });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Integrations', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Connect your CRM first' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Your integrations' })).toHaveCount(0);
  await expect(page.getByPlaceholder('Search integrations...')).toBeVisible();

  const search = page.getByPlaceholder('Search integrations...');
  await expect(page.getByTestId('integration-card-hubspot')).toBeVisible();
  await search.fill('Shopify');
  await expect(page.getByTestId('integration-card-shopify')).toHaveCount(0);
  await expect(page.getByText(/No integrations match/i)).toBeVisible();
  await search.fill('Gmail');
  await expect(page.getByTestId('integration-card-gmail')).toHaveCount(0);

  for (const pathname of ['/api/auth/me-proxy','/api/integrations','/api/superglue/systems','/api/superglue/systems/catalog']) {
    await expect.poll(() => apiStatuses.get(pathname), { message: pathname + ' must be served by the isolated backend', timeout: 30000 }).toBe(200);
  }

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Connect your CRM first' })).toBeVisible();
});

test('a verified CRM reveals the wider catalogue; unsupported Gmail OAuth cannot create a connection', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  await page.route('**/api/integrations', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-e2e', type: 'hubspot', name: 'HubSpot E2E', status: 'active' }],
    });
  });

  let createRequests = 0;
  let oauthPopups = 0;
  page.on('request', (request) => {
    const pathname = new URL(request.url()).pathname;
    if (request.method() === 'POST' && pathname === '/api/superglue/systems') {
      createRequests += 1;
    }
  });
  page.on('popup', () => { oauthPopups += 1; });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toBeVisible();
  await expect(page.getByTestId('integration-card-shopify')).toBeVisible();
  const gmailCard = page.getByTestId('integration-card-gmail');
  await expect(gmailCard).toBeVisible();
  await gmailCard.getByRole('button').first().click();
  await expect(gmailCard.getByText('OAuth connection is not available yet')).toBeVisible();
  await expect(gmailCard.getByRole('button', { name: /Connect with Gmail|Save & Verify/i })).toHaveCount(0);
  await expect.poll(() => createRequests).toBe(0);
  await expect.poll(() => oauthPopups).toBe(0);
  await expect(page.getByText(/Gmail connected and verified/i)).toHaveCount(0);
});

test('customer can connect, verify, reload, and disconnect a catalogue provider in the dashboard', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  // Isolated provider fixture: this verifies the complete dashboard/API hand-off
  // without pretending that a customer provider's real credentials were checked.
  let connectedSystem: { id: string; name: string; metadata: { local_status: string; auth_type: string } } | null = null;
  let submittedCredentials: Record<string, unknown> | null = null;

  await page.route('**/api/integrations', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-e2e', type: 'hubspot', name: 'HubSpot E2E', status: 'active' }],
    });
  });
  await page.route('**/api/superglue/systems/catalog', async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        success: true,
        systems: [{
          id: 'sendgrid',
          name: 'SendGrid test fixture',
          icon: '📧',
          url_hint: 'https://api.sendgrid.com',
          category: 'Email',
          auth_type: 'api_key',
          connection_supported: true,
        }],
      },
    });
  });
  await page.route('**/api/superglue/systems', async (route) => {
    if (route.request().method() === 'POST') {
      submittedCredentials = route.request().postDataJSON() as Record<string, unknown>;
      connectedSystem = {
        id: 'sendgrid',
        name: 'SendGrid test fixture',
        metadata: { local_status: 'pending', auth_type: 'api_key' },
      };
      await route.fulfill({ status: 201, json: { id: 'sendgrid', name: 'SendGrid test fixture', metadata: {} } });
      return;
    }
    await route.fulfill({
      status: 200,
      json: { success: true, systems: connectedSystem ? [connectedSystem] : [], count: connectedSystem ? 1 : 0 },
    });
  });
  await page.route('**/api/superglue/systems/sendgrid/test', async (route) => {
    if (connectedSystem) connectedSystem.metadata.local_status = 'verified';
    await route.fulfill({ status: 200, json: { system_id: 'sendgrid', works: true, message: 'Fixture credentials verified' } });
  });
  await page.route('**/api/superglue/systems/sendgrid', async (route) => {
    if (route.request().method() === 'DELETE') {
      connectedSystem = null;
      await route.fulfill({ status: 200, json: { success: true } });
      return;
    }
    await route.continue();
  });

  await page.goto('/dashboard/integrations');
  const card = page.getByTestId('integration-card-sendgrid');
  await expect(card).toBeVisible();
  await card.getByRole('button').first().click();

  const apiKeyInput = card.locator('input[type="password"]').first();
  await expect(apiKeyInput).toBeVisible();
  await apiKeyInput.fill('e2e-fixture-key');
  await card.getByRole('button', { name: 'Connect & Verify' }).click();

  await expect(card.getByText('Fixture credentials verified')).toBeVisible();
  expect(submittedCredentials).toMatchObject({
    system_id: 'sendgrid',
    credentials: { api_key: 'e2e-fixture-key' },
  });
  await expect(card.getByRole('button', { name: 'Update & Verify' })).toBeVisible();
  await expect(card.getByRole('button', { name: 'Disconnect' })).toBeVisible();

  await page.reload();
  const reloadedCard = page.getByTestId('integration-card-sendgrid');
  await expect(reloadedCard).toBeVisible();
  await reloadedCard.getByRole('button').first().click();
  await expect(reloadedCard.getByRole('button', { name: 'Update & Verify' })).toBeVisible();

  await reloadedCard.getByRole('button', { name: 'Disconnect' }).click();
  await expect(reloadedCard.getByRole('button', { name: 'Connect & Verify' })).toBeVisible();
});
