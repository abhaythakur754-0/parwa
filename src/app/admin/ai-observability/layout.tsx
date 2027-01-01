import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { backendProxy } from "@/lib/backend-proxy";

export const dynamic = "force-dynamic";
export const revalidate = 0;

/**
 * Server-side route guard. Tenant users never receive the private dashboard
 * shell. During first-time setup, a platform admin may see the owner-ID setup
 * screen; after the owner ID is configured, only that exact user can render it.
 */
export default async function PrivateAIObservabilityLayout({
  children,
}: {
  children: ReactNode;
}) {
  const accessToken = (await cookies()).get("parwa_at")?.value;
  if (!accessToken) notFound();

  try {
    const { response } = await backendProxy(
      "/api/admin/internal/ai-observability/access",
      { method: "GET", authToken: accessToken },
    );

    if (response.ok) return children;

    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;

    if (
      response.status === 403 &&
      detail?.code === "OWNER_ALLOWLIST_NOT_CONFIGURED" &&
      typeof detail?.owner_user_id === "string" &&
      detail.owner_user_id.length > 0
    ) {
      // Only a platform admin reaches this code path; the page shows their
      // own ID so the owner can configure the one-person allowlist.
      return children;
    }
  } catch {
    // Fail closed if authorization cannot be verified.
  }

  notFound();
}
