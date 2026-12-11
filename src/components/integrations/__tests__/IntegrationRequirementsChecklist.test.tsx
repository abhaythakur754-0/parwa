import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import { IntegrationRequirementsChecklist } from '../IntegrationRequirementsChecklist';

const requirement = {
  id: 'order-lookup',
  title: 'Order lookup',
  description: 'Support needs current order status.',
  why_needed: 'Customers often ask where their order is.',
  requirement_kind: 'data',
  data_entities: ['orders'],
  required_fields: ['order_id', 'shipment_status'],
  access_mode: 'read',
  data_freshness: 'near_real_time',
  integration_keys: ['shopify'],
  status: 'not_sure',
  connection_verified_by_parwa: false,
  connection_state: 'not_connected',
  customer_response: {},
};

describe('IntegrationRequirementsChecklist customer flow', () => {
  afterEach(() => jest.restoreAllMocks());

  it('shows field-level requirements and saves the answer before opening the connector', async () => {
    const fetchMock = jest.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ requirements: [requirement] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ saved: true, requirement: { ...requirement, status: 'available_not_connected' } }),
      });
    global.fetch = fetchMock as unknown as typeof global.fetch;
    const onConnect = jest.fn();

    render(<IntegrationRequirementsChecklist onConnect={onConnect} />);

    expect(await screen.findByText('Required fields: order_id, shipment_status')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Status for Order lookup'), {
      target: { value: 'available_not_connected' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Connect this source' }));

    await waitFor(() => expect(onConnect).toHaveBeenCalledWith(
      'shopify',
      'shopify',
      undefined,
      expect.stringContaining('Required fields: order_id, shipment_status'),
    ));
    expect(fetchMock.mock.invocationCallOrder[1]).toBeLessThan(onConnect.mock.invocationCallOrder[0]);
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toMatchObject({
      status: 'available_not_connected',
    });
  });

  it('reloads requirements after a newer CRM analysis is saved', async () => {
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ requirements: [] }),
    });
    global.fetch = fetchMock as unknown as typeof global.fetch;
    const { rerender } = render(<IntegrationRequirementsChecklist refreshKey="analysis-1" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    rerender(<IntegrationRequirementsChecklist refreshKey="analysis-2" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });
});
