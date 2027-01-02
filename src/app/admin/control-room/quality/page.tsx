import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type OfficerReview = {
  reviewed: number;
  pending: number;
  capped: number;
  error: number;
  verdicts: { confirm: number; correct: number; fail: number };
  score_samples: number;
  average_model_judged_score: number | null;
};
type QualitySummary = {
  graded_total: number;
  scored_samples: number;
  average_deterministic_score: number | null;
  deterministic_pass: number;
  deterministic_fail: number;
  deterministic_sample_count: number;
  deterministic_pass_rate_pct: number | null;
  flagged_count: number;
  flagged_rate_pct: number | null;
  officer_review: OfficerReview;
};
type FlaggedItem = {
  record_id: string;
  company_id: string;
  company_name: string;
  conversation_id: string | null;
  channel: string | null;
  deterministic_score: number | null;
  deterministic_pass: boolean | null;
  flag_reasons: string[];
  officer_status: string | null;
  officer_verdict: string | null;
  officer_score: number | null;
  created_at: string | null;
};
type QualityResponse = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  observed_at?: string;
  unavailable_reason?: string;
  summary: QualitySummary | null;
  by_channel: { channel: string; count: number }[] | null;
  top_flag_reasons: { reason: string; count: number }[] | null;
  items: FlaggedItem[] | null;
  total: number | null;
  quality_note?: string;
  privacy_note?: string;
};
const first = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] || '' : value || '';
const humanize = (value: string | null | undefined) => value ? value.replaceAll('_', ' ') : 'Not recorded';
const formatDate = (value?: string) => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const formatScore = (value: number | null | undefined) => value == null ? '—' : Math.round(value) + '/100';

function Metric({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return (
    <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
      <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">{label}</p>
      <p className="mt-3 text-3xl font-semibold tabular-nums text-[#E4E4E7]">{value}</p>
      <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
    </article>
  );
}

export default async function ControlRoomQualityPage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const filters = {
    days: first(params.days) || '30',
    company: first(params.company),
    channel: first(params.channel),
  };
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  const query = new URLSearchParams({ days: filters.days, page: '1', per_page: '50' });
  if (filters.company.trim()) query.set('company', filters.company.trim());
  if (filters.channel.trim()) query.set('channel', filters.channel.trim());

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/quality?' + query.toString(), {
      method: 'GET',
      authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok && response.status !== 503) notFound();

  let payload: QualityResponse;
  try {
    payload = await response.json() as QualityResponse;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const summary = payload.summary;
  const officer = summary?.officer_review;
  const items = payload.telemetry_status === 'available' ? payload.items || [] : [];

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Quality & evaluations</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Recorded CLARA checks and separate officer reviews. These scores are quality signals, not proof of factual accuracy.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <form method="get" className="flex flex-wrap items-end gap-3">
            <label className="min-w-[140px] text-xs text-[#A1A1AA]">Time range
              <select name="days" defaultValue={filters.days} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="365">Last 365 days</option>
              </select>
            </label>
            <label className="min-w-[220px] text-xs text-[#A1A1AA]">Company name or ID
              <input name="company" defaultValue={filters.company} placeholder="Filter company" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
            </label>
            <label className="min-w-[160px] text-xs text-[#A1A1AA]">Channel
              <select name="channel" defaultValue={filters.channel} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                <option value="">All channels</option>
                {(payload.by_channel || []).map(item => <option key={item.channel} value={item.channel}>{humanize(item.channel)}</option>)}
              </select>
            </label>
            <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply</button>
            <Link href="/admin/control-room/quality" className="rounded-md border border-[#3A3A40] px-4 py-2 text-xs text-[#A1A1AA] hover:bg-[#3A3A40]">Clear</Link>
            <span className="text-xs text-[#71717A]">Observed: {formatDate(payload.observed_at)} · Source: {payload.data_source}</span>
          </form>
        </section>

        {payload.telemetry_status !== 'available' ? (
          <section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Quality ledger unavailable</p>
            <h2 className="mt-2 text-xl font-semibold">Quality metrics are unknown, not zero</h2>
            <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader is not configured or could not be verified. No empty or synthetic QA results are being shown.</p>
            <p className="mt-3 text-xs text-[#71717A]">Source: {payload.data_source} · Reason: {humanize(payload.unavailable_reason)}</p>
          </section>
        ) : (
          <>
            <section className="mt-7">
              <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-[#A1A1AA]">Recorded quality volume · last {filters.days} days</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Conversations graded" value={summary ? summary.graded_total.toLocaleString('en-US') : '—'} detail="Rows in qa_report_card" />
                <Metric label="Average CLARA score" value={formatScore(summary?.average_deterministic_score)} detail={(summary?.scored_samples ?? 0) + ' scored samples · rule/check output'} />
                <Metric label="Flagged records" value={summary ? summary.flagged_count.toLocaleString('en-US') : '—'} detail={summary?.flagged_rate_pct == null ? 'Flag rate unavailable' : summary.flagged_rate_pct + '% of graded records'} />
                <Metric label="Officer reviews" value={officer ? officer.reviewed.toLocaleString('en-US') : '—'} detail={(officer?.pending ?? 0) + ' pending · ' + (officer?.capped ?? 0) + ' capped · ' + (officer?.error ?? 0) + ' errors'} />
              </div>
            </section>

            <section className="mt-7 grid gap-4 lg:grid-cols-2">
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">Deterministic CLARA checks</p>
                <p className="mt-1 text-xs text-[#71717A]">Code/checklist outcomes · not factual ground truth</p>
                <div className="mt-4 grid grid-cols-2 gap-3">
                  <div><p className="text-2xl font-semibold tabular-nums">{summary?.deterministic_pass ?? '—'}</p><p className="text-xs text-[#71717A]">Pass</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{summary?.deterministic_fail ?? '—'}</p><p className="text-xs text-[#71717A]">Fail</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{summary?.deterministic_pass_rate_pct == null ? '—' : summary.deterministic_pass_rate_pct + '%'}</p><p className="text-xs text-[#71717A]">Pass rate</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{summary?.deterministic_sample_count ?? '—'}</p><p className="text-xs text-[#71717A]">Pass/fail samples</p></div>
                </div>
              </article>
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">LLM officer review · model-judged</p>
                <p className="mt-1 text-xs text-[#71717A]">A separate review signal; not verified factual accuracy</p>
                <div className="mt-4 grid grid-cols-2 gap-3">
                  <div><p className="text-2xl font-semibold tabular-nums">{officer?.verdicts.confirm ?? '—'}</p><p className="text-xs text-[#71717A]">Confirm</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{officer?.verdicts.correct ?? '—'}</p><p className="text-xs text-[#71717A]">Correct</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{officer?.verdicts.fail ?? '—'}</p><p className="text-xs text-[#71717A]">Fail</p></div>
                  <div><p className="text-2xl font-semibold tabular-nums">{formatScore(officer?.average_model_judged_score)}</p><p className="text-xs text-[#71717A]">{officer?.score_samples ?? 0} scored samples</p></div>
                </div>
              </article>
            </section>

            <section className="mt-7 grid gap-4 lg:grid-cols-2">
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <h2 className="text-sm font-semibold">Quality by channel</h2>
                <div className="mt-4 space-y-3">
                  {(payload.by_channel || []).map(item => (
                    <div key={item.channel} className="flex items-center justify-between gap-3 text-sm">
                      <span className="text-[#A1A1AA]">{humanize(item.channel)}</span>
                      <span className="font-semibold tabular-nums">{item.count.toLocaleString('en-US')}</span>
                    </div>
                  ))}
                  {(payload.by_channel || []).length === 0 ? <p className="text-xs text-[#71717A]">No graded records in this window.</p> : null}
                </div>
              </article>
              <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-5">
                <h2 className="text-sm font-semibold">Top flag reasons</h2>
                <div className="mt-4 space-y-3">
                  {(payload.top_flag_reasons || []).map(item => (
                    <div key={item.reason} className="flex items-center justify-between gap-3 text-sm">
                      <span className="text-[#A1A1AA]">{humanize(item.reason)}</span>
                      <span className="font-semibold tabular-nums">{item.count.toLocaleString('en-US')}</span>
                    </div>
                  ))}
                  {(payload.top_flag_reasons || []).length === 0 ? <p className="text-xs text-[#71717A]">No approved flag reason codes in this window.</p> : null}
                </div>
              </article>
            </section>

            <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
              <div className="border-b border-[#3A3A40] p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">Privacy-safe investigation</p>
                <h2 className="mt-1 text-lg font-semibold">Recent flagged records</h2>
                <p className="mt-1 text-xs text-[#71717A]">Only record IDs, status, scores and approved reason codes are shown. Customer content and reviewer notes are excluded.</p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[1000px] w-full text-left">
                  <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                    <tr><th className="px-4 py-3">Company / record</th><th className="px-4 py-3">Channel</th><th className="px-4 py-3">CLARA result</th><th className="px-4 py-3">Flag reasons</th><th className="px-4 py-3">Officer review</th><th className="px-4 py-3">Recorded</th></tr>
                  </thead>
                  <tbody className="divide-y divide-[#3A3A40]">
                    {items.map(item => (
                      <tr key={item.record_id}>
                        <td className="px-4 py-4"><p className="text-sm font-medium">{item.company_name}</p><p className="mt-1 font-mono text-[10px] text-[#71717A]">{item.record_id}</p></td>
                        <td className="px-4 py-4 text-xs">{humanize(item.channel)}</td>
                        <td className="px-4 py-4 text-xs"><p>{formatScore(item.deterministic_score)}</p><p className="mt-1 text-[#71717A]">{item.deterministic_pass == null ? 'Not scored' : item.deterministic_pass ? 'Pass' : 'Fail'}</p></td>
                        <td className="px-4 py-4 text-xs">{item.flag_reasons.map(reason => <span key={reason} className="mr-1 inline-block rounded border border-[#71717A] px-2 py-1 text-[10px]">{humanize(reason)}</span>)}</td>
                        <td className="px-4 py-4 text-xs"><p>{humanize(item.officer_status)}</p><p className="mt-1 text-[#71717A]">{humanize(item.officer_verdict)}{item.officer_score == null ? '' : ' · ' + formatScore(item.officer_score)}</p></td>
                        <td className="px-4 py-4 text-xs text-[#A1A1AA]">{formatDate(item.created_at || undefined)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {items.length === 0 ? <p className="p-8 text-center text-sm text-[#A1A1AA]">No flagged records in this time range and filter.</p> : null}
            </section>
          </>
        )}
        <p className="mt-7 border-t border-[#3A3A40] pt-4 text-xs leading-5 text-[#71717A]">{payload.quality_note || 'Quality signals are measurements and model judgments, not guarantees of factual accuracy.'} · {payload.privacy_note || 'Customer content and review notes are not exposed here.'}</p>
      </div>
    </main>
  );
}
