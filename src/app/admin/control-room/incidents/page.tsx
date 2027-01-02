import Link from 'next/link';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type Params = Record<string, string | string[] | undefined>;
type Failure = {
  event_type: string;
  component: string;
  stage: string | null;
  error_code: string;
  redacted_summary: string | null;
  recorded_at: string | null;
};
type Incident = {
  run_id: string;
  trace_id: string;
  company_id: string;
  company_name: string;
  ticket_id: string;
  channel: string;
  pipeline_version: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  delivery_status: string | null;
  crm_push_status: string | null;
  latest_redacted_failure: Failure | null;
};
type Payload = {
  access_scope: string;
  telemetry_status: 'available' | 'unavailable';
  data_source: string;
  unavailable_reason?: string;
  observed_at?: string;
  window?: { days: number };
  summary: { failed: number; degraded: number; escalated: number; total_exceptions: number } | null;
  items: Incident[] | null;
  total: number | null;
  page: number | null;
  per_page: number | null;
  recovery_note: string;
  coverage_note: string;
  privacy_note: string;
  mutations_enabled: boolean;
};
const first = (v: string | string[] | undefined) => Array.isArray(v) ? v[0] || '' : v || '';
const date = (v?: string | null) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const number = (v: number | null | undefined) => v == null ? '—' : v.toLocaleString('en-US');
const human = (v: string | null | undefined) => v ? v.replaceAll('_', ' ') : 'Not recorded';

function Metric({label,value,detail}:{label:string;value:number|null|undefined;detail:string}) {
  return <article className="rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
    <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">{label}</p>
    <p className="mt-3 text-3xl font-semibold tabular-nums text-[#E4E4E7]">{number(value)}</p>
    <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
  </article>;
}

export default async function ControlRoomIncidentsPage({searchParams}:{searchParams:Promise<Params>}) {
  const p=await searchParams;
  const status=first(p.status)||'all';
  const company=first(p.company);
  const errorCode=first(p.error_code);
  const pageValue=Number.parseInt(first(p.page)||'1',10);
  const page=Number.isFinite(pageValue)?Math.max(1,pageValue):1;
  const token=(await cookies()).get('parwa_at')?.value;
  if(!token) redirect('/login');
  const query=new URLSearchParams({page:String(page),per_page:'25',status,days:'30'});
  if(company.trim())query.set('company',company.trim());
  if(errorCode.trim())query.set('error_code',errorCode.trim());

  let response:Response;
  try { response=(await backendProxy('/api/admin/control-room/incidents?'+query.toString(),{method:'GET',authToken:token})).response; }
  catch { notFound(); }
  if(response.status===401)redirect('/login');
  if(response.status===403||response.status===404)notFound();
  if(!response.ok&&response.status!==503)notFound();
  let payload:Payload;
  try { payload=await response.json() as Payload; } catch { notFound(); }
  if(payload.access_scope!=='platform_owner')notFound();

  const items=payload.telemetry_status==='available'?payload.items||[]:[];
  const total=payload.total||0;
  const currentPage=payload.page||page;
  const totalPages=Math.max(1,Math.ceil(total/(payload.per_page||25)));
  const href=(target:number)=>{
    const q=new URLSearchParams({page:String(target),status});
    if(company.trim())q.set('company',company.trim());
    if(errorCode.trim())q.set('error_code',errorCode.trim());
    return '/admin/control-room/incidents?'+q.toString();
  };

  return <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
    <div className="mx-auto max-w-7xl">
      <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
      <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
          <h1 className="mt-2 font-anton text-4xl tracking-wide">Incidents & recovery</h1>
          <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Durable failed, degraded and escalated ticket-pipeline attempts, with redacted failure context and separate delivery/CRM outcomes.</p>
        </div>
        <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
      </header>

      {payload.telemetry_status!=='available'?<section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Incident data unavailable</p>
        <h2 className="mt-2 text-xl font-semibold">Failure inventory is unknown, not empty</h2>
        <p className="mt-2 text-sm text-[#A1A1AA]">The dedicated read-only platform reader could not provide the durable pipeline ledger.</p>
        <p className="mt-3 text-xs text-[#71717A]">{human(payload.unavailable_reason)} · {payload.data_source}</p>
      </section>:<>
        <section className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric label="Total exceptions · 30d" value={payload.summary?.total_exceptions} detail="Failed + degraded + escalated runs" />
          <Metric label="Failed" value={payload.summary?.failed} detail="Run status = failed" />
          <Metric label="Degraded" value={payload.summary?.degraded} detail="Run status = degraded" />
          <Metric label="Escalated" value={payload.summary?.escalated} detail="Run status = escalated" />
        </section>
        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <form method="get" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="text-xs text-[#A1A1AA]">Exception state
              <select name="status" defaultValue={status} className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm">
                <option value="all">All exceptions</option><option value="failed">Failed</option><option value="degraded">Degraded</option><option value="escalated">Escalated</option>
              </select>
            </label>
            <label className="text-xs text-[#A1A1AA]">Company name or ID
              <input name="company" defaultValue={company} placeholder="Search company" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
            </label>
            <label className="text-xs text-[#A1A1AA]">Failure code
              <input name="error_code" defaultValue={errorCode} placeholder="e.g. DELIVERY_TIMEOUT" className="mt-1 w-full rounded-md border border-[#3A3A40] bg-[#2C2C31] px-3 py-2 text-sm" />
            </label>
            <div className="flex items-end gap-2">
              <button type="submit" className="rounded-md border border-[#A1A1AA] px-4 py-2 text-xs font-semibold hover:bg-[#3A3A40]">Apply</button>
              <Link href="/admin/control-room/incidents" className="rounded-md border border-[#3A3A40] px-4 py-2 text-xs text-[#A1A1AA] hover:bg-[#3A3A40]">Clear</Link>
            </div>
          </form>
        </section>
        <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
          <div className="border-b border-[#3A3A40] p-4">
            <h2 className="text-sm font-semibold">Pipeline exception records</h2>
            <p className="mt-1 text-xs text-[#71717A]">Open a run for its durable timeline. Error summaries are redacted and may be absent when the source did not record a safe code.</p>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-[1400px] w-full text-left">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                <tr><th className="px-4 py-3">Company / ticket</th><th className="px-4 py-3">State</th><th className="px-4 py-3">Failure code / summary</th><th className="px-4 py-3">Channel / pipeline</th><th className="px-4 py-3">Customer delivery</th><th className="px-4 py-3">CRM push</th><th className="px-4 py-3">Started</th><th className="px-4 py-3">Run</th></tr>
              </thead>
              <tbody className="divide-y divide-[#3A3A40]">
                {items.map(item=><tr key={item.run_id}>
                  <td className="px-4 py-4"><p className="text-sm font-medium">{item.company_name}</p><p className="mt-1 text-[10px] text-[#71717A]">Ticket {item.ticket_id.slice(0,12)}</p></td>
                  <td className="px-4 py-4 text-xs uppercase">{human(item.status)}</td>
                  <td className="px-4 py-4"><p className="font-mono text-xs">{item.latest_redacted_failure?.error_code||'Not recorded'}</p><p className="mt-1 max-w-[300px] text-xs text-[#A1A1AA]">{item.latest_redacted_failure?.redacted_summary||'No redacted failure detail recorded'}</p></td>
                  <td className="px-4 py-4 text-xs">{human(item.channel)} · {human(item.pipeline_version)}</td>
                  <td className="px-4 py-4 text-xs">{human(item.delivery_status)}</td>
                  <td className="px-4 py-4 text-xs">{human(item.crm_push_status)}</td>
                  <td className="px-4 py-4 text-xs text-[#A1A1AA]">{date(item.started_at)}</td>
                  <td className="px-4 py-4"><Link className="text-xs underline decoration-[#71717A] underline-offset-4" href={'/admin/control-room/runs/'+encodeURIComponent(item.run_id)}>Inspect run</Link></td>
                </tr>)}
              </tbody>
            </table>
          </div>
          {items.length===0?<p className="p-6 text-sm text-[#A1A1AA]">No matching exception records.</p>:null}
        </section>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-xs text-[#A1A1AA]">
          <span>{number(total)} exceptions · page {currentPage} of {totalPages}</span>
          <div className="flex gap-2">
            {currentPage>1?<Link href={href(currentPage-1)} className="rounded-md border border-[#71717A] px-3 py-2 hover:bg-[#3A3A40]">Previous</Link>:null}
            {currentPage<totalPages?<Link href={href(currentPage+1)} className="rounded-md border border-[#71717A] px-3 py-2 hover:bg-[#3A3A40]">Next</Link>:null}
          </div>
        </div>
      </>}
      <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
        <p className="text-sm font-medium">Recovery is disabled in this screen.</p>
        <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
          <p>{payload.recovery_note}</p><p>{payload.coverage_note}</p><p>{payload.privacy_note}</p>
        </div>
      </section>
    </div>
  </main>;
}