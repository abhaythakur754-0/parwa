import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

interface OperationRun {
  run_id: string;
  trace_id: string;
  company_id: string;
  ticket_id: string;
  selected_agent_id: string | null;
  channel: string;
  variant_tier: string | null;
  pipeline_version: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  final_ticket_status: string | null;
  delivery_status: string | null;
  crm_push_status: string | null;
  safe_summary: Record<string, unknown>;
}
interface OperationEvent {
  event_id: string;
  event_type: string;
  component_type: string;
  component_name: string;
  stage_name: string | null;
  provider: string | null;
  model: string | null;
  tool: string | null;
  attempt_number: number;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  error_code: string | null;
  redacted_error_summary: string | null;
  safe_metadata: Record<string, unknown>;
}
interface OperationDetailResponse {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  run: OperationRun | null;
  events: OperationEvent[] | null;
}

function humanize(value: string | null | undefined): string {
  return value ? value.replaceAll('_', ' ') : 'Not recorded';
}
function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? '—' : date.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}
function formatDuration(value: number | null): string {
  if (value === null || value === undefined) return '—';
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;
}
function Outcome({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="rounded-lg border border-[#3A3A40] bg-[#303036] p-4">
      <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[#71717A]">{label}</p>
      <p className="mt-2 text-sm font-medium text-[#E4E4E7]">{humanize(value)}</p>
    </div>
  );
}
function safeMetadataEntries(metadata: Record<string, unknown>) {
  return Object.entries(metadata).filter(([, value]) =>
    value !== null && value !== undefined &&
    ['string', 'number', 'boolean'].includes(typeof value)
  );
}

export default async function ControlRoomRunPage({
  params,
}: {
  params: Promise<{ runId: string }>;
}) {
  const { runId } = await params;
  const cookieStore = await cookies();
  const accessToken = cookieStore.get('parwa_at')?.value;
  if (!accessToken) redirect('/login');

  let response: Response;
  try {
    const upstream = await backendProxy(
      `/api/admin/control-room/runs/${encodeURIComponent(runId)}`,
      { method: 'GET', authToken: accessToken },
    );
    response = upstream.response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: OperationDetailResponse;
  try {
    payload = (await response.json()) as OperationDetailResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-6xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">
          ← Control Room
        </Link>
        <header className="mt-6 border-b border-[#3A3A40] pb-6">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">Pipeline trace</p>
          <h1 className="mt-2 font-anton text-3xl tracking-wide sm:text-4xl">Run investigation</h1>
          <p className="mt-3 break-all font-mono text-xs text-[#71717A]">{runId}</p>
        </header>

        {payload.telemetry_status === 'unavailable' || !payload.run ? (
          <section className="mt-8 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Trace unavailable</p>
            <p className="mt-2 text-sm text-[#A1A1AA]">
              The backend authenticated this owner session, but could not retrieve the durable operation trace.
              The run is not being treated as missing or resolved.
            </p>
          </section>
        ) : (
          <>
            <section className="mt-7 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Outcome label="Run status" value={payload.run.status} />
              <Outcome label="Ticket status" value={payload.run.final_ticket_status} />
              <Outcome label="Customer delivery" value={payload.run.delivery_status} />
              <Outcome label="CRM sync" value={payload.run.crm_push_status} />
            </section>

            <section className="mt-5 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
              <h2 className="text-sm font-semibold text-[#E4E4E7]">Run context</h2>
              <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Company ID</p><p className="mt-1 break-all text-sm text-[#E4E4E7]">{payload.run.company_id}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Ticket ID</p><p className="mt-1 break-all font-mono text-xs text-[#E4E4E7]">{payload.run.ticket_id}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Channel / pipeline</p><p className="mt-1 text-sm text-[#E4E4E7]">{humanize(payload.run.channel)} / {humanize(payload.run.pipeline_version)}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Selected agent ID</p><p className="mt-1 break-all font-mono text-xs text-[#E4E4E7]">{payload.run.selected_agent_id || 'Not recorded'}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Duration</p><p className="mt-1 text-sm tabular-nums text-[#E4E4E7]">{formatDuration(payload.run.duration_ms)}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Started</p><p className="mt-1 text-sm text-[#E4E4E7]">{formatDate(payload.run.started_at)}</p></div>
                <div><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Completed</p><p className="mt-1 text-sm text-[#E4E4E7]">{formatDate(payload.run.completed_at)}</p></div>
                <div className="sm:col-span-2"><p className="text-[10px] uppercase tracking-wider text-[#71717A]">Trace ID</p><p className="mt-1 break-all font-mono text-xs text-[#A1A1AA]">{payload.run.trace_id}</p></div>
              </div>
            </section>

            <section className="mt-8">
              <div className="mb-4">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Execution sequence</p>
                <h2 className="mt-2 text-xl font-semibold">Recorded events ({payload.events?.length ?? 0})</h2>
                <p className="mt-1 text-xs text-[#71717A]">Approved operational metadata only; no customer messages or prompts.</p>
              </div>
              {payload.events && payload.events.length > 0 ? (
                <div className="space-y-3">
                  {payload.events.map((event, index) => (
                    <article key={event.event_id} className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="flex items-start gap-3">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#71717A] text-xs tabular-nums text-[#A1A1AA]">{index + 1}</span>
                          <div>
                            <h3 className="text-sm font-semibold text-[#E4E4E7]">{humanize(event.component_name)} · {humanize(event.event_type)}</h3>
                            <p className="mt-1 text-xs text-[#71717A]">{humanize(event.component_type)} / {humanize(event.stage_name)}</p>
                          </div>
                        </div>
                        <div className="text-right">
                          <p className="text-xs uppercase tracking-wider text-[#A1A1AA]">{humanize(event.status)}</p>
                          <p className="mt-1 text-[10px] tabular-nums text-[#71717A]">{formatDuration(event.duration_ms)}</p>
                        </div>
                      </div>
                      <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-xs text-[#A1A1AA]">
                        <span>Started: {formatDate(event.started_at)}</span>
                        <span>Finished: {formatDate(event.completed_at)}</span>
                        {event.provider && <span>Provider: {event.provider}</span>}
                        {event.model && <span>Model: {event.model}</span>}
                        {event.tool && <span>Tool: {event.tool}</span>}
                        {event.attempt_number > 1 && <span>Attempt: {event.attempt_number}</span>}
                      </div>
                      {(event.error_code || event.redacted_error_summary) && (
                        <p className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-xs text-amber-200">
                          {event.error_code || event.redacted_error_summary}
                        </p>
                      )}
                      {safeMetadataEntries(event.safe_metadata).length > 0 && (
                        <div className="mt-4 flex flex-wrap gap-2">
                          {safeMetadataEntries(event.safe_metadata).map(([key, value]) => (
                            <span key={key} className="rounded-md border border-[#3A3A40] px-2 py-1 text-[10px] text-[#A1A1AA]">
                              {humanize(key)}: <strong className="font-medium text-[#E4E4E7]">{String(value)}</strong>
                            </span>
                          ))}
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-[#3A3A40] bg-[#303036] p-8 text-center text-sm text-[#A1A1AA]">
                  No stage events were recorded for this run.
                </div>
              )}
            </section>
          </>
        )}
        <p className="mt-8 border-t border-[#3A3A40] pt-5 text-xs text-[#71717A]">
          This trace is an operational record, not a conversation transcript.
        </p>
      </div>
    </main>
  );
}
