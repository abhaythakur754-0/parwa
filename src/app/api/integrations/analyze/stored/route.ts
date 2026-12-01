/**
 * GET /api/integrations/analyze/stored
 *
 * Authenticated proxy for the current tenant's most recent CRM analysis.
 */

import { NextRequest, NextResponse } from 'next/server';
import { backendProxy } from '@/lib/backend-proxy';
import { getAccessTokenFromCookies } from '@/lib/auth-cookies';

export async function GET(request: NextRequest) {
  try {
    const authHeader = request.headers.get('authorization');
    const authToken = getAccessTokenFromCookies(request)
      || (authHeader?.startsWith('Bearer ') ? authHeader.slice(7).trim() : undefined);

    const { response } = await backendProxy('/api/integrations/analyze/stored', {
      method: 'GET',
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
    console.error('Stored CRM analysis proxy error:', error);
    return NextResponse.json(
      { detail: 'Could not reach the stored analysis service' },
      { status: 502 },
    );
  }
}
