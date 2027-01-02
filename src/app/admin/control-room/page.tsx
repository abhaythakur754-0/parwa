import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';
import RefreshControlRoom from './RefreshControlRoom';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type MetricCounts = { running: number; completed: number; degraded: number; failed: number; escalated: number };
type Overview = {
  access_scope: string; telemetry_status: 'available' | 'unavailable'; mode: string; data_source: string;
  window?: { days: number }; counts: MetricCounts | null; total_runs_7d: number | null; last_run_at: string | null;
  observed_at: string; mutations_enabled: boolean; unavailable_reason?: string;
  company_counts: { total: number; active: number } | null; active_users: number | null;
  ticket_counts: { received_7d: number; open_backlog: number; processing: number; reopened: number; needs_review: number } | null;
};
type Operation = {
  run_id: string; trace_id: string; company_name: string; ticket_id: string; selected_agent_id: string | null; channel: string; pipeline_version: string;
  status: string; started_at: string | null; duration_ms: number | null; delivery_status: string | null; crm_push_status: string | null;
};
type OperationsResponse = { telemetry_status: 'available' | 'unavailable'; items: Operation[] | null; total: number | null };

const first = (v: string | string[] | undefined) => Array.isArray(v) ? v[0] || '' : v || '';
const humanize = (v: string | null | undefined) => v ? v.replaceAll('_', ' ') : 'Not recorded';
const date = (v: string | null | undefined) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const duration = (v: number | null) => v == null ? '—' : v < 1000 ? String(v) + ' ms' : (v / 1000).toFixed(2) + ' s';

function Metric({ label, value, source }: { label: string; value: number | null | undefined; source: string }) {
  return <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
    <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">{label}</p>
    <p className="mt-3 text-3xl font-semibold tabular-nums text-[#E4E4E7]">{value == null ? '—' : value.toLocaleString('en-US')}</p>
    <p className="mt-2 text-xs text-[#71717A]">{source}</p>
  </article>;
}
function Status({ value }: { value: string | null }) {
  return <span className="text-xs uppercase tracking-wide text-[#A1A1AA]">{humanize(value)}</span>;
}

export default async function ControlRoomPage({ searchParams }: { searchParams: Promise<Params> }) {
  const p = await searchParams;
  const filters = {
    status: first(p.status), company: first(p.company), ticket_id: first(p.ticket_id), channel: first(p.channel),
    agent_id: first(p.agent_id), pipeline_version: first(p.pipeline_version), provider: first(p.provider),
    from: first(p.from), to: first(p.to),
  };
  const cookieStore = await cookies();
  const token = cookieStore.get('parwa_at')?.value;
  if (!token) redirect('/login');

  let overviewResponse: Response;
  try {
    overviewResponse = (await backendProxy('/api/admin/control-room/overview', { method: 'GET', authToken: token })).response;
  } catch { notFound(); }
  if (overviewResponse.status === 401) redirect('/login');
  if (overviewResponse.status === 403 || overviewResponse.status === 404) notFound();
  if (!overviewResponse.ok && overviewResponse.status !== 503) notFound();

  let overview: Overview;
  try { overview = await overviewResponse.json() as Overview; } catch { notFound(); }
  if (overview.access_scope !== 'platform_owner') notFound();

  let operations: Operation[] | null = null;
  let operationsTotal: number | null = null;
  let operationsUnavailable = false;
  if (overview.telemetry_status === 'available') {
    const query = new URLSearchParams({ page: '1', per_page: '25' });
    Object.entries(filters).forEach(([k, v]) => { if (v.trim()) query.set(k, v.trim()); });
    let response: Response | null = null;
    try {
      response = (await backendProxy('/api/admin/control-room/operations?' + query.toString(), { method: 'GET', authToken: token })).response;
    } catch { operationsUnavailable = true; }
    if (response) {
      if (response.status === 401) redirect('/login');
      if (response.status === 403 || response.status === 404) notFound();
      if (response.status === 503) operationsUnavailable = true;
      else if (response.ok) {
        try {
          const result = await response.json() as OperationsResponse;
          operations = result.telemetry_status === 'available' ? result.items : null;
          operationsTotal = result.telemetry_status === 'available' ? result.total : null;
          operationsUnavailable = result.telemetry_status !== 'available';
        } catch { operationsUnavailable = true; }
      } else operationsUnavailable = true;
    }
  }

  const ticket = overview.ticket_counts;
  const counts = overview.counts;
  const windowLabel = overview.window ? 'Last ' + overview.window.days + ' days' : 'Window unavailable';
  const hasFilters = Object.values(filters).some(v => v.trim());

  return <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-col gap-5 border-b border-[#3A3A40] pb-7 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#A1A1AA]">SHOBH / Platform operations</p>
          <h1 className="mt-3 font-anton text-4xl tracking-wide sm:text-5xl">Control Room</h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-[#A1A1AA]">Owner-only operating view for ticket processing, pipeline execution and customer delivery.</p>
        </div>
        <div className="flex flex-col items-start gap-3 sm:items-end">
          <div className="flex flex-wrap gap-2 text-xs font-semibold uppercase tracking-wider">
            <span className="rounded-full border border-[#71717A] px-3 py-2">Platform owner</span>
            <span className="rounded-full border border-[#71717A] px-3 py-2">{humanize(overview.mode)}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Link href="/admin/control-room/agents" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Agent monitoring</Link>
            <Link href="/admin/control-room/insights" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Platform insights</Link>
            <Link href="/admin/control-room/quality" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Quality & evaluations</Link>
            <Link href="/admin/control-room/models" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Models & AI providers</Link>
            <Link href="/admin/control-room/integrations" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Integrations & channels</Link>
            <Link href="/admin/control-room/companies" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Companies & accounts</Link>
            <Link href="/admin/control-room/infrastructure" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Infrastructure & queues</Link>
            <Link href="/admin/control-room/configuration" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Platform configuration</Link>
            <Link href="/admin/control-room/incidents" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Incidents & recovery</Link>
            <Link href="/admin/control-room/usage" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Usage & cost</Link>
            <Link href="/admin/control-room/audit" className="rounded-md border border-[#71717A] px-3 py-2 text-xs font-semibold text-[#E4E4E7] hover:bg-[#3A3A40]">Security & audit</Link>
            <RefreshControlRoom />
          </div>
        </div>
      </header>

      {overview.telemetry_status !== 'available' ? <section className="mt-8 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Platform reader unavailable</p>
        <h2 className="mt-2 text-xl font-semibold">Metrics are unknown, not zero</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#A1A1AA]">The dedicated read-only platform database connection is not configured or could not be verified. Configure the Control Room reader role before cross-company metrics can be displayed.</p>
        <p className="mt-4 text-xs text-[#71717A]">Source: {overview.data_source} · Reason: {humanize(overview.unavailable_reason)}</p>
      </section> : <>
        <section className="mt-7">
          <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Customer operations · observed {date(overview.observed_at)}</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Active companies" value={overview.company_counts?.active} source="companies.subscription_status = active" />
            <Metric label="Total companies" value={overview.company_counts?.total} source="companies.id · all tenant records" />
            <Metric label="Active users" value={overview.active_users} source="users.is_active = true" />
            <Metric label="Tickets received" value={ticket?.received_7d} source="tickets.created_at · last 7 days" />
            <Metric label="Open backlog" value={ticket?.open_backlog} source="Not resolved or closed" />
            <Metric label="Processing" value={ticket?.processing} source="Processing / in-progress status" />
            <Metric label="Reopened" value={ticket?.reopened} source="tickets.status = reopened" />
            <Metric label="Needs review" value={ticket?.needs_review} source="Awaiting human / review status" />
          </div>
        </section>

        <section className="mt-7">
          <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Pipeline activity · {windowLabel}</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Metric label="Running now" value={counts?.running} source="Run status = running" />
            <Metric label="Completed" value={counts?.completed} source={windowLabel} />
            <Metric label="Degraded" value={counts?.degraded} source={windowLabel} />
            <Metric label="Failed" value={counts?.failed} source={windowLabel} />
            <Metric label="Escalated" value={counts?.escalated} source={windowLabel} />
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">Recorded run attempts</p>
              <p className="mt-2 text-2xl font-semibold tabular-nums">{overview.total_runs_7d == null ? '—' : overview.total_runs_7d.toLocaleString('en-US')}</p>
              <p className="mt-1 text-xs text-[#71717A]">Last run: {date(overview.last_run_at)}</p>
            </article>
            <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">Measurement provenance</p>
              <p className="mt-2 text-sm">{overview.data_source}</p>
              <p className="mt-1 text-xs text-[#71717A]">Observed: {date(overview.observed_at)} · Database-derived counts.</p>
            </article>
          </div>
        </section>

        <section className="mt-8 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
          <div className="mb-4">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Live operations</p>
            <h2 className="mt-2 text-xl font-semibold">Filter execution records</h2>
            <p className="mt-1 text-xs text-[#71717A]">Refreshes every 15 seconds while this page is visible. Date/time fields use UTC.</p>
          </div>
          <form method="get" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="text-xs text-[#A1A1AA]">Company name or ID<input name="company" defaultValue={filters.company} placeholder="Company / UUID" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">Ticket ID<input name="ticket_id" defaultValue={filters.ticket_id} placeholder="Ticket ID" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">Run status<select name="status" defaultValue={filters.status} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
              <option value="">All statuses</option><option value="running">Running</option><option value="completed">Completed</option><option value="degraded">Degraded</option><option value="failed">Failed</option><option value="escalated">Escalated</option><option value="cancelled">Cancelled</option>
            </select></label>
            <label className="text-xs text-[#A1A1AA]">Channel<input name="channel" defaultValue={filters.channel} placeholder="email, webchat…" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">Agent ID<input name="agent_id" defaultValue={filters.agent_id} placeholder="Agent ID" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">Pipeline version<input name="pipeline_version" defaultValue={filters.pipeline_version} placeholder="v2" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">Provider<input name="provider" defaultValue={filters.provider} placeholder="Provider name" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">From (UTC)<input type="datetime-local" name="from" defaultValue={filters.from} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <label className="text-xs text-[#A1A1AA]">To (UTC)<input type="datetime-local" name="to" defaultValue={filters.to} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" /></label>
            <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-4">
              <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply filters</button>
              <Link href="/admin/control-room" className="rounded-md border border-[#3A3A40] px-4 py-2 text-xs text-[#A1A1AA] hover:bg-[#3A3A40]">Clear</Link>
            </div>
          </form>
        </section>

        <section className="mt-8">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div><p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Live investigation</p><h2 className="mt-2 text-xl font-semibold">Recent operations</h2><p className="mt-1 text-xs text-[#71717A]">Open a run to inspect its timeline and independent delivery / CRM results.</p></div>
            <span className="text-xs text-[#71717A]">{operationsUnavailable || operations === null ? 'Unavailable' : String(operationsTotal ?? operations.length) + ' matches · ' + operations.length + ' loaded'}</span>
          </div>
          <div className="overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
            {operationsUnavailable ? <p className="p-5 text-sm text-[#A1A1AA]">The operations list is temporarily unavailable. Overview metrics are separate.</p>
              : operations && operations.length ? <div className="overflow-x-auto"><table className="min-w-[980px] w-full text-left">
                <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-[0.15em] text-[#71717A]"><tr>
                  <th className="px-4 py-3">Company / ticket</th><th className="px-4 py-3">Agent</th><th className="px-4 py-3">Started</th><th className="px-4 py-3">Pipeline</th><th className="px-4 py-3">Run status</th><th className="px-4 py-3">Duration</th><th className="px-4 py-3">Customer delivery</th><th className="px-4 py-3">CRM sync</th><th className="px-4 py-3">Trace</th>
                </tr></thead>
                <tbody className="divide-y divide-[#3A3A40]">{operations.map(item => <tr key={item.run_id} className="hover:bg-white/[0.02]">
                  <td className="px-4 py-4"><p className="max-w-[190px] truncate text-sm font-medium">{item.company_name}</p><p className="mt-1 font-mono text-[10px] text-[#71717A]">Ticket {item.ticket_id.slice(0, 12)}</p></td>
                  <td className="px-4 py-4 font-mono text-[10px] text-[#A1A1AA]">{item.selected_agent_id ? item.selected_agent_id.slice(0, 12) : 'Not recorded'}</td>
                  <td className="px-4 py-4 text-xs text-[#A1A1AA]">{date(item.started_at)}</td><td className="px-4 py-4"><p className="text-xs">{humanize(item.pipeline_version)}</p><p className="mt-1 text-[10px] text-[#71717A]">{humanize(item.channel)}</p></td>
                  <td className="px-4 py-4"><Status value={item.status} /></td><td className="px-4 py-4 text-xs tabular-nums text-[#A1A1AA]">{duration(item.duration_ms)}</td>
                  <td className="px-4 py-4"><Status value={item.delivery_status} /></td><td className="px-4 py-4"><Status value={item.crm_push_status} /></td>
                  <td className="px-4 py-4"><Link className="text-xs font-semibold underline decoration-[#71717A] underline-offset-4" href={'/admin/control-room/runs/' + encodeURIComponent(item.run_id)}>Inspect run</Link></td>
                </tr>)}</tbody></table></div>
              : <div className="p-8 text-center"><p className="text-sm font-medium">{hasFilters ? 'No runs match these filters' : 'No recorded operations yet'}</p><p className="mt-2 text-xs text-[#71717A]">{hasFilters ? 'Adjust or clear the filters to see other recorded attempts.' : 'New attempts appear after the ledger migration is applied and pipeline telemetry is active.'}</p></div>}
          </div>
        </section>
      </>}

      <section className="mt-8 rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Operational safety</p><p className="mt-2 text-sm">Recovery actions remain disabled.</p><p className="mt-1 text-xs text-[#71717A]">Retry/replay require idempotency, side-effect checks, verified outcomes and an owner audit trail.</p></div><span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only mode</span></div>
      </section>
      <p className="mt-8 border-t border-[#3A3A40] pt-5 text-xs leading-5 text-[#71717A]">Private platform-owner console. Telemetry stores operational metadata only; customer message bodies and prompts are excluded. A completed pipeline run is not proof of customer delivery or CRM synchronization.</p>
    </div>
  </main>;
}
