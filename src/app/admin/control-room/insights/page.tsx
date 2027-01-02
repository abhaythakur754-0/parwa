import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';
import type { ReactNode } from 'react';

export const dynamic = 'force-dynamic';

type UsageRow = {
  provider: string; model: string; status: string; requests: number;
  input_tokens: number; output_tokens: number; average_latency_ms: number | null;
};
type InsightPayload = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  observed_at?: string;
  window?: { days: number };
  unavailable_reason?: string;
  data_sources?: Record<string, string>;
  model_usage?: { sample_count: number; group_limit: number; groups_returned: number; truncated: boolean; items: UsageRow[] };
  quality?: { sample_count: number; average_scores: Record<string, number | null>; scoring_method: string };
  agents?: { measurement: string; health_status: string; items: Array<{variant: string; configured_status: string | null; agent_count: number; capacity_used: number; capacity_max: number; tickets_resolved_counter: number}> };
  integrations?: { measurement: string; items: Array<{type: string; stored_status: string | null; count: number; last_sync_recorded_at: string | null; last_configuration_update: string | null}> };
  audit?: { sample_count: number; items: Array<{id: string; company_name: string; actor_id: string | null; actor_type: string; action: string; resource_type: string | null; resource_id: string | null; created_at: string | null}> };
  billing?: { measurement: string; items: Array<{currency: string | null; status: string; transaction_type: string; transaction_count: number; recorded_amount: string | null}>; revenue_or_margin: string };
  provider_availability?: {status: string; note: string};
  ai_costs?: {status: string; note: string};
  durable_incidents?: {status: string; note: string};
};

const number = (v: number | null | undefined) => v == null ? '—' : v.toLocaleString('en-US');
const date = (v: string | null | undefined) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-GB', {dateStyle:'medium',timeStyle:'short'});
};
const title = (s: string | null | undefined) => s ? s.replaceAll('_',' ') : 'Not recorded';

function Metric({label,value,detail}:{label:string;value:string;detail:string}) {
  return <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
    <p className="text-[11px] font-semibold uppercase tracking-[0.15em] text-[#A1A1AA]">{label}</p>
    <p className="mt-3 text-2xl font-semibold tabular-nums text-[#E4E4E7]">{value}</p>
    <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
  </article>;
}
function Section({label,children}:{label:string;children:ReactNode}) {
  return <section className="mt-7"><h2 className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">{label}</h2>{children}</section>;
}
function Unavailable({label,note}:{label:string;note:string}) {
  return <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
    <p className="text-sm font-semibold text-[#E4E4E7]">{label}</p>
    <p className="mt-2 text-xs text-[#A1A1AA]">{note}</p>
    <p className="mt-3 text-[10px] uppercase tracking-wider text-[#71717A]">Not instrumented</p>
  </article>;
}

export default async function ControlRoomInsightsPage() {
  const cookieStore = await cookies();
  const token = cookieStore.get('parwa_at')?.value;
  if (!token) redirect('/login');

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/insights?days=7', {
      method:'GET', authToken:token,
    })).response;
  } catch { notFound(); }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let data: InsightPayload;
  try { data = await response.json() as InsightPayload; } catch { notFound(); }
  if (data.access_scope !== 'platform_owner') notFound();

  const available = data.telemetry_status === 'available';
  return <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[#3A3A40] pb-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#A1A1AA]">SHOBH / Control Room</p>
          <h1 className="mt-3 font-anton text-4xl tracking-wide sm:text-5xl">Platform Insights</h1>
          <p className="mt-3 text-sm text-[#A1A1AA]">Durable usage, quality, account operations and administrative records.</p>
          <p className="mt-2 text-xs text-[#71717A]">Seven-day window where applicable · Observed {date(data.observed_at)}</p>
        </div>
        <Link href="/admin/control-room" className="rounded-md border border-[#71717A] px-3 py-2 text-xs text-[#E4E4E7] hover:bg-[#3A3A40]">Back to Command Center</Link>
      </header>

      {!available ? <section className="mt-8 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
        <p className="text-xs font-semibold uppercase tracking-wider text-amber-300">Platform reader unavailable</p>
        <h2 className="mt-2 text-xl font-semibold">Insights are unknown, not empty</h2>
        <p className="mt-2 text-sm text-[#A1A1AA]">Configure and verify the read-only platform reader before these cross-company records can be queried.</p>
        <p className="mt-3 text-xs text-[#71717A]">Reason: {title(data.unavailable_reason || 'unavailable')}</p>
      </section> : <>
        <Section label="AI model usage">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.model_usage} · {number(data.model_usage?.sample_count)} recorded requests · Durable usage, not a live provider probe. Showing up to {number(data.model_usage?.group_limit)} provider/model/status groups.</p>
          <div className="overflow-x-auto rounded-xl border border-[#3A3A40] bg-[#303036]">
            <table className="min-w-[850px] w-full text-left text-sm">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]"><tr>
                <th className="px-4 py-3">Provider / model</th><th className="px-4 py-3">Requests</th><th className="px-4 py-3">Recorded status</th><th className="px-4 py-3">Input tokens</th><th className="px-4 py-3">Output tokens</th><th className="px-4 py-3">Average latency</th>
              </tr></thead>
              <tbody className="divide-y divide-[#3A3A40]">{(data.model_usage?.items || []).map((item,i)=><tr key={item.provider+'-'+item.model+'-'+i}>
                <td className="px-4 py-3"><p className="font-medium">{item.provider}</p><p className="mt-1 text-xs text-[#71717A]">{item.model}</p></td>
                <td className="px-4 py-3 tabular-nums">{number(item.requests)}</td>
                <td className="px-4 py-3 tabular-nums">{title(item.status)}</td>
                <td className="px-4 py-3 tabular-nums">{number(item.input_tokens)}</td>
                <td className="px-4 py-3 tabular-nums">{number(item.output_tokens)}</td>
                <td className="px-4 py-3 tabular-nums">{item.average_latency_ms == null ? '—' : Math.round(item.average_latency_ms)+' ms'}</td>
              </tr>)}</tbody>
            </table>
            {!data.model_usage?.items.length ? <p className="p-5 text-sm text-[#A1A1AA]">No model-usage rows were recorded in this window.</p> : null}
            {data.model_usage?.truncated ? <p className="border-t border-[#3A3A40] p-3 text-xs text-[#A1A1AA]">The provider/model/status group list is truncated at the configured limit; the total request sample count still covers the full time window.</p> : null}
          </div>
        </Section>

        <Section label="Quality evaluation records">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.quality} · {number(data.quality?.sample_count)} scored records. Score methodology is not identified by the table schema.</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {Object.entries(data.quality?.average_scores || {}).map(([k,v])=><Metric key={k} label={'Average '+k} value={v == null ? '—' : v.toFixed(1)} detail="Stored average · recorded QA rows" />)}
          </div>
          <p className="mt-2 text-xs text-[#71717A]">{data.quality?.scoring_method}</p>
        </Section>

        <Section label="Agent configuration and counters">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.agents} · These are configured statuses and stored counters, not heartbeat or availability measurements.</p>
          <div className="overflow-x-auto rounded-xl border border-[#3A3A40] bg-[#303036]">
            <table className="min-w-[700px] w-full text-left text-sm">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]"><tr><th className="px-4 py-3">Variant</th><th className="px-4 py-3">Stored status</th><th className="px-4 py-3">Agents</th><th className="px-4 py-3">Capacity used / max</th><th className="px-4 py-3">Tickets resolved counter</th></tr></thead>
              <tbody className="divide-y divide-[#3A3A40]">{(data.agents?.items || []).map((a,i)=><tr key={a.variant+'-'+a.configured_status+'-'+i}>
                <td className="px-4 py-3">{a.variant}</td><td className="px-4 py-3">{title(a.configured_status)}</td><td className="px-4 py-3 tabular-nums">{number(a.agent_count)}</td><td className="px-4 py-3 tabular-nums">{number(a.capacity_used)} / {number(a.capacity_max)}</td><td className="px-4 py-3 tabular-nums">{number(a.tickets_resolved_counter)}</td>
              </tr>)}</tbody>
            </table>
            {!data.agents?.items.length ? <p className="p-5 text-sm text-[#A1A1AA]">No agent configuration rows were recorded.</p> : null}
          </div>
        </Section>

        <Section label="Integration inventory">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.integrations} · Stored state only. No test request is sent to connected providers here.</p>
          <div className="overflow-x-auto rounded-xl border border-[#3A3A40] bg-[#303036]">
            <table className="min-w-[700px] w-full text-left text-sm">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]"><tr><th className="px-4 py-3">Type</th><th className="px-4 py-3">Stored status</th><th className="px-4 py-3">Count</th><th className="px-4 py-3">Last sync recorded</th><th className="px-4 py-3">Last config update</th></tr></thead>
              <tbody className="divide-y divide-[#3A3A40]">{(data.integrations?.items || []).map((a,i)=><tr key={a.type+'-'+a.stored_status+'-'+i}>
                <td className="px-4 py-3">{title(a.type)}</td><td className="px-4 py-3">{title(a.stored_status)}</td><td className="px-4 py-3 tabular-nums">{number(a.count)}</td><td className="px-4 py-3 text-xs text-[#A1A1AA]">{date(a.last_successful_sync_recorded_at)}</td><td className="px-4 py-3 text-xs text-[#A1A1AA]">{date(a.last_configuration_update)}</td>
              </tr>)}</tbody>
            </table>
            {!data.integrations?.items.length ? <p className="p-5 text-sm text-[#A1A1AA]">No integration configuration rows were recorded.</p> : null}
          </div>
        </Section>

        <Section label="Recorded billing transactions">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.billing} · Grouped by currency, status and transaction type. Amount totals are not presented as revenue or margin.</p>
          <div className="overflow-x-auto rounded-xl border border-[#3A3A40] bg-[#303036]">
            <table className="min-w-[650px] w-full text-left text-sm">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]"><tr><th className="px-4 py-3">Currency</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Type</th><th className="px-4 py-3">Transactions</th><th className="px-4 py-3">Recorded amount</th></tr></thead>
              <tbody className="divide-y divide-[#3A3A40]">{(data.billing?.items || []).map((a,i)=><tr key={a.currency+'-'+a.status+'-'+a.transaction_type+'-'+i}>
                <td className="px-4 py-3">{a.currency}</td><td className="px-4 py-3">{title(a.status)}</td><td className="px-4 py-3">{title(a.transaction_type)}</td><td className="px-4 py-3 tabular-nums">{number(a.transaction_count)}</td><td className="px-4 py-3 tabular-nums">{a.recorded_amount == null ? '—' : a.currency+' '+a.recorded_amount}</td>
              </tr>)}</tbody>
            </table>
            {!data.billing?.items.length ? <p className="p-5 text-sm text-[#A1A1AA]">No transactions were recorded in this window.</p> : null}
          </div>
          <p className="mt-2 text-xs text-[#71717A]">Revenue and margin: {data.billing?.revenue_or_margin}</p>
        </Section>

        <Section label="Recent administrative audit">
          <p className="mb-3 text-xs text-[#71717A]">Source: {data.data_sources?.audit} · Latest {number(data.audit?.sample_count)} records (maximum 25). Values and network metadata are excluded.</p>
          <div className="overflow-x-auto rounded-xl border border-[#3A3A40] bg-[#303036]">
            <table className="min-w-[750px] w-full text-left text-sm">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]"><tr><th className="px-4 py-3">Time</th><th className="px-4 py-3">Company</th><th className="px-4 py-3">Actor type</th><th className="px-4 py-3">Action</th><th className="px-4 py-3">Resource</th></tr></thead>
              <tbody className="divide-y divide-[#3A3A40]">{(data.audit?.items || []).map(a=><tr key={a.id}>
                <td className="px-4 py-3 text-xs text-[#A1A1AA]">{date(a.created_at)}</td><td className="px-4 py-3">{a.company_name}</td><td className="px-4 py-3">{title(a.actor_type)}</td><td className="px-4 py-3">{title(a.action)}</td><td className="px-4 py-3 text-xs">{title(a.resource_type || 'unknown')}</td>
              </tr>)}</tbody>
            </table>
            {!data.audit?.items.length ? <p className="p-5 text-sm text-[#A1A1AA]">No audit events were recorded.</p> : null}
          </div>
        </Section>

        <Section label="Not instrumented yet">
          <div className="grid gap-3 md:grid-cols-3">
            <Unavailable label="Live provider availability" note={data.provider_availability?.note || 'No authoritative provider probe is wired into this view.'} />
            <Unavailable label="AI expenditure" note={data.ai_costs?.note || 'No authoritative provider or model cost record is available.'} />
            <Unavailable label="Durable incident management" note={data.durable_incidents?.note || 'No durable platform-wide incident model is registered yet.'} />
          </div>
        </Section>
      </>}

      <p className="mt-8 border-t border-[#3A3A40] pt-5 text-xs leading-5 text-[#71717A]">Private platform-owner console. No customer message bodies, prompts, credentials, audit value payloads or provider secrets are displayed. All data is read-only.</p>
    </div>
  </main>;
}
