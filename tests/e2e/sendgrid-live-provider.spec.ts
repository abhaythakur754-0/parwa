import { expect, test } from '@playwright/test';

// This provider test enters a real API key. Keep traces and screenshots disabled
// for this file so form state or request bodies cannot be captured on failure.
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
