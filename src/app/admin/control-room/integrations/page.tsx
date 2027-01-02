import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type IntegrationGroup = {
  integration_type: string;
  stored_status: string;
  integration_count: number;
  tenant_count: number;
  last_sync_recorded_at: string | null;
  last_configuration_update: string | null;
};
type Channel = {
  channel_id: string;
  name: string;
  channel_type: string;
  catalogue_active: boolean;
  created_at: string | null;
};
type TicketActivity = {
  channel: string;
  ticket_count: number;
  last_ticket_at: string | null;
};
type IntegrationsResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  observed_at?: string;
  unavailable_reason?: string;
  window?: { days: number; from: string; to: string };
  summary: {
    integration_count: number;
    integration_type_status_groups: number;
    tenants_with_integrations: number;
    channel_catalogue_count: number;
    active_channel_catalogue_count: number;
    tickets_seen_in_window: number;
    channels_with_ticket_activity: number;
  } | null;
  integration_groups: IntegrationGroup[] | null;
  channels: Channel[] | null;
  ticket_activity_by_channel: TicketActivity[] | null;
  integration_status_note?: string;
  channel_activity_note?: string;
  health_check_note?: string;
  mutations_enabled: boolean;
};
const first = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] || '' : value || '';
const formatDate = (value?: string | null) => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const formatNumber = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US');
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

export default async function ControlRoomIntegrationsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const days = first(params.days) || '30';
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  const query = new URLSearchParams({ days });
  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/integrations?' + query.toString(), {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: IntegrationsResponse;
  try {
    payload = await response.json() as IntegrationsResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const summary = payload.summary;
  const groups = payload.telemetry_status === 'available' ? payload.integration_groups || [] : [];
  const channels = payload.telemetry_status === 'available' ? payload.channels || [] : [];
  const activity = payload.telemetry_status === 'available' ? payload.ticket_activity_by_channel || [] : [];

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Integrations & channels</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Stored integration configuration state, channel catalogue and ticket intake activity. This screen does not claim that external connections are live or healthy.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <section className="mt-7 flex flex-wrap items-end justify-between gap-3 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <form method="get" className="flex flex-wrap items-end gap-3">
            <label className="min-w-[150px] text-xs text-[#A1A1AA]">Ticket activity window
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
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Integration data unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Integration inventory is unknown, not empty</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader is not configured or could not be verified. No mock connection health is shown.</p>
            <p className="mt-3 text-xs text-[#71717A]">Source: {payload.data_source} · Reason: {humanize(payload.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7">
              <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Stored integration and channel summary</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Integration records" value={formatNumber(summary?.integration_count)} detail={formatNumber(summary?.integration_type_status_groups) + ' type/status groups'} />
                <Metric label="Tenants with integrations" value={formatNumber(summary?.tenants_with_integrations)} detail="Distinct company IDs in stored records" />
                <Metric label="Channel catalogue" value={formatNumber(summary?.channel_catalogue_count)} detail={formatNumber(summary?.active_channel_catalogue_count) + ' registry entries marked active'} />
                <Metric label="Tickets by channel" value={formatNumber(summary?.tickets_seen_in_window)} detail={formatNumber(summary?.channels_with_ticket_activity) + ' channels with ticket activity · last ' + days + ' days'} />
              </div>
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="border-b border-[#3A3A40] p-4">
                <h2 className="text-sm font-semibold">Integration inventory by stored status</h2>
                <p className="mt-1 text-xs text-[#71717A]">Status values are displayed exactly as stored; they are not live connection probes.</p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[1100px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr><th className="px-4 py-3">Integration type</th><th className="px-4 py-3">Stored status</th><th className="px-4 py-3">Records</th><th className="px-4 py-3">Tenants</th><th className="px-4 py-3">Last sync recorded</th><th className="px-4 py-3">Last configuration update</th></tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {groups.map(item => (
                      <tr key={item.integration_type + ':' + item.stored_status}>
                        <td className="px-4 py-4 text-sm font-medium">{humanize(item.integration_type)}</td>
                        <td className="px-4 py-4 text-xs">{humanize(item.stored_status)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(item.integration_count)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(item.tenant_count)}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(item.last_sync_recorded_at)}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(item.last_configuration_update)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {groups.length === 0 ? <p className="p-6 text-sm text-[#A1A1AA]">No integration records are stored.</p> : null}
              </div>
            </section>

            <section className="mt-7 grid gap-4 lg:grid-cols-2">
              <article className="overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
                <div className="border-b border-[#3A3A40] p-4">
                  <h2 className="text-sm font-semibold">Channel catalogue</h2>
                  <p className="mt-1 text-xs text-[#71717A]">Active is a stored registry flag, not delivery health.</p>
                </div>
                <div className="divide-y divide-[#3A3A40]">
                  {channels.map(channel => (
                    <div key={channel.channel_id} className="flex items-center justify-between gap-3 p-4">
                      <div><p className="text-sm font-medium">{channel.name}</p><p className="mt-1 text-xs text-[#71717A]">{humanize(channel.channel_type)}</p></div>
                      <span className="text-xs text-[#A1A1AA]">{channel.catalogue_active ? 'Catalogue active' : 'Catalogue inactive'}</span>
                    </div>
                  ))}
                  {channels.length === 0 ? <p className="p-5 text-sm text-[#A1A1AA]">No channel catalogue entries are recorded.</p> : null}
                </div>
              </article>
              <article className="overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
                <div className="border-b border-[#3A3A40] p-4">
                  <h2 className="text-sm font-semibold">Ticket intake by channel · last {days} days</h2>
                  <p className="mt-1 text-xs text-[#71717A]">Ticket creation counts, not outbound message delivery results.</p>
                </div>
                <div className="divide-y divide-[#3A3A40]">
                  {activity.map(item => (
                    <div key={item.channel} className="flex items-center justify-between gap-3 p-4">
                      <div><p className="text-sm font-medium">{humanize(item.channel)}</p><p className="mt-1 text-xs text-[#71717A]">Last ticket: {formatDate(item.last_ticket_at)}</p></div>
                      <span className="text-sm font-semibold tabular-nums">{formatNumber(item.ticket_count)}</span>
                    </div>
                  ))}
                  {activity.length === 0 ? <p className="p-5 text-sm text-[#A1A1AA]">No tickets were recorded in this window.</p> : null}
                </div>
              </article>
            </section>
          </>
        )}

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">Connection tests and message delivery are not being inferred.</p>
          <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
            <p>{payload.integration_status_note || 'Stored integration statuses do not prove live connectivity.'}</p>
            <p>{payload.channel_activity_note || 'Ticket intake counts do not prove message delivery.'}</p>
            <p>{payload.health_check_note || 'Persisted health-check outcomes are not exposed in this summary.'}</p>
          </div>
        </section>
      </div>
    </main>
  );
}
