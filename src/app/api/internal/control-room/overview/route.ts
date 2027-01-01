import { NextRequest, NextResponse } from 'next/server';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

/**
 * Server-only gateway for the owner Control Room overview.
 * The backend remains the authority for platform-admin and owner allowlist checks.
 */
export async function GET(request: NextRequest) {
  const accessToken = request.cookies.get('parwa_at')?.value;
  if (!accessToken) {
    return NextResponse.json(
      { error: { code: 'AUTHENTICATION_ERROR', message: 'Authentication required' } },
      { status: 401, headers: { 'Cache-Control': 'no-store' } },
    );
  }

  try {
    const { response } = await backendProxy(
      '/api/admin/control-room/overview',
      { method: 'GET', authToken: accessToken },
    );
    const body = await response.text();
    return new NextResponse(body, {
      status: response.status,
      headers: {
        'Content-Type': response.headers.get('Content-Type') || 'application/json',
        'Cache-Control': 'no-store',
        'X-Robots-Tag': 'noindex, nofollow',
      },
    });
  } catch {
    return NextResponse.json(
      { error: { code: 'CONTROL_ROOM_UNAVAILABLE', message: 'Control Room service is unavailable' } },
      { status: 502, headers: { 'Cache-Control': 'no-store' } },
    );
  }
}
