import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { NextResponse } from "next/server";
import { backendProxy } from "@/lib/backend-proxy";
import InternalAIObservabilityClientPage from "./client-page";

export const dynamic = "force-dynamic";
export const revalidate = 0;

export default async function PrivateAIObservabilityPage() {
  const cookieStore = await cookies();
  const accessToken = cookieStore.get("parwa_at")?.value;

  if (!accessToken) {
    redirect("/login?redirect=%2Fadmin%2Fai-observability");
  }

  try {
    const { response } = await backendProxy(
      "/api/admin/internal/ai-observability/access",
      { method: "GET", authToken: accessToken },
    );

    if (response.status === 401) {
      redirect("/login?redirect=%2Fadmin%2Fai-observability");
    }

    if (response.status === 403) {
      const body = await response.json().catch(() => ({}));
      const code = body?.detail?.code;
      // Before the owner ID is configured, platform admins can see the
      // one-time setup instructions, but not any operational data.
      if (code === "OWNER_ALLOWLIST_NOT_CONFIGURED") {
        return <InternalAIObservabilityClientPage />;
      }
      notFound();
    }

    if (!response.ok) {
      notFound();
    }

    return <InternalAIObservabilityClientPage />;
  } catch (error) {
    // Next.js redirect/notFound throw control-flow errors; let them propagate.
    if (
      error &&
      typeof error === "object" &&
      "digest" in error &&
      typeof (error as { digest?: unknown }).digest === "string" &&
      ((error as { digest: string }).digest.startsWith("NEXT_REDIRECT") ||
        (error as { digest: string }).digest.startsWith("NEXT_HTTP_ERROR_FALLBACK"))
    ) {
      throw error;
    }
    notFound();
  }
}
