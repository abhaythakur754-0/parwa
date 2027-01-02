import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type Provider = {
  provider_id: string;
  name: string;
  provider_type: string;
  catalogue_active: boolean;
  created_at: string | null;
  stored_configurations: { total: number; active: number; inactive: number; tenant_count: number };
  runtime_health: string;
};
type ModelUsage = {
  provider_name: string;
  model_name: string;
  token_source_status: string;
  recorded_calls: number;
  status_counts: { status: string; count: number }[];
  stored_input_tokens: number;
  stored_output_tokens: number;
  average_latency_ms: number | null;
  latency_sample_count: number;
  last_recorded_at: string | null;
};
type ModelsResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  observed_at?: string;
  unavailable_reason?: string;
  window?: { days: number; from: string; to: string };
  summary: {
    provider_catalogue_count: number;
    catalogue_active_count: number;
    stored_configuration_count: number;
    active_stored_configuration_count: number;
    unlinked_configuration_count: number;
    unlinked_active_configuration_count: number;
    unmatched_configuration_count: number;
    unmatched_active_configuration_count: number;
    configured_tenant_count: number;
    recorded_call_count: number;
    model_count_with_recorded_usage: number;
  } | null;
  providers: Provider[] | null;
  model_usage: ModelUsage[] | null;
  coverage?: { usage_sample_count: number; completeness: string; note: string };
  runtime_health?: { status: string; note: string };
  latency_note?: string;
  token_note?: string;
  cost_note?: string;
  mutations_enabled: boolean;
};
const first = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] || '' : value || '';
const formatDate = (value?: string | null) => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const formatNumber = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US');
const formatLatency = (value: number | null) => value == null ? '—' : value.toLocaleString('en-US', { maximumFractionDigits: 2 }) + ' ms';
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

export default async function ControlRoomModelsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const days = first(params.days) || '30';
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  const query = new URLSearchParams({ days });
  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/models?' + query.toString(), {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: ModelsResponse;
  try {
    payload = await response.json() as ModelsResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const summary = payload.summary;
  const providers = payload.telemetry_status === 'available' ? payload.providers || [] : [];
  const usage = payload.telemetry_status === 'available' ? payload.model_usage || [] : [];

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Models & AI providers</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Provider catalogue, stored tenant configuration counts and recorded model-usage samples. Live provider health and circuit state are not yet durably instrumented.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <section className="mt-7 flex flex-wrap items-end justify-between gap-3 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <form method="get" className="flex flex-wrap items-end gap-3">
            <label className="min-w-[150px] text-xs text-[#A1A1AA]">Usage window
              <select name="days" defaultValue={days} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="365">Last 365 days</option>
              </select>
            </label>
            <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply</button>
          </form>
          <span className="text-xs text-[#71717A]">Observed: {formatDate(payload.observed_at)} · Source: {payload.data_source}</span>
        </section>

        {payload.telemetry_status !== 'available' ? (
          <section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Provider data unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Provider inventory and usage are unknown, not empty</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader is not configured or could not be verified. No synthetic provider states are being shown.</p>
            <p className="mt-3 text-xs text-[#71717A]">Source: {payload.data_source} · Reason: {humanize(payload.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7">
              <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Stored provider and usage summary</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Catalogue providers" value={formatNumber(summary?.provider_catalogue_count)} detail={formatNumber(summary?.catalogue_active_count) + ' marked active in catalogue'} />
                <Metric label="Tenant configurations" value={formatNumber(summary?.stored_configuration_count)} detail={formatNumber(summary?.active_stored_configuration_count) + ' stored active flags · not live checks'} />
                <Metric label="Configured tenants" value={formatNumber(summary?.configured_tenant_count)} detail={formatNumber(summary?.unlinked_configuration_count) + ' unlinked · ' + formatNumber(summary?.unmatched_configuration_count) + ' unmatched configs'} />
                <Metric label="Recorded usage rows" value={formatNumber(summary?.recorded_call_count)} detail={formatNumber(summary?.model_count_with_recorded_usage) + ' provider/model groups · last ' + days + ' days'} />
              </div>
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="border-b border-[#3A3A40] p-4">
                <h2 className="text-sm font-semibold">Provider catalogue and tenant configuration</h2>
                <p className="mt-1 text-xs text-[#71717A]">Catalogue active is a registry flag. Stored configuration counts do not verify credentials or connectivity.</p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[1000px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr><th className="px-4 py-3">Provider</th><th className="px-4 py-3">Type</th><th className="px-4 py-3">Catalogue</th><th className="px-4 py-3">Stored configs</th><th className="px-4 py-3">Tenants</th><th className="px-4 py-3">Runtime health</th></tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {providers.map(provider => (
                      <tr key={provider.provider_id}>
                        <td className="px-4 py-4"><p className="text-sm font-medium">{provider.name}</p><p className="mt-1 font-mono text-[10px] text-[#71717A]">{provider.provider_id}</p></td>
                        <td className="px-4 py-4 text-xs">{humanize(provider.provider_type)}</td>
                        <td className="px-4 py-4 text-xs">{provider.catalogue_active ? 'Active' : 'Inactive'}</td>
                        <td className="px-4 py-4 text-xs tabular-nums"><p>{provider.stored_configurations.total} total</p><p className="mt-1 text-[10px] text-[#71717A]">{provider.stored_configurations.active} active · {provider.stored_configurations.inactive} inactive</p></td>
                        <td className="px-4 py-4 text-xs tabular-nums">{provider.stored_configurations.tenant_count}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">Not instrumented</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {providers.length === 0 ? <p className="p-6 text-sm text-[#A1A1AA]">No provider catalogue entries are recorded.</p> : null}
              </div>
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="border-b border-[#3A3A40] p-4">
                <h2 className="text-sm font-semibold">Recorded model usage · last {days} days</h2>
                <p className="mt-1 text-xs text-[#71717A]">Rows grouped by provider, model and the exact stored status value. This is not a guaranteed complete call ledger.</p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[1200px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr><th className="px-4 py-3">Provider / model</th><th className="px-4 py-3">Recorded calls</th><th className="px-4 py-3">Stored statuses</th><th className="px-4 py-3">Average latency</th><th className="px-4 py-3">Stored input tokens</th><th className="px-4 py-3">Stored output tokens</th><th className="px-4 py-3">Last recorded</th></tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {usage.map(item => (
                      <tr key={item.provider_name + ':' + item.model_name}>
                        <td className="px-4 py-4"><p className="text-sm font-medium">{item.provider_name}</p><p className="mt-1 text-xs text-[#A1A1AA]">{item.model_name}</p></td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(item.recorded_calls)}</td>
                        <td className="px-4 py-4 text-xs">{item.status_counts.map(status => <span key={status.status} className="mr-1 inline-block rounded border border-[#71717A] px-2 py-1 text-[10px]">{humanize(status.status) + ': ' + String(status.count)}</span>)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatLatency(item.average_latency_ms)}<p className="mt-1 text-[10px] text-[#71717A]">{item.latency_sample_count} latency samples</p></td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(item.stored_input_tokens)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(item.stored_output_tokens)}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(item.last_recorded_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {usage.length === 0 ? <p className="p-6 text-sm text-[#A1A1AA]">No durable model usage rows were recorded in this window. This does not prove that no provider calls occurred.</p> : null}
              </div>
            </section>
          </>
        )}

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">Health, pricing and failover are not being inferred from these records.</p>
          <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
            <p>{payload.coverage?.note || 'Usage coverage is not verified.'}</p>
            <p>{payload.runtime_health?.note || 'Live provider health is not instrumented.'}</p>
            <p>{payload.latency_note || 'Latency percentiles are not available.'}</p>
            <p>{payload.token_note || 'Token provenance is not recorded.'}</p>
            <p>{payload.cost_note || 'Provider/model pricing is not available.'}</p>
          </div>
        </section>
      </div>
    </main>
  );
}
