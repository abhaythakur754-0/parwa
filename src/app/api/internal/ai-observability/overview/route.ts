import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { backendProxy } from "@/lib/backend-proxy";

export const dynamic = "force-dynamic";
export const revalidate = 0;

/** Server-side bridge. The Langfuse secret never reaches the browser. */
export async function GET(request: Request) {
  try {
    const cookieStore = await cookies();
    const accessToken = cookieStore.get("parwa_at")?.value;

    if (!accessToken) {
      return NextResponse.json(
        { detail: { code: "AUTHENTICATION_REQUIRED", message: "Sign in to continue." } },
        { status: 401, headers: { "Cache-Control": "no-store" } },
      );
    }

    const requestUrl = new URL(request.url);
    const rawDays = Number(requestUrl.searchParams.get("days") || "7");
    const days = Number.isFinite(rawDays) ? Math.min(30, Math.max(1, Math.trunc(rawDays))) : 7;

    const { response } = await backendProxy(
      `/api/admin/internal/ai-observability/overview?days=${days}`,
      { method: "GET", authToken: accessToken },
    );

    const body = await response.text();
    return new NextResponse(body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") || "application/json",
        "Cache-Control": "no-store, max-age=0",
        "Pragma": "no-cache",
      },
    });
  } catch {
    return NextResponse.json(
      { detail: { code: "INTERNAL_PROXY_ERROR", message: "The private observability service is currently unavailable." } },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
