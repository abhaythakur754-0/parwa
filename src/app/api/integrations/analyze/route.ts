/**
 * POST /api/integrations/analyze
 *
 * Authenticated proxy to PARWA's tenant-scoped CRM analysis endpoint.
 * Do not generate local fallback recommendations: a proxy failure must not
 * look like a successful analysis to the customer.
 */

import { NextRequest, NextResponse } from 'next/server';
import { backendProxy } from '@/lib/backend-proxy';
import { getAccessTokenFromCookies } from '@/lib/auth-cookies';

export async function POST(request: NextRequest) {
  try {
    const authHeader = request.headers.get('authorization');
    const authToken = getAccessTokenFromCookies(request)
      || (authHeader?.startsWith('Bearer ') ? authHeader.slice(7).trim() : undefined);
    const body = (await request.text()) || '{}';

    const { response } = await backendProxy('/api/integrations/analyze', {
      method: 'POST',
      body,
      authToken: authToken || undefined,
    });

    const responseBody = await response.text();
    try {
      return NextResponse.json(JSON.parse(responseBody), { status: response.status });
    } catch {
      return NextResponse.json(
        { detail: responseBody || 'Backend returned an empty response' },
        { status: response.status },
      );
    }
  } catch (error) {
    console.error('CRM analysis proxy error:', error);
    return NextResponse.json(
      { detail: 'Could not reach the CRM analysis service' },
      { status: 502 },
    );
  }
}
