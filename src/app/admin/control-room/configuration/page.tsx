import Link from 'next/link';
import type { ReactNode } from 'react';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { backendProxy } from '@/lib/backend-proxy';

export const dynamic = 'force-dynamic';

type SettingsValue = string | number | boolean;
type ModelCandidate = {
  registry_key: string; provider: string; model_id: string; display_name: string;
  tier: string; priority: number; context_window: number;
};
type WorkerProvider = {
  provider: string; available_in_this_process: boolean; cooldown_seconds_left: number;
  recorded_calls: number; successes: number; failures: number;
};
type Payload = {
  access_scope: string;
  telemetry_status: 'available' | 'partial' | 'unavailable';
  observed_at?: string;
  data_source: string;
  application: {
    status: string;
    declared_settings: Record<string, SettingsValue> | null;
    secret_presence: Record<string, boolean> | null;
    provider_credential_presence: Record<string, boolean> | null;
    error_type: string | null;
  };
  model_registry: {
    status: string; candidate_count: number | null; candidates: ModelCandidate[] | null;
  };
  provider_pool: {
    scope: string; status: string; providers: WorkerProvider[];
  };
  configuration_change_control: { status: string; note: string };
  effective_routing_note: string;
  privacy_note: string;
  mutations_enabled: boolean;
};

const date = (value?: string) => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? '—'
    : parsed.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
};
const human = (value: string) => value.replaceAll('_', ' ');
const number = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US');

function Section({ title, detail, children }: { title: string; detail: string; children: ReactNode }) {
  return (
    <section className="mt-7 overflow-hidden rounded-xl border border-[#3A3A40] bg-[#303036]">
      <div className="border-b border-[#3A3A40] p-4">
        <h2 className="text-sm font-semibold">{title}</h2>
        <p className="mt-1 text-xs text-[#71717A]">{detail}</p>
      </div>
      <div className="p-4">{children}</div>
    </section>
  );
}
function Metric({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return (
    <article className="rounded-xl border border-[#3A3A40] bg-[#2C2C31] p-4">
      <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A1A1AA]">{label}</p>
      <p className="mt-3 text-2xl font-semibold text-[#E4E4E7]">{value}</p>
      <p className="mt-2 text-xs text-[#71717A]">{detail}</p>
    </article>
  );
}

export default async function ControlRoomConfigurationPage() {
  const token = (await cookies()).get('parwa_at')?.value;
  if (!token) redirect('/login');

  let response: Response;
  try {
    response = (await backendProxy('/api/admin/control-room/configuration', {
      method: 'GET', authToken: token,
    })).response;
  } catch {
    notFound();
  }
  if (response.status === 401) redirect('/login');
  if (response.status === 403 || response.status === 404) notFound();
  if (!response.ok) notFound();

  let payload: Payload;
  try {
    payload = await response.json() as Payload;
  } catch {
    notFound();
  }
  if (payload.access_scope !== 'platform_owner') notFound();

  const settings = payload.application.declared_settings || {};
  const secrets = payload.application.secret_presence || {};
  const credentials = payload.application.provider_credential_presence || {};
  const candidates = payload.model_registry.candidates || [];
  const workerProviders = payload.provider_pool.providers || [];

  return (
    <main className="min-h-screen bg-[#2C2C31] px-5 py-8 text-[#E4E4E7] sm:px-8">
      <div className="mx-auto max-w-7xl">
        <Link href="/admin/control-room" className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] underline decoration-[#71717A] underline-offset-4">← Command Center</Link>
        <header className="mt-6 flex flex-col gap-3 border-b border-[#3A3A40] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#A1A1AA]">SHOBH / Platform operations</p>
            <h1 className="mt-2 font-anton text-4xl tracking-wide">Platform configuration</h1>
            <p className="mt-2 max-w-3xl text-sm text-[#A1A1AA]">Safe inventory of validated application settings, Smart Router candidates, credential-presence flags and this worker's provider-pool observations. Secret values are never displayed.</p>
          </div>
          <span className="rounded-full border border-[#71717A] px-3 py-2 text-xs uppercase tracking-wider text-[#A1A1AA]">Read-only</span>
        </header>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-xs text-[#71717A]">
          <span>Observed: {date(payload.observed_at)}</span>
          <span>Source: {payload.data_source}</span>
          <span>Telemetry: {human(payload.telemetry_status)}</span>
        </div>
        <section className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric label="Environment" value={String(settings.environment ?? 'Unknown')} detail="Validated Settings object" />
          <Metric label="Application version" value={String(settings.app_version ?? 'Unknown')} detail="APP_VERSION setting" />
          <Metric label="Debug mode" value={String(settings.debug ?? 'Unknown')} detail="Declared DEBUG flag" />
          <Metric label="Model candidates" value={number(payload.model_registry.candidate_count)} detail="Static Smart Router registry entries" />
        </section>

        {payload.telemetry_status !== 'available' ? (
          <section className="mt-7 rounded-xl border border-amber-500/30 bg-[#303036] p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Configuration sources partial or unavailable</p>
            <p className="mt-2 text-sm text-[#A1A1AA]">One or more validated settings or model-registry sources could not be loaded. Unavailable fields are not filled with placeholder defaults.</p>
          </section>
        ) : null}

        <Section title="Declared application settings" detail="Validated Settings values. These values are not a guarantee that every AI call uses the same route or model.">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(settings).map(([key, value]) => (
              <div key={key} className="rounded-lg border border-[#3A3A40] bg-[#2C2C31] p-3">
                <p className="text-[10px] uppercase tracking-wider text-[#71717A]">{human(key)}</p>
                <p className="mt-2 break-words text-sm text-[#E4E4E7]">{String(value)}</p>
              </div>
            ))}
          </div>
        </Section>

        <Section title="Secret and provider-key configuration presence" detail="Only configured/missing booleans are exposed. No key, URL, token or secret value is returned.">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(secrets).map(([key, value]) => (
              <div key={key} className="flex items-center justify-between gap-3 rounded-lg border border-[#3A3A40] bg-[#2C2C31] p-3">
                <span className="text-xs text-[#A1A1AA]">{human(key)}</span>
                <span className="text-xs font-semibold">{value ? 'Configured' : 'Missing'}</span>
              </div>
            ))}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(credentials).map(([key, value]) => (
              <div key={key} className="flex items-center justify-between gap-3 rounded-lg border border-[#3A3A40] bg-[#2C2C31] p-3">
                <span className="text-xs text-[#A1A1AA]">{human(key)} provider key</span>
                <span className="text-xs font-semibold">{value ? 'Present' : 'Missing'}</span>
              </div>
            ))}
          </div>
        </Section>

        <Section title="Smart Router model candidate registry" detail="Candidate definitions and ordering, not a promise that a model is enabled, authenticated, healthy or selected for a ticket.">
          <div className="overflow-x-auto">
            <table className="min-w-[900px] w-full text-left">
              <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                <tr><th className="px-3 py-3">Provider</th><th className="px-3 py-3">Model</th><th className="px-3 py-3">Tier</th><th className="px-3 py-3">Priority</th><th className="px-3 py-3">Context window</th><th className="px-3 py-3">Registry key</th></tr>
              </thead>
              <tbody className="divide-y divide-[#3A3A40]">
                {candidates.map(item => (
                  <tr key={item.registry_key}>
                    <td className="px-3 py-3 text-xs">{item.provider}</td>
                    <td className="px-3 py-3"><p className="text-sm">{item.display_name}</p><p className="mt-1 text-xs text-[#71717A]">{item.model_id}</p></td>
                    <td className="px-3 py-3 text-xs">{human(item.tier)}</td>
                    <td className="px-3 py-3 text-xs tabular-nums">{item.priority}</td>
                    <td className="px-3 py-3 text-xs tabular-nums">{number(item.context_window)}</td>
                    <td className="px-3 py-3 font-mono text-[10px] text-[#71717A]">{item.registry_key}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {candidates.length === 0 ? <p className="text-sm text-[#A1A1AA]">The model registry is unavailable or empty.</p> : null}
        </Section>

        <Section title="Current worker provider-pool observation" detail="Volatile counters from this backend worker only. Other workers can have different state. No raw last-error messages are shown.">
          {payload.provider_pool.status === 'unavailable' ? (
            <p className="text-sm text-[#A1A1AA]">Provider-pool state unavailable.</p>
          ) : payload.provider_pool.status === 'no_activity_observed' ? (
            <p className="text-sm text-[#A1A1AA]">No provider calls or cooldown state have been observed by this worker process since startup.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-[700px] w-full text-left">
                <thead className="border-b border-[#3A3A40] text-[10px] uppercase tracking-wider text-[#71717A]">
                  <tr><th className="px-3 py-3">Provider</th><th className="px-3 py-3">Available here</th><th className="px-3 py-3">Cooldown remaining</th><th className="px-3 py-3">Calls</th><th className="px-3 py-3">Successes</th><th className="px-3 py-3">Failures</th></tr>
                </thead>
                <tbody className="divide-y divide-[#3A3A40]">
                  {workerProviders.map(item => (
                    <tr key={item.provider}>
                      <td className="px-3 py-3 text-xs">{item.provider}</td>
                      <td className="px-3 py-3 text-xs">{item.available_in_this_process ? 'Yes' : 'No'}</td>
                      <td className="px-3 py-3 text-xs tabular-nums">{item.cooldown_seconds_left}s</td>
                      <td className="px-3 py-3 text-xs tabular-nums">{number(item.recorded_calls)}</td>
                      <td className="px-3 py-3 text-xs tabular-nums">{number(item.successes)}</td>
                      <td className="px-3 py-3 text-xs tabular-nums">{number(item.failures)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>

        <section className="mt-7 rounded-xl border border-[#3A3A40] bg-[#303036] p-4">
          <p className="text-sm font-medium">Configuration changes are disabled</p>
          <div className="mt-2 space-y-1 text-xs leading-5 text-[#A1A1AA]">
            <p>{payload.configuration_change_control.note}</p>
            <p>{payload.effective_routing_note}</p>
            <p>{payload.privacy_note}</p>
          </div>
        </section>
      </div>
    </main>
  );
}
