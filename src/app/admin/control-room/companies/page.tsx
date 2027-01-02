import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type CompanyAccount = {
  company_id: string;
  name: string;
  industry: string;
  subscription_tier: string;
  subscription_status: string | null;
  mode: string | null;
  created_at: string | null;
  is_trial: boolean;
  trial_started_at: string | null;
  trial_ends_at: string | null;
  trial_tickets_used: number;
  users: { total: number; active: number };
  tickets: {
    created_30d: number;
    open_backlog: number;
    open_sla_breached: number;
    high_priority_backlog: number;
    window_days: number;
  };
  agents: {
    configured: number;
    stored_active_status: number;
    tickets_resolved_counter: number;
  };
  integrations: { stored_configuration_count: number };
};
type CompaniesResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  observed_at?: string;
  unavailable_reason?: string;
  ticket_window?: { days: number; from: string; to: string };
  summary: {
    total_companies: number;
    active_subscription_records: number;
    trial_companies: number;
  } | null;
  items: CompanyAccount[] | null;
  total: number | null;
  page: number | null;
  per_page: number | null;
  data_notes?: {
    subscription: string;
    tickets: string;
    agents: string;
    integrations: string;
  };
  privacy_note?: string;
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

export default async function ControlRoomCompaniesPage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const search = first(params.search);
  const subscriptionStatus = first(params.subscription_status);
  const requestedPage = Number.parseInt(first(params.page) || '1', 10);
  const requestedPageSize = Number.parseInt(first(params.per_page) || '25', 10);
  const page = Number.isFinite(requestedPage) ? Math.max(1, requestedPage) : 1;
  const perPage = Number.isFinite(requestedPageSize) ? Math.min(100, Math.max(1, requestedPageSize)) : 25;
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (search.trim()) query.set('search', search.trim());
  if (subscriptionStatus.trim()) query.set('subscription_status', subscriptionStatus.trim());

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/companies?' + query.toString(), {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: CompaniesResponse;
  try {
    payload = await response.json() as CompaniesResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const summary = payload.summary;
  const companies = payload.telemetry_status === 'available' ? payload.items || [] : [];
  const total = payload.total ?? 0;
  const currentPage = payload.page ?? page;
  const currentPageSize = payload.per_page ?? perPage;
  const totalPages = Math.max(1, Math.ceil(total / currentPageSize));
  const pageHref = (targetPage: number) => {
    const next = new URLSearchParams({ page: String(targetPage), per_page: String(currentPageSize) });
    if (search.trim()) next.set('search', search.trim());
    if (subscriptionStatus.trim()) next.set('subscription_status', subscriptionStatus.trim());
    return '/admin/control-room/companies?' + next.toString();
  };

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Companies & accounts</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Tenant subscription records, user counts, support load, stored agent counters and integration inventory. No customer or user identity details are exposed.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <form method="get" className="flex flex-wrap items-end gap-3">
            <label className="min-w-[240px] text-xs text-[#A1A1AA]">Company name or ID
              <input name="search" defaultValue={search} placeholder="Search company" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
            </label>
            <label className="min-w-[180px] text-xs text-[#A1A1AA]">Stored subscription status
              <input name="subscription_status" defaultValue={subscriptionStatus} placeholder="e.g. active, suspended" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
            </label>
            <label className="min-w-[120px] text-xs text-[#A1A1AA]">Rows per page
              <select name="per_page" defaultValue={String(perPage)} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                <option value="25">25</option><option value="50">50</option><option value="100">100</option>
              </select>
            </label>
            <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply</button>
            <Link href="/admin/control-room/companies" className="rounded-md border border-[#3A3A40] px-4 py-2 text-xs text-[#A1A1AA] hover:bg-[#3A3A40]">Clear</Link>
            <span className="text-xs text-[#71717A]">Observed: {formatDate(payload.observed_at)} · Source: {payload.data_source}</span>
          </form>
        </section>

        {payload.telemetry_status !== 'available' ? (
          <section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Company data unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Account inventory is unknown, not empty</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader is not configured or could not be verified. No mock company or support data is shown.</p>
            <p className="mt-3 text-xs text-[#71717A]">Source: {payload.data_source} · Reason: {humanize(payload.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7 grid gap-3 sm:grid-cols-3">
              <Metric label="Companies in filter" value={formatNumber(summary?.total_companies)} detail="Stored Company records" />
              <Metric label="Active subscription status" value={formatNumber(summary?.active_subscription_records)} detail="Stored subscription_status = active" />
              <Metric label="Trial companies" value={formatNumber(summary?.trial_companies)} detail="Stored is_trial flag" />
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="border-b border-[#3A3A40] p-4">
                <h2 className="text-sm font-semibold">Tenant account inventory</h2>
                <p className="mt-1 text-xs text-[#71717A]">Counts are derived from stored tenant records. Subscription fields do not verify payment-provider reconciliation.</p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[1600px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr>
                      <th className="px-4 py-3">Company</th><th className="px-4 py-3">Plan / subscription</th><th className="px-4 py-3">Trial</th><th className="px-4 py-3">Users</th><th className="px-4 py-3">Tickets · 30d</th><th className="px-4 py-3">Open / SLA</th><th className="px-4 py-3">Agents</th><th className="px-4 py-3">Integrations</th><th className="px-4 py-3">Created</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {companies.map(company => (
                      <tr key={company.company_id}>
                        <td className="px-4 py-4">
                          <p className="text-sm font-medium">{company.name}</p>
                          <p className="mt-1 text-xs text-[#A1A1AA]">{humanize(company.industry)} · {humanize(company.mode)}</p>
                          <p className="mt-1 font-mono text-[10px] text-[#71717A]">{company.company_id}</p>
                        </td>
                        <td className="px-4 py-4 text-xs">
                          <p>{humanize(company.subscription_tier)}</p>
                          <p className="mt-1 text-[#A1A1AA]">{humanize(company.subscription_status)}</p>
                        </td>
                        <td className="px-4 py-4 text-xs">
                          <p>{company.is_trial ? 'Trial' : 'Not trial'}</p>
                          <p className="mt-1 text-[#71717A]">{company.trial_tickets_used} trial tickets</p>
                          <p className="mt-1 text-[#71717A]">Ends: {formatDate(company.trial_ends_at)}</p>
                        </td>
                        <td className="px-4 py-4 text-xs tabular-nums">
                          <p>{formatNumber(company.users.total)} total</p>
                          <p className="mt-1 text-[#A1A1AA]">{formatNumber(company.users.active)} active</p>
                        </td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(company.tickets.created_30d)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums">
                          <p>{formatNumber(company.tickets.open_backlog)} open</p>
                          <p className="mt-1 text-[#A1A1AA]">{formatNumber(company.tickets.open_sla_breached)} open SLA-breached flags</p>
                          <p className="mt-1 text-[#71717A]">{formatNumber(company.tickets.high_priority_backlog)} high-priority open</p>
                        </td>
                        <td className="px-4 py-4 text-xs tabular-nums">
                          <p>{formatNumber(company.agents.configured)} configured</p>
                          <p className="mt-1 text-[#A1A1AA]">{formatNumber(company.agents.stored_active_status)} stored active</p>
                          <p className="mt-1 text-[#71717A]">{formatNumber(company.agents.tickets_resolved_counter)} resolved counter</p>
                        </td>
                        <td className="px-4 py-4 text-xs tabular-nums">{formatNumber(company.integrations.stored_configuration_count)}</td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(company.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {companies.length === 0 ? <p className="p-6 text-sm text-[#A1A1AA]">No companies match this search and subscription filter.</p> : null}
            </section>
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-xs text-[#A1A1AA]">
              <span>{formatNumber(total)} companies · page {currentPage} of {totalPages} · {currentPageSize} per page</span>
              <div className="flex gap-2">
                {currentPage > 1 ? <Link href={pageHref(currentPage - 1)} className="rounded-md border border-[#71717A] px-3 py-2 hover:bg-[#3A3A40]">Previous</Link> : null}
                {currentPage < totalPages ? <Link href={pageHref(currentPage + 1)} className="rounded-md border border-[#71717A] px-3 py-2 hover:bg-[#3A3A40]">Next</Link> : null}
              </div>
            </div>
          </>
        )}

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">Company actions are disabled.</p>
          <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
            <p>{payload.data_notes?.subscription || 'Stored subscription status is not proof of provider billing health.'}</p>
            <p>{payload.data_notes?.tickets || 'Ticket counts use stored ticket records and flags.'}</p>
            <p>{payload.data_notes?.agents || 'Agent status and counters are not live worker health.'}</p>
            <p>{payload.data_notes?.integrations || 'Integration counts are stored configuration rows, not live connection checks.'}</p>
            <p>{payload.privacy_note || 'User identities, customer content, payment identifiers and secrets are excluded.'}</p>
            <p>Suspend/reactivate and plan-change actions require dedicated audited workflows with impact preview and verification.</p>
          </div>
        </section>
      </div>
    </main>
  );
}
