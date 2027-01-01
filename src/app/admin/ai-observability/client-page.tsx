"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";

type LangfuseObservation = {
  id: string;
  name: string;
  model: string;
  level: string;
  start_time?: string | null;
  latency_ms?: number | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
};

type Overview = {
  access: "private_owner_only";
  generated_at: string;
  window_days: number;
  system: {
    database: { status: string; companies: number | null; users: number | null; error_code?: string };
    redis: { status: string; queue_depths: Array<{ queue: string; depth: number }>; error_code?: string };
    celery: {
      status: string;
      worker_count: number | null;
      active_tasks: number | null;
      reserved_tasks: number | null;
      workers: Array<{ name: string; pool?: string | null; concurrency?: number | null }>;
      error_code?: string;
    };
    integrations: {
      status: string;
      total_accounts?: number | null;
      accounts_by_status: Array<{ status: string; count: number }>;
      error_code?: string;
    };
  };
  langfuse: {
    status: "not_configured" | "connected" | "unavailable";
    configured: boolean;
    tracing_configured?: boolean;
    base_url?: string | null;
    project_url?: string | null;
    window_days: number;
    total_cost: number | null;
    cost_by_model: Array<{ model: string; cost: number }>;
    cost_data_complete: boolean | null;
    cost_data_warning: string | null;
    recent_observation_count: number | null;
    sampled_error_count: number | null;
    sampled_error_rate: number | null;
    sampled_average_latency_ms: number | null;
    sampled_input_tokens: number | null;
    sampled_output_tokens: number | null;
    recent_observations: LangfuseObservation[];
    error_code?: string | null;
  };
  deepeval: {
    status: "available" | "no_results" | "unavailable";
    results_folder_configured: boolean;
    available_runs: number;
    latest_run: null | {
      file: string;
      created_at: string;
      total_cases: number | null;
      passed_cases: number | null;
      failed_cases: number | null;
    };
  };
  privacy: {
    customer_payloads_returned: false;
    credentials_returned: false;
    visible_to_tenant_users: false;
  };
};

type ApiError = {
  detail?: {
    code?: string;
    message?: string;
    owner_user_id?: string;
  };
};

function StatusPill({ status }: { status: string }) {
  const positive = status === "connected" || status === "available";
  const warning = status === "not_configured" || status === "no_results";
  const className = positive
    ? "border-emerald-400/20 bg-emerald-400/10 text-emerald-300"
    : warning
      ? "border-amber-400/20 bg-amber-400/10 text-amber-300"
      : "border-rose-400/20 bg-rose-400/10 text-rose-300";

  const label = status.replaceAll("_", " ");
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium capitalize ${className}`}>
      <span className="mr-2 h-1.5 w-1.5 rounded-full bg-current" />
      {label}
    </span>
  );
}

function MetricCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-[#303036] p-4 sm:p-5">
      <p className="text-xs font-medium uppercase tracking-[0.14em] text-zinc-500">{label}</p>
      <p className="mt-3 text-2xl font-semibold tracking-tight text-zinc-100">{value}</p>
      {detail ? <p className="mt-1 text-xs text-zinc-500">{detail}</p> : null}
    </div>
  );
}

function formatDate(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

export default function InternalAIObservabilityPage() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [days, setDays] = useState(7);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ownerUserId, setOwnerUserId] = useState<string | null>(null);
  const requestSequence = useRef(0);

  const loadOverview = useCallback(async (nextDays = days, quiet = false) => {
    const requestId = ++requestSequence.current;
    if (quiet) setRefreshing(true);
    else {
      setLoading(true);
      setError(null);
      setOwnerUserId(null);
    }

    try {
      const response = await fetch(
        `/api/internal/ai-observability/overview?days=${nextDays}`,
        { method: "GET", credentials: "include", cache: "no-store" },
      );
      const payload = await response.json().catch(() => ({}));

      // A slower response for an older time window must never overwrite the
      // most recently requested window.
      if (requestId !== requestSequence.current) return;

      if (response.status === 403) {
        const apiError = payload as ApiError;
        setOverview(null);
        setOwnerUserId(apiError.detail?.owner_user_id || null);
        setError(
          apiError.detail?.message ||
          "This internal dashboard is restricted to its authorised owner.",
        );
        return;
      }
      if (!response.ok) {
        if (!quiet) {
          const apiError = payload as ApiError;
          setOverview(null);
          setError(apiError.detail?.message || "Unable to load the private observability overview.");
        }
        return;
      }

      setOverview(payload as Overview);
      setError(null);
    } catch {
      // A transient polling failure should not blank a working dashboard.
      if (!quiet && requestId === requestSequence.current) {
        setOverview(null);
        setError("SHOBH's backend could not be reached. Check the backend connection and try again.");
      }
    } finally {
      if (requestId === requestSequence.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [days]);

  useEffect(() => {
    void loadOverview(days);
  }, [days, loadOverview]);

  // Keep the private operations view current without requiring manual refresh.
  useEffect(() => {
    const interval = window.setInterval(() => {
      void loadOverview(days, true);
    }, 30_000);
    return () => window.clearInterval(interval);
  }, [days, loadOverview]);

  const langfuse = overview?.langfuse;
  const deepeval = overview?.deepeval;
  const totalCost = langfuse?.total_cost;
  const latestRun = deepeval?.latest_run;

  return (
    <main className="min-h-screen bg-[#2C2C31] px-4 py-6 text-zinc-100 sm:px-8 sm:py-9" style={{ fontFamily: "Archivo, sans-serif" }}>
      <div className="mx-auto max-w-7xl">
        <header className="mb-8 flex flex-col gap-5 border-b border-white/[0.07] pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <div className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-zinc-500">
              <Image src="/shobh-logo.png" alt="SHOBH" width={28} height={28} priority />
              <span style={{ fontFamily: "Anton, sans-serif" }}>SHOBH</span>
              <span className="text-zinc-700">/</span>
              <span>Internal systems</span>
              <span className="rounded-full border border-amber-400/20 bg-amber-400/10 px-2 py-0.5 text-[10px] text-amber-300">Private</span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl" style={{ fontFamily: "Archivo, sans-serif" }}>Private operations centre</h1>
            <p className="mt-2 max-w-2xl text-sm text-zinc-400">
              Internal view of SHOBH's AI activity and evaluation runs. This page is not part of any customer workspace.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="observability-window">Time window</label>
            <select
              id="observability-window"
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              className="h-10 rounded-xl border border-white/10 bg-[#303036] px-3 text-sm text-zinc-200 outline-none focus:border-zinc-500"
            >
              <option value={1}>Last 24 hours</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
            </select>
            <button
              type="button"
              onClick={() => void loadOverview(days, true)}
              disabled={loading || refreshing}
              className="h-10 rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 transition hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </header>

        {loading ? (
          <div className="rounded-2xl border border-white/[0.07] bg-[#303036] p-8 text-sm text-zinc-400">
            Loading private AI observability data…
          </div>
        ) : error ? (
          <section className="rounded-2xl border border-amber-400/20 bg-amber-400/[0.06] p-5 sm:p-6">
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-amber-300" />
              <h2 className="text-sm font-semibold text-amber-200">Private access setup required</h2>
            </div>
            <p className="mt-3 max-w-3xl text-sm leading-6 text-zinc-300">{error}</p>
            {ownerUserId ? (
              <div className="mt-4 rounded-xl border border-white/10 bg-black/20 p-4">
                <p className="text-xs text-zinc-500">Your authenticated platform-admin User ID</p>
                <code className="mt-2 block break-all text-sm text-zinc-100">{ownerUserId}</code>
                <p className="mt-3 text-xs leading-5 text-zinc-500">
                  Add this exact value to the backend environment variable
                  <code className="mx-1 rounded bg-white/[0.06] px-1.5 py-0.5 text-zinc-300">SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID</code>
                  before opening this page again. Do not put it in frontend variables.
                </p>
                <button
                  type="button"
                  onClick={() => void navigator.clipboard?.writeText(ownerUserId)}
                  className="mt-3 rounded-lg border border-white/10 px-3 py-1.5 text-xs text-zinc-300 hover:bg-white/[0.06]"
                >
                  Copy User ID
                </button>
              </div>
            ) : null}
          </section>
        ) : overview ? (
          <>
            <section className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Langfuse connection"
                value={langfuse?.status === "connected" ? "Connected" : langfuse?.status === "not_configured" ? "Not configured" : "Unavailable"}
                detail={langfuse?.base_url || "Set the backend-only Langfuse environment variables"}
              />
              <MetricCard
                label="Recorded LLM cost"
                value={totalCost === null || totalCost === undefined ? "—" : `${totalCost.toFixed(4)}`}
                detail={langfuse?.cost_data_warning || `Last ${days} day${days === 1 ? "" : "s"} · Langfuse-reported cost`}
              />
              <MetricCard
                label="Observations sampled"
                value={langfuse?.recent_observation_count === null || langfuse?.recent_observation_count === undefined ? "—" : String(langfuse.recent_observation_count)}
                detail="Up to 25 recent metadata rows"
              />
              <MetricCard
                label="Sample error rate"
                value={langfuse?.sampled_error_rate === null || langfuse?.sampled_error_rate === undefined ? "—" : `${(langfuse.sampled_error_rate * 100).toFixed(1)}%`}
                detail={langfuse?.sampled_error_count === null || langfuse?.sampled_error_count === undefined ? "No sample available" : `${langfuse.sampled_error_count} error-level observations in the sample`}
              />
              <MetricCard
                label="Avg latency (sample)"
                value={langfuse?.sampled_average_latency_ms === null || langfuse?.sampled_average_latency_ms === undefined ? "—" : `${langfuse.sampled_average_latency_ms.toFixed(0)} ms`}
                detail="Recent observations only, not a full-period percentile"
              />
              <MetricCard
                label="Tokens (sample)"
                value={langfuse?.sampled_input_tokens === null && langfuse?.sampled_output_tokens === null ? "—" : `${langfuse?.sampled_input_tokens ?? "—"} / ${langfuse?.sampled_output_tokens ?? "—"}`}
                detail="Input / output tokens when recorded by the SDK"
              />
              <MetricCard
                label="DeepEval result files"
                value={String(deepeval?.available_runs ?? 0)}
                detail={latestRun ? `Latest: ${formatDate(latestRun.created_at)}` : "No evaluation result found yet"}
              />
            </section>

            <section className="mb-6 rounded-2xl border border-white/[0.07] bg-[#2C2C31] p-5 sm:p-6">
              <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-zinc-500">Runtime infrastructure</p>
                  <h2 className="mt-1 text-lg font-semibold text-zinc-100" style={{ fontFamily: "Archivo, sans-serif" }}>Live system operations</h2>
                  <p className="mt-1 text-xs text-zinc-500">Live probes of SHOBH's database, Redis broker, Celery workers and connected integration accounts.</p>
                </div>
                <span className="rounded-full border border-white/[0.09] px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-zinc-400">Owner control room</span>
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[10px] uppercase tracking-[0.16em] text-zinc-500">Database</p>
                    <StatusPill status={overview.system.database.status} />
                  </div>
                  <p className="mt-3 text-xl font-semibold text-zinc-100">{overview.system.database.companies ?? "—"} <span className="text-xs font-normal text-zinc-500">companies</span></p>
                  <p className="mt-1 text-xs text-zinc-500">{overview.system.database.users ?? "—"} users · SQL connectivity probe</p>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[10px] uppercase tracking-[0.16em] text-zinc-500">Redis broker</p>
                    <StatusPill status={overview.system.redis.status} />
                  </div>
                  <p className="mt-3 text-xl font-semibold text-zinc-100">{overview.system.redis.status === "connected" ? overview.system.redis.queue_depths.reduce((sum, item) => sum + item.depth, 0) : "—"}</p>
                  <p className="mt-1 text-xs text-zinc-500">Queued messages across configured queues</p>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[10px] uppercase tracking-[0.16em] text-zinc-500">Celery workers</p>
                    <StatusPill status={overview.system.celery.status} />
                  </div>
                  <p className="mt-3 text-xl font-semibold text-zinc-100">{overview.system.celery.worker_count ?? "—"}</p>
                  <p className="mt-1 text-xs text-zinc-500">{overview.system.celery.active_tasks ?? "—"} active · {overview.system.celery.reserved_tasks ?? "—"} reserved tasks</p>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[10px] uppercase tracking-[0.16em] text-zinc-500">Integration accounts</p>
                    <StatusPill status={overview.system.integrations.status} />
                  </div>
                  <p className="mt-3 text-xl font-semibold text-zinc-100">{overview.system.integrations.total_accounts ?? "—"}</p>
                  <p className="mt-1 text-xs text-zinc-500">Tenant connections registered in SHOBH</p>
                </div>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.15em] text-zinc-400">Background queues</h3>
                  {overview.system.redis.queue_depths.length ? (
                    <div className="space-y-3">
                      {overview.system.redis.queue_depths.map((item) => {
                        const maxDepth = Math.max(1, ...overview.system.redis.queue_depths.map((entry) => entry.depth));
                        const width = Math.max(0, Math.min(100, (item.depth / maxDepth) * 100));
                        return (
                          <div key={item.queue}>
                            <div className="mb-1 flex items-center justify-between gap-3 text-xs">
                              <span className="font-mono text-zinc-400">{item.queue}</span>
                              <span className="font-mono text-zinc-200">{item.depth}</span>
                            </div>
                            <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                              <div className="h-full rounded-full bg-[#A1A1AA]" style={{ width: `${width}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-sm text-zinc-500">Queue depths are unavailable until Redis is connected.</p>
                  )}
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-[#303036] p-4">
                  <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.15em] text-zinc-400">Workers & integration status</h3>
                  {overview.system.celery.workers.length ? (
                    <div className="mb-4 space-y-2">
                      {overview.system.celery.workers.map((worker) => (
                        <div key={worker.name} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-black/10 px-3 py-2 text-xs">
                          <span className="max-w-[70%] truncate font-mono text-zinc-300">{worker.name}</span>
                          <span className="text-zinc-500">{worker.concurrency ?? "?"} concurrency</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="mb-4 text-sm text-zinc-500">No Celery worker replied to the inspection request.</p>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {overview.system.integrations.accounts_by_status.map((item) => (
                      <span key={item.status} className="rounded-lg border border-white/[0.07] bg-black/10 px-3 py-2 text-xs text-zinc-300">
                        <span className="capitalize">{item.status.replaceAll("_", " ")}</span>
                        <span className="ml-2 font-mono text-zinc-100">{item.count}</span>
                      </span>
                    ))}
                    {!overview.system.integrations.accounts_by_status.length ? (
                      <span className="text-xs text-zinc-500">No integration account status records available.</span>
                    ) : null}
                  </div>
                </div>
              </div>
              <p className="mt-4 text-[11px] leading-5 text-zinc-600">
                Queue depths are Redis broker list lengths. Worker activity comes from Celery inspection. Unavailable probes are shown as unavailable—not as zero.
              </p>
            </section>

            <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <div className="rounded-2xl border border-white/[0.07] bg-[#303036] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold">Langfuse</h2>
                    <p className="mt-1 text-xs text-zinc-500">Tracing, model activity and cost</p>
                  </div>
                  <StatusPill status={langfuse?.status || "unavailable"} />
                </div>

                {langfuse?.status === "not_configured" ? (
                  <div className="mt-6 rounded-xl border border-dashed border-white/10 p-5">
                    <p className="text-sm font-medium text-zinc-200">Langfuse is not connected yet</p>
                    <p className="mt-2 text-sm leading-6 text-zinc-500">
                      Configure LANGFUSE_BASE_URL, LANGFUSE_PROJECT_ID and LANGFUSE_SECRET_KEY on the backend. Keep the secret key out of browser and NEXT_PUBLIC variables.
                    </p>
                  </div>
                ) : langfuse?.status === "unavailable" ? (
                  <div className="mt-6 rounded-xl border border-rose-400/15 bg-rose-400/[0.04] p-4">
                    <p className="text-sm text-rose-200">Langfuse could not be queried.</p>
                    <p className="mt-1 text-xs text-zinc-500">Diagnostic code: {langfuse.error_code || "unknown"}</p>
                  </div>
                ) : (
                  <>
                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      <StatusPill status={langfuse?.tracing_configured ? "connected" : "not_configured"} />
                      <span className="text-xs text-zinc-500">
                        {langfuse?.tracing_configured
                          ? "SHOBH pipeline tracing credentials are configured."
                          : "API is reachable, but SHOBH trace ingestion still needs LANGFUSE_PUBLIC_KEY."}
                      </span>
                    </div>
                    <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs text-zinc-500">{langfuse?.base_url}</span>
                      {langfuse?.project_url ? (
                        <a
                          href={langfuse.project_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs font-medium text-zinc-200 underline decoration-white/20 underline-offset-4 hover:text-white"
                        >
                          Open Langfuse
                        </a>
                      ) : null}
                    </div>
                    <div className="mt-5">
                      <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-zinc-500">Cost by model</h3>
                      {langfuse?.cost_data_warning ? (
                        <p className="mb-3 rounded-lg border border-amber-400/15 bg-amber-400/[0.05] p-3 text-xs leading-5 text-amber-200">
                          {langfuse.cost_data_warning}
                        </p>
                      ) : null}
                      {langfuse?.cost_by_model?.length ? (
                        <div className="space-y-3">
                          {langfuse.cost_by_model.map((item) => (
                            <div key={item.model} className="flex items-center justify-between gap-4 border-b border-white/[0.05] pb-2 last:border-0">
                              <span className="truncate text-sm text-zinc-300">{item.model}</span>
                              <span className="shrink-0 font-mono text-sm text-zinc-100">${item.cost.toFixed(4)}</span>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="rounded-xl border border-dashed border-white/10 p-4 text-sm text-zinc-500">
                          No cost records returned for this time window.
                        </p>
                      )}
                    </div>
                    <div className="mt-6">
                      <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-zinc-500">Recent observations</h3>
                      {langfuse?.recent_observations?.length ? (
                        <div className="overflow-x-auto">
                          <table className="w-full min-w-[460px] text-left text-xs">
                            <thead className="text-zinc-500">
                              <tr>
                                <th className="pb-2 font-medium">Step</th>
                                <th className="pb-2 font-medium">Model</th>
                                <th className="pb-2 font-medium">Level</th>
                                <th className="pb-2 text-right font-medium">Latency</th>
                                <th className="pb-2 text-right font-medium">Tokens in/out</th>
                                <th className="pb-2 text-right font-medium">Started</th>
                              </tr>
                            </thead>
                            <tbody>
                              {langfuse.recent_observations.map((item) => (
                                <tr key={item.id} className="border-t border-white/[0.05]">
                                  <td className="max-w-[150px] truncate py-2.5 pr-3 text-zinc-300">{item.name}</td>
                                  <td className="max-w-[140px] truncate py-2.5 pr-3 text-zinc-400">{item.model}</td>
                                  <td className="py-2.5 pr-3 text-zinc-500">{item.level}</td>
                                  <td className="py-2.5 pr-3 text-right font-mono text-zinc-400">{item.latency_ms === null || item.latency_ms === undefined ? "—" : `${item.latency_ms.toFixed(0)} ms`}</td>
                                  <td className="py-2.5 pr-3 text-right font-mono text-zinc-400">{item.input_tokens ?? "—"} / {item.output_tokens ?? "—"}</td>
                                  <td className="py-2.5 text-right text-zinc-500">{formatDate(item.start_time)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <p className="rounded-xl border border-dashed border-white/10 p-4 text-sm text-zinc-500">
                          No observations found for this time window.
                        </p>
                      )}
                    </div>
                  </>
                )}
              </div>

              <div className="rounded-2xl border border-white/[0.07] bg-[#303036] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold">DeepEval</h2>
                    <p className="mt-1 text-xs text-zinc-500">Offline test runs and regression checks</p>
                  </div>
                  <StatusPill status={deepeval?.status || "no_results"} />
                </div>

                {latestRun ? (
                  <div className="mt-5 space-y-4">
                    <div className="rounded-xl border border-white/[0.07] bg-black/10 p-4">
                      <p className="text-xs text-zinc-500">Latest run</p>
                      <p className="mt-2 break-all text-sm font-medium text-zinc-200">{latestRun.file}</p>
                      <p className="mt-1 text-xs text-zinc-500">{formatDate(latestRun.created_at)}</p>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <MetricCard label="Cases" value={latestRun.total_cases === null ? "—" : String(latestRun.total_cases)} />
                      <MetricCard label="Passed" value={latestRun.passed_cases === null ? "—" : String(latestRun.passed_cases)} />
                      <MetricCard label="Failed" value={latestRun.failed_cases === null ? "—" : String(latestRun.failed_cases)} />
                    </div>
                    <p className="text-xs leading-5 text-zinc-500">
                      DeepEval writes local test-run JSON files. This panel reads their summary only; test prompts and outputs are not displayed here.
                    </p>
                  </div>
                ) : (
                  <div className="mt-6 rounded-xl border border-dashed border-white/10 p-5">
                    <p className="text-sm font-medium text-zinc-200">No DeepEval runs found yet</p>
                    <p className="mt-2 text-sm leading-6 text-zinc-500">
                      Once the DeepEval test suite runs and saves its test_run_*.json output to DEEPEVAL_RESULTS_FOLDER, its latest run will appear here.
                    </p>
                  </div>
                )}
              </div>
            </section>

            <section className="mt-5 rounded-2xl border border-white/[0.07] bg-[#303036] p-5">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-300" />
                <h2 className="text-sm font-semibold">Private data boundary</h2>
              </div>
              <p className="mt-2 text-sm leading-6 text-zinc-400">
                This page is protected by a platform-admin check and a separate owner User ID allowlist. Langfuse credentials stay on the backend. The dashboard does not request or display customer prompts, replies, or message content.
              </p>
            </section>
            <p className="mt-5 text-right text-[11px] text-zinc-600">
              Updated {formatDate(overview.generated_at)} · Internal owner view only
            </p>
          </>
        ) : null}
      </div>
    </main>
  );
}
