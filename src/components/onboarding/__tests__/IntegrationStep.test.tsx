import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom';
import { IntegrationStep, mergeConnectionRecords } from '../IntegrationStep';

const catalog = {
  success: true,
  systems: [
    {
      id: 'sendgrid',
      name: 'SendGrid',
      icon: '📧',
      url_hint: 'https://api.sendgrid.com',
      category: 'Email',
      auth_type: 'api_key',
      connection_supported: true,
      auth_schema: [
        { key: 'api_key', label: 'API Key', type: 'password', required: true, placeholder: 'Enter replacement key' },
      ],
    },
  ],
};

function mockDashboard(status: string) {
  let currentStatus = status;
  let savedPayload: Record<string, unknown> | null = null;

  const fetchMock = jest.fn((url: string, options?: RequestInit) => {
    if (url === '/api/integrations') {
      return Promise.resolve({
        ok: true,
        json: async () => [{
          id: 'integration-1',
          type: 'sendgrid',
          integration_type: 'sendgrid',
          name: 'SendGrid workspace',
          status: currentStatus,
          is_superglue_managed: true,
        }],
      });
    }

    if (url === '/api/superglue/systems/catalog') {
      return Promise.resolve({ ok: true, json: async () => catalog });
    }

    if (url === '/api/superglue/systems' && options?.method === 'POST') {
      savedPayload = JSON.parse(String(options.body));
      return Promise.resolve({
        ok: true,
        json: async () => ({ id: 'sendgrid', name: 'SendGrid', metadata: {} }),
      });
    }

    if (url === '/api/superglue/systems/sendgrid/test' && options?.method === 'POST') {
      currentStatus = 'verified';
      return Promise.resolve({
        ok: true,
        json: async () => ({ works: true, message: 'Updated credentials verified' }),
      });
    }

    if (url === '/api/superglue/systems') {
      return Promise.resolve({
        ok: true,
        json: async () => ({
          success: true,
          systems: [{
            id: 'sendgrid',
            name: 'SendGrid workspace',
            metadata: { local_status: currentStatus, auth_type: 'api_key' },
          }],
          count: 1,
        }),
      });
    }

    return Promise.resolve({ ok: false, json: async () => ({ detail: 'Not found' }) });
  });

  return {
    fetchMock,
    getSavedPayload: () => savedPayload,
  };
}

describe('IntegrationStep Superglue connection recovery', () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('lets a customer replace failed credentials and re-verify without disconnecting first', async () => {
    const { fetchMock, getSavedPayload } = mockDashboard('error');
    global.fetch = fetchMock as unknown as typeof global.fetch;

    render(<IntegrationStep />);

    const card = await screen.findByTestId('integration-card-sendgrid');
    fireEvent.click(within(card).getByRole('button', { name: /SendGrid/ }));

    const apiKey = await within(card).findByPlaceholderText('Enter replacement key');
    const reconnectButton = within(card).getByRole('button', { name: 'Reconnect & Verify' });
    expect(reconnectButton).toBeDisabled();
    fireEvent.change(apiKey, { target: { value: 'rotated-sendgrid-key' } });
    expect(reconnectButton).toBeEnabled();
    fireEvent.click(reconnectButton);

    await waitFor(() => {
      expect(getSavedPayload()).toMatchObject({
        system_id: 'sendgrid',
        credentials: { api_key: 'rotated-sendgrid-key' },
      });
    });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/superglue/systems/sendgrid/test',
        expect.objectContaining({ method: 'POST' }),
      );
    });
    expect(await within(card).findByText('Updated credentials verified')).toBeInTheDocument();
  });

  it('lets a customer rotate credentials on an already verified connection', async () => {
    const { fetchMock } = mockDashboard('verified');
    global.fetch = fetchMock as unknown as typeof global.fetch;

    render(<IntegrationStep />);

    const card = await screen.findByTestId('integration-card-sendgrid');
    fireEvent.click(within(card).getByRole('button', { name: /SendGrid/ }));

    const apiKey = await within(card).findByPlaceholderText('Enter replacement key');
    const updateButton = within(card).getByRole('button', { name: 'Update & Verify' });
    expect(updateButton).toBeDisabled();
    fireEvent.change(apiKey, { target: { value: 'rotated-sendgrid-key' } });
    expect(updateButton).toBeEnabled();
  });
});


describe('IntegrationStep generic custom-provider handoff', () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('opens the existing Superglue custom-provider form for a vendor-less analyser recommendation', async () => {
    const { fetchMock } = mockDashboard('verified');
    global.fetch = fetchMock as unknown as typeof global.fetch;

    render(
      <IntegrationStep
        focusKey="custom"
        focusName="Custom integration"
        focusCategory="custom"
        focusGuidance="The analyser identified a required provider but could not identify its vendor."
      />,
    );

    expect(await screen.findByText('Add another provider')).toBeInTheDocument();
    expect(screen.getByText(/PARWA can help identify the provider's connection details/i)).toBeInTheDocument();
  });
});


describe('mergeConnectionRecords verification evidence', () => {
  it('does not treat a legacy active connection as verified without local health evidence', () => {
    const [connection] = mergeConnectionRecords(
      [{ id: 'integration-1', type: 'sendgrid', name: 'SendGrid workspace', status: 'active' }],
      { systems: [{ id: 'sendgrid', name: 'SendGrid', metadata: { local_status: 'active', auth_type: 'api_key' } }] },
    );
    expect(connection.is_verified).toBe(false);
    expect(connection.status).toBe('active');
  });

  it('uses PARWA health evidence to verify a legacy active Superglue connection', () => {
    const [connection] = mergeConnectionRecords(
      [{ id: 'integration-1', type: 'sendgrid', name: 'SendGrid workspace', status: 'active' }],
      { systems: [{ id: 'sendgrid', name: 'SendGrid', metadata: { local_status: 'active', local_verified: true, auth_type: 'api_key' } }] },
    );
    expect(connection.is_verified).toBe(true);
  });
});
