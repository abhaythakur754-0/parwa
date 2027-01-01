import InternalAIObservabilityClientPage from "./client-page";

export const dynamic = "force-dynamic";
export const revalidate = 0;

/**
 * Access is checked in this route segment's server layout before this page
 * component is rendered. Keep the interactive view client-side.
 */
export default function PrivateAIObservabilityPage() {
  return <InternalAIObservabilityClientPage />;
}
