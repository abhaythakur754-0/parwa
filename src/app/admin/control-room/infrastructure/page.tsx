import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Probe = {
  status: string;
  latency_ms: number | null;
  error_type?: string;
  reason?: string;
};
type CeleryProbe = {
  broker_status: string;
  broker_latency_ms: number | null;
  worker_status: string;
  worker_count: number | null;
  error_type?: string;
};
type JarvisQueue = {
  total: number;
  status_counts: Record<string, number>;
  pending: number;
  processing: number;
  completed: number;
  failed: number;
  retry_count_total: number;
  oldest_pending_age_seconds: number | null;
  oldest_processing_age_seconds: number | null;
  measurement: string;
};
type TicketPipeline = {
  window_days: number;
  run_count: number;
  status_counts: Record<string, number>;
  currently_running: number;
  oldest_running_age_seconds: number | null;
  last_run_started_at: string | null;
  measurement: string;
};
type InfrastructureResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'partial' | 'unavailable';
  data_source: string;
  observed_at?: string;
  service_probes: {
    database_reader: Probe;
    redis: Probe;
    celery: CeleryProbe;
  };
  queue_metrics: {
    status: 'available' | 'unavailable';
    data: { jarvis_message_queue: JarvisQueue; ticket_pipeline: TicketPipeline } | null;
    unavailable_reason: string | null;
  };
  limitations: {
    uptime_history: string;
    host_resources: string;
    dead_letter_queue: string;
    celery_queue_depth: string;
  };
  privacy_note: string;
  mutations_enabled: boolean;
};
const formatDate = (value?: string | null) => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const formatNumber = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US');
const formatLatency = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US', { maximumFractionDigits: 2 }) + ' ms';
const formatAge = (value: number | null | undefined) => {
  if (value == null) return '—';
  if (value < 60) return value + ' sec';
  if (value < 3600) return Math.floor(value / 60) + ' min';
  if (value < 86400) return Math.floor(value / 3600) + ' hr ' + Math.floor((value % 3600) / 60) + ' min';
  return Math.floor(value / 86400) + ' days';
};
const humanize = (value: string | null | undefined) => value ? value.replaceAll('_', ' ') : 'Not recorded';

function Metric({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return (
    <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
      <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">{label}</p>
      <p className="mt-3 text-3xl font-semibold tabular-nums text-[#E4E4E7]">{value}</p>
      <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
    </article>
  );
}

function ProbeCard({ title, status, detail }: { title: string; status: string; detail: string }) {
  const failed = status === 'unavailable' || status === 'unhealthy' || status === 'unreachable';
  return (
    <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">{title}</p>
        <span className="rounded-full border border-[#71717A] px-2 py-1 text-[10px] uppercase tracking-wider text-[#A1A1AA]">{humanize(status)}</span>
      </div>
      <p className="mt-3 text-sm text-[#E4E4E7]">{detail}</p>
      {failed ? <p className="mt-2 text-[10px] text-[#71717A]">The latest probe could not confirm availability.</p> : null}
    </article>
  );
}

export default async function ControlRoomInfrastructurePage() {
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/infrastructure', {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: InfrastructureResponse;
  try {
    payload = await response.json() as InfrastructureResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const probes = payload.service_probes;
  const queues = payload.queue_metrics.data;
  const jarvis = queues?.jarvis_message_queue;
  const pipeline = queues?.ticket_pipeline;

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Infrastructure & queues</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Point-in-time database, Redis and Celery probes, plus durable Jarvis queue and ticket pipeline counts. No placeholder uptime or host-resource estimates.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <section className="mt-7 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">Current probe snapshot</p>
            <p className="mt-1 text-sm text-[#E4E4E7]">{formatDate(payload.observed_at)}</p>
            <p className="mt-1 text-xs text-[#71717A]">{payload.data_source}</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">{humanize(payload.telemetry_status)}</span>
        </section>

        <section className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <ProbeCard title="Platform database" status={probes.database_reader.status} detail={'Read-only SELECT 1 · ' + formatLatency(probes.database_reader.latency_ms)} />
          <ProbeCard title="Redis" status={probes.redis.status} detail={'PING · ' + formatLatency(probes.redis.latency_ms)} />
          <ProbeCard title="Celery broker" status={probes.celery.broker_status} detail={'Broker check · ' + formatLatency(probes.celery.broker_latency_ms)} />
        </section>

        <section className="mt-3 grid gap-3 sm:grid-cols-2">
          <Metric label="Celery worker discovery" value={humanize(probes.celery.worker_status)} detail={probes.celery.worker_count == null ? 'Worker count unavailable' : formatNumber(probes.celery.worker_count) + ' workers returned by Celery inspect'} />
          <Metric label="Durable queue ledger" value={humanize(payload.queue_metrics.status)} detail={jarvis ? formatNumber(jarvis.total) + ' Jarvis queue rows · stored in PostgreSQL' : 'Queue metrics are unknown until the platform reader is available'} />
        </section>

        {payload.queue_metrics.status !== 'available' || !queues ? (
          <section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Queue metrics unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Queue state is unknown, not zero</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader could not provide durable queue counts.</p>
            <p className="mt-2 text-xs text-[#71717A]">{humanize(payload.queue_metrics.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold">Jarvis message queue</h2>
                  <p className="mt-1 text-xs text-[#71717A]">Durable message rows grouped by stored state. Payload and worker identity fields are not read.</p>
                </div>
                <span className="text-xs text-[#71717A]">{humanize(jarvis?.measurement)}</span>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <Metric label="Pending" value={formatNumber(jarvis?.pending)} detail={'Oldest ' + formatAge(jarvis?.oldest_pending_age_seconds)} />
                <Metric label="Processing" value={formatNumber(jarvis?.processing)} detail={'Oldest ' + formatAge(jarvis?.oldest_processing_age_seconds)} />
                <Metric label="Completed" value={formatNumber(jarvis?.completed)} detail="Stored completed rows" />
                <Metric label="Failed" value={formatNumber(jarvis?.failed)} detail="Stored failed rows" />
                <Metric label="Retry count" value={formatNumber(jarvis?.retry_count_total)} detail="Sum of stored retry_count" />
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                {Object.entries(jarvis?.status_counts || {}).map(([status, count]) => (
                  <span key={status} className="rounded border border-[#71717A] px-2 py-1 text-[10px] text-[#A1A1AA]">{humanize(status)}: {formatNumber(count)}</span>
                ))}
              </div>
            </section>

            <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold">Ticket pipeline execution ledger</h2>
                  <p className="mt-1 text-xs text-[#71717A]">Durable attempts started in the last {pipeline?.window_days ?? 7} days, plus current running count.</p>
                </div>
                <span className="text-xs text-[#71717A]">{humanize(pipeline?.measurement)}</span>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Runs · 7d" value={formatNumber(pipeline?.run_count)} detail="Recorded pipeline attempts" />
                <Metric label="Currently running" value={formatNumber(pipeline?.currently_running)} detail={'Oldest ' + formatAge(pipeline?.oldest_running_age_seconds)} />
                <Metric label="Last run started" value={formatDate(pipeline?.last_run_started_at)} detail="Latest durable start timestamp" />
                <Metric label="Status groups" value={formatNumber(Object.keys(pipeline?.status_counts || {}).length)} detail="Stored run status values" />
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                {Object.entries(pipeline?.status_counts || {}).map(([status, count]) => (
                  <span key={status} className="rounded border border-[#71717A] px-2 py-1 text-[10px] text-[#A1A1AA]">{humanize(status)}: {formatNumber(count)}</span>
                ))}
              </div>
            </section>
          </>
        )}

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">What this screen does not claim</p>
          <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
            <p>{payload.limitations.uptime_history}</p>
            <p>{payload.limitations.host_resources}</p>
            <p>{payload.limitations.dead_letter_queue}</p>
            <p>{payload.limitations.celery_queue_depth}</p>
            <p>{payload.privacy_note}</p>
          </div>
        </section>
      </div>
    </main>
  );
}
