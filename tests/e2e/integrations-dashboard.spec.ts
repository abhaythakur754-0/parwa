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
  await expect(page.getByTestId('integration-card-zendesk')).toBeVisible();
  await expect(page.getByTestId('integration-card-freshdesk')).toBeVisible();
  await expect(page.getByTestId('integration-card-intercom')).toBeVisible();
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

test('an active but unverified CRM does not unlock recommendations or the wider catalogue', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  await page.route('**/api/integrations', async (route) => {
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-unverified', type: 'hubspot', name: 'HubSpot', status: 'active', is_verified: false, is_crm: true }],
    });
  });
  await page.route('**/api/superglue/systems', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });
  await page.route('**/api/superglue/systems/catalog', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Connect your CRM first' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toHaveCount(0);
  await page.getByPlaceholder('Search integrations...').fill('Shopify');
  await expect(page.getByTestId('integration-card-shopify')).toHaveCount(0);
});

test('customer connects and verifies a CRM before CRM analysis reveals the wider catalogue', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  let crmConnected = false;
  let analyzerRequests = 0;
  let superglueCreateRequests = 0;
  let oauthPopups = 0;
  let releaseAnalysis!: () => void;
  const analysisGate = new Promise<void>((resolve) => { releaseAnalysis = resolve; });

  await page.route('**/api/integrations', async (route) => {
    const method = route.request().method();
    if (method === 'GET') {
      await route.fulfill({
        status: 200,
        json: crmConnected
          ? [{ id: 'hubspot-e2e', type: 'hubspot', name: 'HubSpot E2E', status: 'active', is_verified: true, is_crm: true }]
          : [],
      });
      return;
    }
    if (method === 'POST') {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      expect(body).toMatchObject({ integration_type: 'hubspot', validate_credentials: false });
      await route.fulfill({ status: 201, json: { id: 'hubspot-e2e', integration_type: 'hubspot', name: 'HubSpot E2E', status: 'pending' } });
      return;
    }
    await route.continue();
  });
  await page.route('**/api/integrations/hubspot-e2e/test', async (route) => {
    crmConnected = true;
    await route.fulfill({ status: 200, json: { success: true, message: 'HubSpot test connection verified' } });
  });
  await page.route('**/api/integrations/analyze/stored', async (route) => {
    await route.fulfill({ status: 200, json: { success: false, recommendations: [] } });
  });
  await page.route('**/api/integrations/analyze', async (route) => {
    if (route.request().method() === 'POST') analyzerRequests += 1;
    await analysisGate;
    await route.fulfill({
      status: 200,
      json: {
        success: true,
        company_id: user.company_id,
        analyzed_at: new Date().toISOString(),
        connected_integrations: [{ type: 'hubspot', name: 'HubSpot', status: 'active' }],
        data_profile: { total_tickets: 4, total_contacts: 3 },
        detected_gaps: [],
        recommendations: [],
        analysis_summary: 'CRM analysis completed for the connected test CRM.',
      },
    });
  });

  page.on('request', (request) => {
    const pathname = new URL(request.url()).pathname;
    if (request.method() === 'POST' && pathname === '/api/superglue/systems') superglueCreateRequests += 1;
  });
  page.on('popup', () => { oauthPopups += 1; });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Connect your CRM first' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toHaveCount(0);

  const hubspotCard = page.getByTestId('integration-card-hubspot');
  await expect(hubspotCard).toBeVisible();
  await hubspotCard.getByRole('button').first().click();
  const apiKeyInput = hubspotCard.locator('input[type="password"]').first();
  await expect(apiKeyInput).toBeVisible();
  await apiKeyInput.fill('e2e-hubspot-token');
  await hubspotCard.getByRole('button', { name: 'Save & Verify' }).click();

  await expect(page.getByText('Analyzing Your Setup...', { exact: true })).toBeVisible();
  await expect.poll(() => analyzerRequests).toBe(1);
  await expect(page.getByTestId('integration-card-shopify')).toBeHidden();

  // The full catalogue stays hidden until the external Analyzer returns its final result.
  releaseAnalysis();
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toBeVisible();
  await expect(page.getByTestId('integration-card-shopify')).toBeVisible();
  await expect(page.getByText('CRM analysis completed for the connected test CRM.')).toBeVisible();

  const gmailCard = page.getByTestId('integration-card-gmail');
  await expect(gmailCard).toBeVisible();
  await gmailCard.getByRole('button').first().click();
  await expect(gmailCard.getByText('OAuth connection is not available yet')).toBeVisible();
  await expect(gmailCard.getByRole('button', { name: /Connect with Gmail|Save & Verify/i })).toHaveCount(0);
  expect(superglueCreateRequests).toBe(0);
  expect(oauthPopups).toBe(0);
});

test('a verified native helpdesk source can unlock CRM analysis', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  await page.route('**/api/integrations', async (route) => {
    await route.fulfill({
      status: 200,
      json: [{ id: 'intercom-verified', type: 'intercom', name: 'Intercom', status: 'verified', is_verified: true }],
    });
  });
  await page.route('**/api/integrations/analyze/stored', async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        success: true,
        company_id: user.company_id,
        analyzed_at: '2026-12-11T00:00:00Z',
        connected_integrations: [{ type: 'intercom', name: 'Intercom', status: 'verified' }],
        data_profile: { total_tickets: 4 },
        detected_gaps: [],
        recommendations: [],
        analysis_summary: 'Intercom support analysis is complete.',
      },
    });
  });
  await page.route('**/api/superglue/systems', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });
  await page.route('**/api/superglue/systems/catalog', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toBeVisible();
  await expect(page.getByText('Intercom support analysis is complete.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Your integrations' })).toBeVisible();
  await expect(page.getByTestId('integration-card-shopify')).toBeVisible();
});

test('CRM Analyser failure reveals the wider catalogue as a fallback', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  await page.route('**/api/integrations', async (route) => {
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-verified', type: 'hubspot', name: 'HubSpot', status: 'verified', is_verified: true, is_crm: true }],
    });
  });
  await page.route('**/api/integrations/analyze/stored', async (route) => {
    await route.fulfill({ status: 200, json: { success: false, recommendations: [] } });
  });
  await page.route('**/api/integrations/analyze', async (route) => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: { detail: 'CRM Analyser is temporarily unavailable' } });
      return;
    }
    await route.continue();
  });
  await page.route('**/api/superglue/systems', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });
  await page.route('**/api/superglue/systems/catalog', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });

  await page.goto('/dashboard/integrations');
  await expect(page.getByRole('heading', { name: 'Recommendations from your CRM analysis' })).toBeVisible();
  await expect(page.getByText('Analysis failed: Service Unavailable')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Your integrations' })).toBeVisible();
  await expect(page.getByTestId('integration-card-shopify')).toBeVisible();
});

test('customer can connect, verify, reload, and disconnect a catalogue provider in the dashboard', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  // Isolated provider fixture: this verifies the complete dashboard/API hand-off
  // without pretending that a customer provider's real credentials were checked.
  let connectedSystem: { id: string; name: string; metadata: { local_status: string; local_verified?: boolean; auth_type: string } } | null = null;
  let submittedCredentials: Record<string, unknown> | null = null;

  await page.route('**/api/integrations', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-e2e', type: 'hubspot', name: 'HubSpot E2E', status: 'verified', is_verified: true, is_crm: true }],
    });
  });
  await page.route('**/api/integrations/analyze/stored', async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        success: true,
        company_id: user.company_id,
        analyzed_at: '2026-12-11T00:00:00Z',
        connected_integrations: [{ type: 'hubspot', name: 'HubSpot E2E', status: 'verified' }],
        data_profile: { total_tickets: 4 },
        detected_gaps: [],
        recommendations: [],
        analysis_summary: 'The connected CRM analysis is complete.',
      },
    });
  });
  await page.route('**/api/integrations/requirements', async (route) => {
    await route.fulfill({ status: 200, json: { requirements: [], available_documents: [] } });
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
    if (connectedSystem) {
      connectedSystem.metadata.local_status = 'verified';
      connectedSystem.metadata.local_verified = true;
    }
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

test('customer can link a completed knowledge document without falsely verifying its contents', async ({ page, context }) => {
  const { accessToken, user } = seedAuthenticatedUser(context);
  await context.addCookies([{ name: 'parwa_at', value: accessToken, url: 'http://localhost:3000', httpOnly: true, sameSite: 'Lax' }]);
  await page.addInitScript((profile) => window.localStorage.setItem('parwa_user', JSON.stringify(profile)), user);

  const requirement = {
    id: 'refund-policy',
    title: 'Refund policy',
    description: 'The approved refund window and exceptions.',
    requirement_kind: 'knowledge',
    source_kind: 'document',
    status: 'not_sure',
    connection_verified_by_parwa: false,
    connection_state: 'not_connected',
    linked_document_ids: [],
    linked_documents: [],
    customer_response: { status: 'not_sure', source_system: '', notes: '' },
  };
  let savedPayload: Record<string, unknown> | null = null;

  await page.route('**/api/integrations', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    await route.fulfill({
      status: 200,
      json: [{ id: 'hubspot-verified', type: 'hubspot', name: 'HubSpot', status: 'verified', is_verified: true, is_crm: true }],
    });
  });
  await page.route('**/api/superglue/systems', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });
  await page.route('**/api/superglue/systems/catalog', async (route) => {
    await route.fulfill({ status: 200, json: { systems: [] } });
  });
  await page.route('**/api/integrations/analyze/stored', async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        success: true,
        company_id: user.company_id,
        analyzed_at: '2026-12-11T00:00:00Z',
        connected_integrations: [{ type: 'hubspot', name: 'HubSpot', status: 'verified' }],
        data_profile: { total_tickets: 4 },
        detected_gaps: [],
        recommendations: [],
        analysis_summary: 'The connected CRM analysis is complete.',
      },
    });
  });
  await page.route('**/api/integrations/requirements**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (route.request().method() === 'GET' && pathname === '/api/integrations/requirements') {
      await route.fulfill({
        status: 200,
        json: {
          requirements: [requirement],
          available_documents: [{ id: 'doc-1', filename: 'Refund Policy.pdf', file_type: 'pdf' }],
        },
      });
      return;
    }
    if (route.request().method() === 'PATCH') {
      savedPayload = route.request().postDataJSON() as Record<string, unknown>;
      await route.fulfill({
        status: 200,
        json: {
          saved: true,
          requirement: {
            ...requirement,
            linked_document_ids: ['doc-1'],
            linked_documents: [{ id: 'doc-1', filename: 'Refund Policy.pdf' }],
            connection_state: 'knowledge_documents_linked_unverified',
          },
        },
      });
      return;
    }
    await route.continue();
  });

  await page.goto('/dashboard/integrations');
  await expect(page.getByText('Information your support team needs', { exact: true })).toBeVisible();
  await page.getByRole('checkbox', { name: 'Link Refund Policy.pdf to Refund policy' }).check();
  await page.getByRole('button', { name: 'Save', exact: true }).click();

  await expect.poll(() => savedPayload).toMatchObject({ document_ids: ['doc-1'] });
  await expect(page.getByText('Documents linked — content not verified')).toBeVisible();
  await expect(page.getByText('Linking a document does not automatically verify that its contents satisfy this requirement.')).toBeVisible();
});
