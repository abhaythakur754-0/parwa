/**
 * POST /api/integrations/analyze
 *
 * Authenticated proxy to PARWA's tenant-scoped CRM analysis endpoint.
 * CRM analysis can poll an external job, so this route deliberately avoids
 * the shared short-timeout proxy helper.
 */

import { NextRequest, NextResponse } from 'next/server';
import { getBackendUrl } from '@/lib/backend-url';
import { getAccessTokenFromCookies } from '@/lib/auth-cookies';

const BACKEND_URL = getBackendUrl();

export async function POST(request: NextRequest) {
  try {
    const authHeader = request.headers.get('authorization');
    const authToken = getAccessTokenFromCookies(request)
      || (authHeader?.startsWith('Bearer ') ? authHeader.slice(7).trim() : undefined);
    const origin = process.env.FRONTEND_URL
      || (process.env.VERCEL_URL ? `https://${process.env.VERCEL_URL}` : '')
      || (process.env.NODE_ENV === 'production' ? 'https://parwa.buzz' : 'http://localhost:3000');
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'Origin': origin,
      'Referer': `${origin}/`,
    };
    if (authToken) headers.Authorization = `Bearer ${authToken}`;

    const body = (await request.text()) || '{}';
    const response = await fetch(`${BACKEND_URL}/api/integrations/analyze`, {
      method: 'POST',
      headers,
      body,
      cache: 'no-store',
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
