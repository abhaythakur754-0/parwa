import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type Agent = {
  agent_id: string;
  company_id: string;
  company_name: string;
  name: string;
  variant: string;
  status: string;
  role: string | null;
  domain: string | null;
  tool_status: string | null;
  approval_required: boolean;
  executions_7d: {
    total: number;
    completed: number;
    failed: number;
    running: number;
    sample_count: number;
    average_latency_ms: number | null;
  };
  runtime_health: 'not_instrumented' | string;
};
type AgentResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  observed_at?: string;
  unavailable_reason?: string;
  summary: { total: number; active: number } | null;
  items: Agent[] | null;
  total: number | null;
  mutations_enabled: boolean;
};
const first = (v: string | string[] | undefined) => Array.isArray(v) ? v[0] || '' : v || '';
const date = (v?: string) => {
  if (!v) return '—';
  const parsed = new Date(v);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const duration = (v: number | null) => v == null ? '—' : v < 1000 ? String(Math.round(v)) + ' ms' : (v / 1000).toFixed(2) + ' s';
const humanize = (v: string | null | undefined) => v ? v.replaceAll('_', ' ') : 'Not recorded';

export default async function ControlRoomAgentsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const p = await searchParams;
  const company = first(p.company);
  const status = first(p.status);
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  const query = new URLSearchParams({ page: '1', per_page: '100' });
  if (company.trim()) query.set('company', company.trim());
  if (status.trim()) query.set('status', status.trim());

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/agents?' + query.toString(), {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: AgentResponse;
  try {
    payload = await response.json() as AgentResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const items = payload.telemetry_status === 'available' ? payload.items || [] : [];
  const active = payload.summary?.active ?? null;
  const total = payload.summary?.total ?? null;

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Agent monitoring</h1>
            <p className="mt-2 text-sm text-[#A1A1AA]">Cross-company agent inventory and recorded execution activity. Runtime health remains unknown until a real heartbeat exists.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        {payload.telemetry_status !== 'available' ? (
          <section className="mt-8 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Platform reader unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Agent inventory is unknown, not empty</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform database connection is not configured or could not be verified.</p>
            <p className="mt-3 text-xs text-[#71717A]">Source: {payload.data_source} · Reason: {humanize(payload.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7 grid gap-3 sm:grid-cols-2">
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">Configured agents</p>
                <p className="mt-2 text-3xl font-semibold tabular-nums">{total == null ? '—' : total.toLocaleString('en-US')}</p>
                <p className="mt-1 text-xs text-[#71717A]">Source: agents table</p>
              </article>
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">Stored active status</p>
                <p className="mt-2 text-3xl font-semibold tabular-nums">{active == null ? '—' : active.toLocaleString('en-US')}</p>
                <p className="mt-1 text-xs text-[#71717A]">Configured status, not a runtime health signal</p>
              </article>
            </section>

            <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
              <form method="get" className="flex flex-wrap items-end gap-3">
                <label className="min-w-[220px] text-xs text-[#A1A1AA]">Company name or ID
                  <input name="company" defaultValue={company} placeholder="Filter company" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
                </label>
                <label className="min-w-[180px] text-xs text-[#A1A1AA]">Stored agent status
                  <select name="status" defaultValue={status} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                    <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option><option value="paused">Paused</option><option value="completed">Completed</option>
                  </select>
                </label>
                <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply</button>
                <Link href="/admin/control-room/agents" className="rounded-md border border-[#3A3A40] px-4 py-2 text-xs text-[#A1A1AA] hover:bg-[#3A3A40]">Clear</Link>
                <span className="text-xs text-[#71717A]">Observed: {date(payload.observed_at)} · {payload.data_source}</span>
              </form>
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="overflow-x-auto">
                <table className="min-w-[1100px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr><th className="px-4 py-3">Company / agent</th><th className="px-4 py-3">Role / domain</th><th className="px-4 py-3">Stored status</th><th className="px-4 py-3">Tool status</th><th className="px-4 py-3">Approval gate</th><th className="px-4 py-3">Runs · 7d</th><th className="px-4 py-3">Average latency</th><th className="px-4 py-3">Runtime health</th><th className="px-4 py-3">History</th></tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {items.map(agent => (
                      <tr key={agent.agent_id}>
                        <td className="px-4 py-4"><p className="text-sm font-medium">{agent.company_name}</p><p className="mt-1 text-xs text-[#A1A1AA]">{agent.name}</p><p className="mt-1 font-mono text-[10px] text-[#71717A]">{agent.agent_id}</p></td>
                        <td className="px-4 py-4 text-xs"><p>{humanize(agent.role)}</p><p className="mt-1 text-[10px] text-[#71717A]">{humanize(agent.domain)}</p></td>
                        <td className="px-4 py-4 text-xs">{humanize(agent.status)}</td>
                        <td className="px-4 py-4 text-xs">{humanize(agent.tool_status)}</td>
                        <td className="px-4 py-4 text-xs">{agent.approval_required ? 'Required' : 'Not required'}</td>
                        <td className="px-4 py-4 text-xs tabular-nums"><p>{agent.executions_7d.total} total</p><p className="mt-1 text-[#A1A1AA]">{agent.executions_7d.completed} completed · {agent.executions_7d.failed} failed · {agent.executions_7d.running} running</p><p className="mt-1 text-[10px] text-[#71717A]">{agent.executions_7d.sample_count} attributed samples</p></td>
                        <td className="px-4 py-4 text-xs tabular-nums">{duration(agent.executions_7d.average_latency_ms)}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">Not instrumented</td>
                        <td className="px-4 py-4"><Link href={'/admin/control-room?agent_id=' + encodeURIComponent(agent.agent_id)} className="text-xs underline underline-offset-4">View runs</Link></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {items.length === 0 ? <p className="p-8 text-center text-sm text-[#A1A1AA]">No configured agents match these filters.</p> : null}
            </section>
          </>
        )}
        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">Agent actions are disabled.</p>
          <p className="mt-1 text-xs text-[#71717A]">Pause/resume controls require a dedicated audited backend action, explicit scope preview and post-action verification. Runtime health remains unavailable until agent heartbeats are instrumented.</p>
        </section>
      </div>
    </main>
  );
}
