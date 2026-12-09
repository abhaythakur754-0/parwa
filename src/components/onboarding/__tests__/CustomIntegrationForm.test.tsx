import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import { CustomIntegrationForm } from '../CustomIntegrationForm';

describe('CustomIntegrationForm authentication discovery', () => {
  let fetchMock: jest.Mock;

  beforeEach(() => {
    fetchMock = jest.fn();
    global.fetch = fetchMock as unknown as typeof global.fetch;
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('keeps the manual authentication selector for the generic backend fallback', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        success: true,
        auth_type: 'api_key',
        discovery_source: 'parwa_fallback',
        fields: [
          { key: 'base_url', label: 'API Base URL', type: 'text', required: true },
          { key: 'api_key', label: 'API Key / Token', type: 'password', required: true },
        ],
        url_hint: '',
      }),
    });

    render(<CustomIntegrationForm onSaved={jest.fn()} />);
    fireEvent.change(screen.getByPlaceholderText('e.g., Zoho Inventory, Paddle, Chargebee'), {
      target: { value: 'ShipStation' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Find connection details' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(screen.getByText('Authentication Type')).toBeInTheDocument();
    expect(screen.getByRole('combobox')).toHaveValue('bearer');
    expect(screen.getByText('API Key / Token')).toBeInTheDocument();
    expect(screen.queryByText('Connection details found:')).not.toBeInTheDocument();
  });

  it('uses provider-specific fields when Superglue returns a discovered schema', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        success: true,
        auth_type: 'api_key_header',
        discovery_source: 'superglue',
        fields: [
          { key: 'base_url', label: 'API Base URL', type: 'text', required: true },
          { key: 'api_key', label: 'ShipStation API Key', type: 'password', required: true },
        ],
        url_hint: 'https://api.example.com',
      }),
    });

    render(<CustomIntegrationForm onSaved={jest.fn()} />);
    fireEvent.change(screen.getByPlaceholderText('e.g., Zoho Inventory, Paddle, Chargebee'), {
      target: { value: 'ShipStation' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Find connection details' }));

    await waitFor(() => {
      expect(screen.getByText('Connection details found:')).toBeInTheDocument();
    });
    expect(screen.getByText('ShipStation API Key')).toBeInTheDocument();
    expect(screen.queryByText('Authentication Type')).not.toBeInTheDocument();
  });
});
