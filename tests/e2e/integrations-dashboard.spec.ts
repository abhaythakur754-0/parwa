import { expect, test, type BrowserContext } from '@playwright/test';

function seedAuthenticatedUser(context: BrowserContext) {
  const accessToken = process.env.E2E_ACCESS_TOKEN;
  const userJson = process.env.E2E_USER_JSON;
  expect(accessToken, 'The workflow must seed an authenticated test user').toBeTruthy();
  expect(userJson, 'The workflow must provide the seeded user profile').toBeTruthy();
  return { accessToken: accessToken as string, user: JSON.parse(userJson as string) };
}

test('integrations dashboard shows CRM recommendations and one searchable provider catalogue', async ({ page, context }) => {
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
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Browse all integrations' })).toBeVisible();
  await expect(page.getByPlaceholder('Search integrations...')).toBeVisible();
  await expect(page.getByText(/CRM Analyser unavailable/i).first()).toBeVisible({ timeout: 30000 });

  const search = page.getByPlaceholder('Search integrations...');
  await search.fill('Shopify');
  await expect(page.getByTestId('integration-card-shopify')).toBeVisible();
  await search.fill('Custom SMTP');
  const smtpCard = page.getByTestId('integration-card-custom-smtp');
  await expect(smtpCard).toBeVisible();
  await smtpCard.getByRole('button').first().click();
  await expect(smtpCard.getByText('SMTP Host')).toBeVisible();
  await expect(smtpCard.getByText('SMTP App Password')).toBeVisible();

  for (const pathname of ['/api/auth/me-proxy','/api/integrations','/api/superglue/systems','/api/superglue/systems/catalog','/api/integrations/analyze','/api/integrations/analyze/stored']) {
    await expect.poll(() => apiStatuses.get(pathname), { message: pathname + ' must be served by the isolated backend', timeout: 30000 }).toBe(200);
  }

  await page.reload();
  await expect(page.getByText(/CRM Analyser unavailable/i).first()).toBeVisible({ timeout: 30000 });
});

test('OSS Superglue rejects hosted OAuth and does not create a false connected integration', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  const apiStatuses = new Map<string, number>();
  page.on('response', (response) => {
    const pathname = new URL(response.url()).pathname;
    if (pathname.startsWith('/api/superglue/systems') || pathname.startsWith('/api/integrations/')) {
      apiStatuses.set(response.request().method() + ' ' + pathname, response.status());
    }
  });

  await page.goto('/dashboard/integrations');
  const gmailCard = page.getByTestId('integration-card-gmail');
  await expect(gmailCard).toBeVisible();
  await gmailCard.getByRole('button').first().click();
  await expect(gmailCard.getByText('Secure authorization')).toBeVisible();
  const connectButton = gmailCard.getByRole('button', { name: 'Connect with Gmail' });
  await expect(connectButton).toBeEnabled();

  const popupPromise = page.waitForEvent('popup');
  await connectButton.click();
  const popup = await popupPromise;

  await expect.poll(() => apiStatuses.get('POST /api/superglue/systems'), {
    message: 'PARWA must reject unsupported hosted OAuth before creating a connection',
    timeout: 30000,
  }).toBe(501);
  await expect(page.getByText(/Managed OAuth is not available in this Superglue OSS API version/i)).toBeVisible();
  await expect.poll(() => popup.isClosed()).toBe(true);
  await expect(page.getByText(/Gmail connected and verified/i)).toHaveCount(0);
  await expect(gmailCard.getByRole('button', { name: 'Disconnect' })).toHaveCount(0);
});

  await page.goto('/dashboard/integrations');
  const gmailCard = page.getByTestId('integration-card-gmail');
  await expect(gmailCard).toBeVisible();
  await gmailCard.getByRole('button').first().click();
  await expect(gmailCard.getByText('Secure authorization')).toBeVisible();
  const connectButton = gmailCard.getByRole('button', { name: 'Connect with Gmail' });
  await expect(connectButton).toBeEnabled();

  const popupPromise = page.waitForEvent('popup');
  await connectButton.click();
  const popup = await popupPromise;
  await popup.waitForURL(/\/mock\/oauth\/authorize\?state=/, { timeout: 30000 });
  await popup.waitForLoadState('domcontentloaded');
  await expect(popup.getByRole('heading', { name: 'Google account authorized for PARWA test.' })).toBeVisible({ timeout: 30000 });

  await expect(page.getByText(/Gmail connected and verified/i)).toBeVisible({ timeout: 30000 });
  const disconnectButton = gmailCard.getByRole('button', { name: 'Disconnect' });
  await expect(disconnectButton).toBeVisible();
  await disconnectButton.click();
  await expect(page.getByText(/disconnected/i).last()).toBeVisible({ timeout: 30000 });
  await expect.poll(() => apiStatuses.get('DELETE /api/superglue/systems/gmail'), {
    message: 'PARWA must revoke the Superglue-managed OAuth connection',
    timeout: 30000,
  }).toBe(200);
});
