import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

interface OperationCounts {
  running: number;
  completed: number;
  degraded: number;
  failed: number;
  escalated: number;
}

interface ControlRoomOverview {
  control_room: string;
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  mode: string;
  phase: string;
  implementation_status: string;
  data_source: string;
  window?: { days: number; from: string; to: string };
  counts: OperationCounts | null;
  total_runs_7d: number | null;
  last_run_at: string | null;
  observed_at: string;
  mutations_enabled: boolean;
  unavailable_reason?: string;
}

interface Operation {
  run_id: string;
  trace_id: string;
  company_name: string;
  ticket_id: string;
  channel: string;
  pipeline_version: string;
  status: string;
  started_at: string | null;
  duration_ms: number | null;
  delivery_status: string | null;
  crm_push_status: string | null;
}

interface OperationsResponse {
  telemetry_status: 'available' | 'unavailable';
  items: Operation[] | null;
  total: number | null;
}

function humanize(value: string | null | undefined): string {
  return value ? value.replaceAll('_', ' ') : 'Not recorded';
}

function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

function formatDuration(value: number | null): string {
  if (value === null || value === undefined) return '—';
  return value < 1000 ? \`\${value} ms\` : \`\${(value / 1000).toFixed(2)} s\`;
}

function MetricCard({ label, value, detail }: { label: string; value: number | null; detail: string }) {
  return (
    <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">{label}</p>
      <p className="mt-3 text-3xl font-semibold tabular-nums text-[#E4E4E7]">
        {value === null ? '—' : value.toLocaleString('en-US')}
      </p>
      <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
    </div>
  );
}

function StatusText({ value }: { value: string | null | undefined }) {
  return <span className="text-xs uppercase tracking-wide text-[#A1A1AA]">{humanize(value)}</span>;
}

export default async function ControlRoomPage() {
  const cookieStore = await cookies();
  const accessToken = cookieStore.get('parwa_at')?.value;
  if (!accessToken) redirect('/login');

  let overviewResponse: Response;
  try {
    const upstream = await backendProxy('/api/admin/control-room/overview', {
      method: 'GET',
      authToken: accessToken,
    });
    overviewResponse = upstream.response;
  } catch {
    notFound();
  }

  if (overviewResponse.status === 401) redirect('/login');
  if (overviewResponse.status === 403 || overviewResponse.status === 404) notFound();
  if (!overviewResponse.ok && overviewResponse.status !== 503) notFound();

  let overview: ControlRoomOverview;
  try {
    overview = (await overviewResponse.json()) as ControlRoomOverview;
  } catch {
    notFound();
  }
  if (overview.access_scope !== 'platform_owner') notFound();

  let operations: Operation[] | null = null;
  let operationsUnavailable = false;
  if (overview.telemetry_status === 'available') {
    let operationsResponse: Response | null = null;
    try {
      const upstream = await backendProxy('/api/admin/control-room/operations?page=1&per_page=25', {
        method: 'GET',
        authToken: accessToken,
      });
      operationsResponse = upstream.response;
    } catch {
      operationsUnavailable = true;
    }

    // Keep Next.js redirect/notFound control signals outside catch blocks:
    // both intentionally throw and must not be swallowed as transport errors.
    if (operationsResponse) {
      if (operationsResponse.status === 401) redirect('/login');
      if (operationsResponse.status === 403 || operationsResponse.status === 404) notFound();
      if (operationsResponse.status === 503) {
        operationsUnavailable = true;
      } else if (operationsResponse.ok) {
        try {
          const payload = (await operationsResponse.json()) as OperationsResponse;
          operations = payload.telemetry_status === 'available' ? payload.items : null;
          operationsUnavailable = payload.telemetry_status !== 'available';
        } catch {
          operationsUnavailable = true;
        }
      } else {
        operationsUnavailable = true;
      }
    }
  }

  const counts = overview.counts;
  const windowLabel = overview.window ? \`Last \${overview.window.days} days\` : 'Window unavailable';

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <header className="flex flex-col gap-5 border-b border-[#3A3A40] pb-7 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-3 font-anton text-4xl tracking-wide sm:text-5xl">Control Room</h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-[#A1A1AA]">
              Owner-only visibility into ticket processing, stage execution and delivery outcomes.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs font-semibold uppercase tracking-wider">
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-[#E4E4E7]">Owner access</span>
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-[#A1A1AA]">{humanize(overview.mode)}</span>
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-[#A1A1AA]">Read only</span>
          </div>
        </header>

        {overview.telemetry_status !== 'available' ? (
          <section className="mt-8 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Operations ledger unavailable</p>
            <h2 className="mt-2 text-xl font-semibold text-[#E4E4E7]">No run metrics are being reported</h2>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[#A1A1AA]">
              The backend authenticated this owner session, but it could not query the durable operations ledger.
              Counts are unknown, not zero. The database migration and backend health must be checked before live
              pipeline telemetry can appear here.
            </p>
            <p className="mt-4 text-xs text-[#71717A]">
              Data source: {overview.data_source} · Reason: {humanize(overview.unavailable_reason)}
            </p>
          </section>
        ) : (
          <>
            <section className="mt-7 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <MetricCard label="Running now" value={counts?.running ?? null} detail="Currently marked running" />
              <MetricCard label="Completed" value={counts?.completed ?? null} detail={windowLabel} />
              <MetricCard label="Degraded" value={counts?.degraded ?? null} detail={windowLabel} />
              <MetricCard label="Failed" value={counts?.failed ?? null} detail={windowLabel} />
              <MetricCard label="Escalated" value={counts?.escalated ?? null} detail={windowLabel} />
            </section>

            <section className="mt-5 grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Pipeline activity</p>
                <p className="mt-2 text-2xl font-semibold tabular-nums">
                  {overview.total_runs_7d == null ? '—' : overview.total_runs_7d.toLocaleString('en-US')}
                </p>
                <p className="mt-1 text-xs text-[#71717A]">Recorded attempts in {windowLabel.toLowerCase()}</p>
                <p className="mt-4 text-xs text-[#71717A]">Last run: {formatDate(overview.last_run_at)}</p>
              </div>
              <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Measurement provenance</p>
                <p className="mt-2 text-sm text-[#E4E4E7]">{overview.data_source}</p>
                <p className="mt-2 text-xs text-[#71717A]">Observed: {formatDate(overview.observed_at)}</p>
                <p className="mt-1 text-xs text-[#71717A]">Counts come from durable run records, not estimated health probes.</p>
              </div>
            </section>

            <section className="mt-8">
              <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Live investigation</p>
                  <h2 className="mt-2 text-xl font-semibold">Recent operations</h2>
                  <p className="mt-1 text-xs text-[#71717A]">Each row opens the recorded stage timeline and separate delivery/CRM outcomes.</p>
                </div>
                <span className="text-xs text-[#71717A]">{operations?.length ?? 0} loaded · {windowLabel}</span>
              </div>

              <div className="overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
                {operationsUnavailable ? (
                  <p className="p-5 text-sm text-[#A1A1AA]">The operations list is temporarily unavailable. Overview counts are separate.</p>
                ) : operations && operations.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="min-w-[980px] w-full text-left">
                      <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-[0.15em] text-[#71717A]">
                        <tr>
                          <th className="px-4 py-3 font-semibold">Company / ticket</th>
                          <th className="px-4 py-3 font-semibold">Started</th>
                          <th className="px-4 py-3 font-semibold">Pipeline</th>
                          <th className="px-4 py-3 font-semibold">Run status</th>
                          <th className="px-4 py-3 font-semibold">Duration</th>
                          <th className="px-4 py-3 font-semibold">Customer delivery</th>
                          <th className="px-4 py-3 font-semibold">CRM sync</th>
                          <th className="px-4 py-3 font-semibold">Trace</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#3A3A40]">
                        {operations.map((operation) => (
                          <tr key={operation.run_id} className="hover:bg-white/[0.02]">
                            <td className="px-4 py-4">
                              <p className="max-w-[190px] truncate text-sm font-medium text-[#E4E4E7]">{operation.company_name}</p>
                              <p className="mt-1 font-mono text-[10px] text-[#71717A]">Ticket {operation.ticket_id.slice(0, 12)}</p>
                            </td>
                            <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(operation.started_at)}</td>
                            <td className="px-4 py-4">
                              <p className="text-xs text-[#E4E4E7]">{humanize(operation.pipeline_version)}</p>
                              <p className="mt-1 text-[10px] text-[#71717A]">{humanize(operation.channel)}</p>
                            </td>
                            <td className="px-4 py-4"><StatusText value={operation.status} /></td>
                            <td className="px-4 py-4 text-xs tabular-nums text-[#A1A1AA]">{formatDuration(operation.duration_ms)}</td>
                            <td className="px-4 py-4"><StatusText value={operation.delivery_status} /></td>
                            <td className="px-4 py-4"><StatusText value={operation.crm_push_status} /></td>
                            <td className="px-4 py-4">
                              <Link className="text-xs font-semibold text-[#E4E4E7] underline decoration-[#71717A] underline-offset-4 hover:text-white"
                                href={\`/admin/control-room/runs/\${encodeURIComponent(operation.run_id)}\`}>
                                Inspect run
                              </Link>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="p-8 text-center">
                    <p className="text-sm font-medium text-[#E4E4E7]">No recorded operations yet</p>
                    <p className="mt-2 text-xs text-[#71717A]">New ticket attempts appear after the ledger migration is applied and telemetry is active.</p>
                  </div>
                )}
              </div>
            </section>
          </>
        )}

        <section className="mt-8 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Operational safety</p>
              <p className="mt-2 text-sm text-[#E4E4E7]">Recovery actions are disabled.</p>
              <p className="mt-1 text-xs text-[#71717A]">Retry/replay will require idempotency, side-effect checks, authoritative verification and owner action audit.</p>
            </div>
            <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">
              {overview.mutations_enabled ? 'Mutations enabled by API' : 'Read-only mode'}
            </span>
          </div>
        </section>

        <p className="mt-8 border-t border-[#3A3A40] pt-5 text-xs leading-5 text-[#71717A]">
          This is a private platform-owner console. It records operational stage metadata without storing customer message
          bodies or claiming an external delivery/CRM action succeeded without an explicit result.
        </p>
      </div>
    </main>
  );
}
