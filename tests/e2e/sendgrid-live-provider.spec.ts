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
  await expect(sendgridCard).toBeVisible();

  // The current dashboard renders Superglue catalogue credentials inline.
  await sendgridCard.getByRole('button').first().click();
  const apiKeyInput = sendgridCard.locator('input[type="password"]').first();
  await expect(apiKeyInput).toBeVisible();
  await apiKeyInput.fill(apiKey as string);

  const createResponsePromise = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/superglue/systems'
    && response.request().method() === 'POST',
  );
  const providerTestPromise = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/superglue/systems/sendgrid/test'
    && response.request().method() === 'POST',
  );

  await sendgridCard.getByRole('button', { name: 'Connect & Verify' }).click();

  const createResponse = await createResponsePromise;
  expect(createResponse.status()).toBe(201);

  const providerTestResponse = await providerTestPromise;
  expect(providerTestResponse.status()).toBe(200);
  const providerTestResult = await providerTestResponse.json();
  expect(providerTestResult.works, 'SendGrid must accept the read-only account check').toBe(true);

  await expect(sendgridCard.getByRole('button', { name: 'Update & Verify' })).toBeVisible({ timeout: 30000 });
  await expect(sendgridCard.getByRole('button', { name: 'Disconnect' })).toBeVisible();

  // Verify the persisted connection is still available after a full page reload.
  await page.reload();
  const reloadedCard = page.getByTestId('integration-card-sendgrid');
  await expect(reloadedCard).toBeVisible({ timeout: 30000 });
  await reloadedCard.getByRole('button').first().click();
  await expect(reloadedCard.getByRole('button', { name: 'Update & Verify' })).toBeVisible({ timeout: 30000 });
  await expect(reloadedCard.getByRole('button', { name: 'Disconnect' })).toBeVisible();

  const deleteResponsePromise = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/superglue/systems/sendgrid'
    && response.request().method() === 'DELETE',
  );
  await reloadedCard.getByRole('button', { name: 'Disconnect' }).click();

  const deleteResponse = await deleteResponsePromise;
  expect(deleteResponse.status()).toBe(200);
  await expect(
    reloadedCard.getByRole('button', { name: 'Connect & Verify' }),
  ).toBeVisible({ timeout: 30000 });
});
