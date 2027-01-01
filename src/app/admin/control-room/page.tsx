import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

interface ControlRoomOverview {
  control_room: string;
  access_scope: string;
  mode: string;
  phase: string;
  implementation_status: string;
  telemetry: Record<string, string>;
  mutations_enabled: boolean;
}

const telemetryLabels: Record<string, string> = {
  durable_operation_runs: 'Durable pipeline runs',
  operation_event_ledger: 'Operation event ledger',
  incident_ledger: 'Incident ledger',
  owner_action_audit: 'Owner action audit',
};

function humanizeStatus(value: string): string {
  return value.replaceAll('_', ' ');
}

export default async function ControlRoomPage() {
  const cookieStore = await cookies();
  const accessToken = cookieStore.get('parwa_at')?.value;
  if (!accessToken) redirect('/login');

  let response: Response;
  try {
    const upstream = await backendProxy(
      '/api/admin/control-room/overview',
      { method: 'GET', authToken: accessToken },
    );
    response = upstream.response;
  } catch {
    notFound();
  }

  if (response.status === 401) redirect('/login');
  if (!response.ok) notFound();

  let overview: ControlRoomOverview;
  try {
    overview = (await response.json()) as ControlRoomOverview;
  } catch {
    notFound();
  }
  if (overview.access_scope !== 'platform_owner') notFound();

  const telemetryEntries = Object.entries(overview.telemetry);

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-6xl">
        <header className="flex flex-col gap-5 border-b border-[#3A3A40] pb-7 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#A1A1AA]">
              SHOBH / Platform operations
            </p>
            <h1 className="mt-3 font-anton text-4xl tracking-wide sm:text-5xl">
              Control Room
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-[#A1A1AA]">
              Private owner console for investigating the platform and verifying operational health.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs font-semibold uppercase tracking-wider">
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-[#E4E4E7]">
              Owner access
            </span>
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-[#A1A1AA]">
              {humanizeStatus(overview.mode)}
            </span>
          </div>
        </header>

        <section className="mt-7 grid gap-4 md:grid-cols-[1.2fr_0.8fr]">
          <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5 sm:p-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#A1A1AA]">
              Implementation status
            </p>
            <h2 className="mt-3 text-2xl font-semibold text-[#E4E4E7]">
              Foundation is in progress
            </h2>
            <p className="mt-3 max-w-xl text-sm leading-6 text-[#A1A1AA]">
              This first slice establishes the private owner access boundary. Durable pipeline telemetry,
              incident history and verified recovery controls have not been connected yet.
            </p>
            <p className="mt-5 text-xs uppercase tracking-wider text-[#71717A]">
              Phase: {humanizeStatus(overview.phase)} · Status: {humanizeStatus(overview.implementation_status)}
            </p>
          </div>

          <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5 sm:p-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#A1A1AA]">
              Operational safety
            </p>
            <div className="mt-4 flex items-center justify-between border-b border-[#3A3A40] py-3">
              <span className="text-sm text-[#E4E4E7]">Control mode</span>
              <span className="text-xs font-semibold uppercase text-[#A1A1AA]">Read only</span>
            </div>
            <div className="flex items-center justify-between py-3">
              <span className="text-sm text-[#E4E4E7]">Recovery actions</span>
              <span className="text-xs font-semibold uppercase text-[#A1A1AA]">
                {overview.mutations_enabled ? 'Enabled' : 'Disabled'}
              </span>
            </div>
            <p className="mt-2 text-xs leading-5 text-[#71717A]">
              Actions stay disabled until target validation, idempotency, verification and owner audit logging are in place.
            </p>
          </div>
        </section>

        <section className="mt-8">
          <div className="mb-4 flex items-end justify-between gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#A1A1AA]">
                Data foundations
              </p>
              <h2 className="mt-2 text-xl font-semibold">What the Control Room can see</h2>
            </div>
            <span className="text-xs uppercase tracking-wider text-[#71717A]">Not live yet</span>
          </div>
          <div className="overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
            {telemetryEntries.map(([key, value], index) => (
              <div
                key={key}
                className={index < telemetryEntries.length - 1 ? 'flex flex-col gap-2 border-b border-[#3A3A40] px-5 py-4 sm:flex-row sm:items-center sm:justify-between' : 'flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-center sm:justify-between'}
              >
                <span className="text-sm text-[#E4E4E7]">
                  {telemetryLabels[key] || humanizeStatus(key)}
                </span>
                <span className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  {humanizeStatus(value)}
                </span>
              </div>
            ))}
          </div>
        </section>

        <p className="mt-8 border-t border-[#3A3A40] pt-5 text-xs leading-5 text-[#71717A]">
          This console is owner-only. It does not expose model/provider internals to customer accounts,
          and it does not claim that unmeasured systems are healthy or that recovery has been completed.
        </p>
      </div>
    </main>
  );
}
