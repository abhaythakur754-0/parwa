# SHOBH Control Room — Detailed Implementation Map

**Status:** All 13 owner-console areas have an initial read-only delivery on main. Production acceptance is still gated on the live PostgreSQL reader, explicit owner allowlisting, live end-to-end ticket verification and the remaining durable health/audit/recovery/configuration work.
**Repository:** `abhaythakur754-0/parwa`  
**Branch:** `main`  
**Reviewed main commit:** `cd6bee2dc1192876a32c13a0944865c2cdc0ff0d`
**Date:** 2 January 2027  
**Purpose:** A private, owner-only operations console for observing, diagnosing, controlling and safely recovering the whole SHOBH platform.

## Current implementation status — 2 January 2027

### Implemented in the current main line

- Owner-only backend routes for the Control Room overview, recent operation records and individual run timelines.
- A durable operation-run / operation-event ledger. Pipeline attempts have distinct run and trace IDs; event metadata is allowlisted and excludes customer prompts, completions, message bodies, credentials and raw tool inputs.
- Command Center metrics derived from companies, active users, tickets and recorded pipeline runs, with source and observation time. Ticket/run activity uses an explicit seven-day window; unavailable values are not represented as zero.
- A filterable Live Operations view for company, ticket, status, channel, agent, pipeline, provider and time range, with 15-second visible-page refresh and manual pause/resume controls.
- Run investigation with recorded stage events and separate ticket, delivery and CRM outcomes. A completed run is not proof of customer delivery.
- Agent Monitoring reads actual `ai_agent_assignments` records and durable pipeline executions attributed to the selected agent. Runtime health is explicitly not instrumented, and mutation controls remain disabled.
- Platform Insights aggregates existing durable usage, legacy QA scores, configured agents, integrations, audit metadata and transaction totals without claiming live provider availability, costs or incident health.
- Quality & Evaluations reads `qa_report_card` summary fields, separates deterministic CLARA outcomes from model-judged officer reviews and excludes customer excerpts, evidence/checklists and officer notes.
- Models & AI Providers reads the global provider catalogue, safe aggregate tenant configuration counts and stored model-usage samples. Live health, circuit state, token provenance, usage-log completeness and model costs remain explicitly unknown.
- Integrations & Channels aggregates stored integration status and last-sync fields, the global channel catalogue and ticket intake by channel. The platform reader excludes credentials, settings JSON, webhook secrets and free-form integration errors; live delivery/connection health remains uninstrumented.
- Companies & Accounts provides a read-only tenant directory with stored plan/subscription/trial state and aggregates for users, ticket backlog/SLA flags, agent counters and integration records. It excludes emails, user names, ticket content, payment identifiers and secrets; account mutations remain disabled.
- Infrastructure & Queues provides point-in-time database/Redis/Celery probes and durable Jarvis queue plus ticket-pipeline counts. It excludes message/response payloads and identities; uptime history, host resources, per-task queue depth from Celery inspection and durable DLQ analytics remain unavailable.
- Incidents & Recovery lists failed, degraded and escalated pipeline runs with redacted event summaries. Retry/replay is disabled because the legacy DLQ retry route only marks an entry and does not re-execute the graph.
- Security & Audit reads existing tenant audit metadata without before/after values or network metadata. It explicitly does not claim a platform-scope immutable owner-action log or audit every Control Room read.
- Usage & Cost aggregates stored daily ticket/voice metering, recorded model usage samples and billing-ledger totals by currency/status/type. Provider cost, margin and cost per ticket remain unknown until verified rate-card and provider-reported usage coverage exist.
- A separate read-only platform-wide PostgreSQL connection. Production access requires dedicated reader/login roles and verification of role attributes, grants and read-only transaction mode. SQLite remains available for local/CI tests.
- Production database, environment, CI, deployment and go/no-go instructions are documented in docs/SHOBH_CONTROL_ROOM_PRODUCTION_READINESS.md.

### Production setup and verification boundaries

- Apply Alembic migration `060_qa_report_card` before running the updated `backend/scripts/setup_control_room_reader.sql` grant script. The script provisions reader/login roles; it is not automatically run by application startup and must be applied by a database administrator after review.
- Set `SHOBH_CONTROL_ROOM_DATABASE_URL` to the dedicated `shobh_control_room_login` connection in the backend secret store. Do not reuse the tenant application's `DATABASE_URL`.
- Until the reader role is configured and verified, platform-wide metrics must show unavailable, not zero.
- Passing GitHub CI validates the checks that ran; it does not prove production reader credentials are provisioned or that live production database queries work.

### Remaining production capability work

Initial read-only pages now exist for all 13 areas, but several deeper capabilities are intentionally not claimed as complete:

- Durable provider health/circuit transitions, per-worker identity/heartbeat, full LLM-call instrumentation and verified model-cost rate cards.
- Live integration/channel health probes and append-only health-test history.
- Full company detail, account changes and subscription/billing operations with audited safeguards.
- Historical infrastructure/host metrics and durable per-queue task lifecycle visibility.
- A unified incident model spanning provider, queue, integration and ticket pipeline failures.
- Safe graph replay/recovery only after idempotency and external side effects can be proven and verified.
- A platform-scope immutable audit ledger that records Control Room reads, exports, rejected access and privileged actions.
- Versioned platform/tenant configuration with validate, preview, apply, verify and rollback.
- Live Render/PostgreSQL verification for the actual deployed workspace and production secrets.

All of these must use real sources and explicit evidence/freshness labels; no mock cards or fabricated states are acceptable.

---

## 1. Executive definition

The Control Room is not another tenant dashboard and not a collection of unrelated charts. It is SHOBH's internal operating system for the platform owner.

It must let the owner answer five questions:

1. Is the whole platform healthy right now?
2. Are customer tickets being processed, acted on and delivered correctly?
3. Are the AI pipeline, agents, tools, models and integrations behaving correctly?
4. What is broken, what caused it, who or what is affected, and how serious is it?
5. What safe corrective action can be taken, and did that action actually fix the problem?

The Control Room must connect detection → investigation → explanation → action → verification → audit. An alert that cannot lead to an investigation is incomplete. An action that cannot be verified is not a successful recovery.

### Non-negotiable product rules

- The Control Room is only for the platform owner / explicitly allowlisted platform administrators.
- Tenant users must not see the Control Room, its navigation, cross-tenant data, provider/model internals, internal quality signals, or platform controls.
- Every backend endpoint must enforce authorization. Hiding a frontend route is not security.
- All cross-company views must be built as dedicated platform-admin queries. Do not reuse a tenant endpoint and trust a client-supplied company ID.
- Customer prompts, responses, attachments, credentials, access tokens, payment details and raw integration secrets must not be copied into general-purpose operational event records.
- Operational telemetry should use IDs, structured outcomes, redacted error summaries and safe metadata. A privileged, separately audited ticket-detail view may retrieve original customer content when it is genuinely required to investigate a support case.
- Every metric must show its source and freshness. Distinguish measured, database-derived, in-memory, estimated, heuristic, inferred and unavailable data.
- Never display an invented uptime, a zero that actually means “not measured”, or an AI quality score as proof of factual correctness.
- Dangerous actions require permission checks, precondition checks, idempotency and explicit confirmation. External side effects must be verified.
- The implementation must remain host-neutral. No Render deployment or Render-specific infrastructure is part of this plan.
- The owner UI should use SHOBH's existing visual identity: dark grey surfaces, silver/light grey accents, Archivo body typography and the existing Anton wordmark. Reuse the genuine repository assets; do not invent a replacement logo.

---

## 2. Repository-review baseline and evidence labels

Graphify is useful for understanding the code structure, but the indexed repository snapshot was approximately 21 days behind the reviewed `main` branch and was structure-only. The important findings below were checked against files from the current GitHub `main` commit listed above. Graphify should be re-indexed before using it as a source of truth for later implementation work.

Use these evidence labels in the UI and in the implementation:

| Label | Meaning | Example |
|---|---|---|
| **Durable / recorded** | Written to a database table or durable queue | Ticket status, QA report-card row, DLQ row |
| **Live probe** | Measured by a real check at the displayed timestamp | Database SELECT 1 latency, Redis PING |
| **In-memory / process-local** | Exists only in the running process and can disappear on restart | ProviderPool counters, AIMonitoringService records, CallLifecycleManager history |
| **Derived** | Calculated from durable records with a stated formula and time window | Ticket resolution rate |
| **Estimated** | Approximation, not provider-reported usage | Text-length token estimate |
| **Heuristic / model-judged** | Signal generated by code rules or an LLM judge, not ground truth | Node 6 quality score, QA officer verdict |
| **Unavailable / not instrumented** | The system does not currently measure it | Real Celery completed/failed totals from the current system-health response |

Every data card should expose: source, time window, last updated time, sample count, and whether the value is measured, derived, estimated or unavailable.

### Current main-branch facts

- The current `main` commit at this status snapshot is `5146723`.
- The previous private observability prototype, PR #38 from `feature/private-ai-ops-dashboard`, is still open and unmerged. It is not part of `main`. Treat it as a reference/prototype, not as an already-installed Control Room.
- Existing tenant dashboard pages such as `/dashboard/qa`, integrations, tickets, agents and Jarvis are not owner-only pages.
- `/dashboard/monitoring` currently redirects to tickets. A finished monitoring dashboard is not already present.
- The platform already contains useful operational services and data models. The primary gap is unified, durable instrumentation and secure owner-only APIs, not a lack of business logic.

---

## 3. Control Room navigation and screen inventory

The proposed private UI entry point is:

- **Frontend:** `/admin/control-room`
- **Frontend API proxy namespace:** `/api/internal/control-room/*`
- **Backend owner API namespace:** `/api/admin/control-room/*`

The owner overview, run list, run detail and backend API routes exist. Broader section routes and a shared navigation shell remain to be implemented.

Recommended navigation:

1. Command Center
2. Live Operations
3. Pipeline & Run Explorer
4. Agent Control
5. Quality & Evaluations
6. Models & AI Providers
7. Integrations & Channels
8. Companies & Accounts
9. Infrastructure & Queues
10. Incidents & Recovery
11. Usage & Cost
12. Security & Audit
13. Platform Configuration

The Control Room should have one shared owner-only shell, a persistent incident/health indicator, a global search for ticket/run/company/agent/integration IDs, a time-range selector, and a command palette for safe operational actions.

---

## 4. Detailed screen implementation map

### Screen 01 — Command Center

**Owner question:** What is happening across SHOBH right now, and what requires my attention?

**First-screen layout**

- Overall platform state: healthy / degraded / down / unknown.
- Active critical incidents and unresolved alerts.
- Tickets received, processing, resolved, reopened, CRM-pending and failed.
- Active pipeline runs and oldest-running age.
- Agent activity and saturation.
- Provider availability, fallback activity and model errors.
- Integration/channel failures.
- Queue backlog, failed jobs and DLQ count.
- Quality failures, unsupported claims, QA officer failures and unresolved reviews.
- Recent owner actions and recovery outcomes.

**Existing sources**

| Data | Existing source |
|---|---|
| Companies and company status | `backend/database/models/core.py` — `Company`; `backend/app/api/admin.py` — `GET /api/admin/clients`, `GET /api/admin/clients/{company_id}` |
| Users and platform-admin flag | `backend/database/models/core.py` — `User` |
| Ticket statuses, priority, channel, assignment, reopen count and SLA fields | `backend/database/models/tickets.py` — `Ticket` |
| Ticket analytics | `backend/app/services/ticket_analytics_service.py`; `backend/app/api/ticket_analytics.py` |
| QA counts and flags | `backend/database/models/qa_score.py` — `QAReportCard`; `backend/app/services/qa_service.py` |
| Jarvis awareness snapshots | `backend/database/models/jarvis_cc.py` — `JarvisAwarenessSnapshot` |
| DLQ totals | `backend/app/core/parwa_pipeline/dlq.py`; `backend/app/api/dlq.py` |
| Basic service state | `backend/app/api/system_health.py` |
| Tenant-level monitoring sample | `backend/app/core/ai_monitoring_service.py` |

**Existing limitations**

- The existing ticket analytics service is scoped to one company. It cannot be presented as a platform-wide aggregate without a new platform-admin query.
- The Jarvis awareness snapshot stores a useful summary, but it is not a complete event ledger for all platform companies and all pipeline runs.
- The system-health response generates alerts from the latest probe. These alerts are not, by themselves, a durable incident history.
- Some metrics currently available are process-local or estimated. They must not be combined with database totals as if they had the same reliability.

**New work**

- Build one owner-only overview API that aggregates all companies without leaking credentials or customer message content.
- Add a durable incident/alert record with severity, affected service, first-seen time, last-seen time, status, acknowledged-by, resolution and linked run IDs.
- Calculate platform metrics directly from the relevant database tables and state their exact time window.
- Use a shared timestamp and freshness metadata in the response so the frontend does not combine stale and current data silently.

**Owner actions**

- Open the affected incident.
- Navigate to a company, ticket, run, provider or integration.
- Acknowledge an incident.
- Start a permitted diagnostic check.
- Open a recovery workflow.

Acknowledge must not mean resolve. An incident is resolved only after the underlying failure is no longer present or an explicit human resolution is recorded.

---

### Screen 02 — Live Operations

**Owner question:** What is SHOBH doing at this moment?

**Required views**

- Live ticket processing feed.
- Active run count and run age.
- Ticket lifecycle status changes.
- Pipeline stage starts, completions, skips, retries and failures.
- Action/tool execution status.
- Customer delivery attempts and channel fallback.
- CRM push-back status.
- Escalation and pending-approval events.
- Filter by company, ticket, channel, variant, pipeline node, agent, provider, status and time.

**Existing sources**

- Ticket and ticket-message records: `backend/database/models/tickets.py`.
- Ticket status transition logic: `backend/app/services/ticket_state_machine.py`, `backend/app/services/ticket_lifecycle_service.py`, `backend/app/api/ticket_lifecycle.py`.
- Ticket event emission: `backend/app/core/ticket_events.py`.
- Main graph: `backend/app/core/parwa_pipeline/graph_v2.py`.
- Pipeline execution state: `backend/app/core/parwa_pipeline/state_v2.py`.
- Call lifecycle: `backend/app/core/call_lifecycle.py`.
- Delivery: `backend/app/core/parwa_pipeline/nodes/node_6_5_deliver.py`.
- CRM push-back and delivery state fields: `PipelineV2State` in `state_v2.py`.
- Realtime frontend health/event store: `src/lib/system-health-store.ts`, `src/components/dashboard/SystemHealthMonitor.tsx`.

**Critical pipeline flow to visualize**

The actual V2 graph has multiple paths, not one flat sequence:

1. Node 1 — ingest and classify.
2. Jarvis Awareness — inject pause, alert and co-pilot state.
3. Lane decision:
   - INSTANT → simple finalization.
   - QUICK → Node 7 simple resolver.
   - FULL → Node 2 smart routing.
4. Node 2 — choose route, tier, agent and tool.
5. Node 3 — knowledge retrieval.
6. Node 3.5 — few-shot injection.
7. Simple path → Node 7; complex path → Node 4 reasoning.
8. Node 4.5 — Chain-of-Verification.
9. Node 5 — act and verify.
10. Node 6 — quality and formatting.
11. Quality pass → finalization; failed quality can loop to Node 4; exhausted or unsafe paths can go to Node 8.
12. Terminal paths flow through Node 6.5 delivery, which dispatches to a customer channel and may then push the result to the CRM.

The UI must show which path was actually taken. A skipped node is not a failure. A response marked resolved before customer delivery must not be represented as “delivered”.

**What exists but is not enough**

- `CallLifecycleManager` records stage executions, timings, retries and events, but its active records and history are held in process memory. History is capped per company and can disappear after a restart.
- The lifecycle's declared stages are a legacy/high-level lifecycle, not an exact one-to-one trace of every V2 LangGraph node.
- LangGraph checkpoints use the ticket ID as the thread ID in `graph_v2.py`, but a checkpoint alone is not an easy-to-query operational event history.
- Pipeline state contains valuable data such as selected agent, provider tier, quality details, action audit, delivery status, CRM push status, loop count, errors and escalation reasons. Those values are not yet exposed as one durable run trace for the owner.

**New instrumentation**

- Create a durable run record at pipeline entry.
- Assign a unique `run_id` and `trace_id` per execution attempt. Keep the ticket ID as the business object ID; do not use it as the only trace identity because a ticket may be retried or reprocessed.
- Record each graph node's start, end, duration, outcome, retry count and safe result summary.
- Record graph edge/lane choices and why a path was selected.
- Record each tool call's name, integration, idempotency key hash, execution result, verification result and external reference ID. Do not store raw credentials or full input payloads.
- Record customer delivery attempts separately from CRM push-back attempts.
- Record the final ticket status separately from customer delivery status and CRM sync status.
- Emit live updates through the existing event infrastructure, but persist the event before or atomically with publishing where practical. Realtime delivery must not be the sole source of truth.

**Owner actions**

- Open a run trace.
- Inspect a failed node or tool call.
- Open the related ticket (with privileged content access separately audited).
- Retry an eligible failed run through the safe recovery workflow.
- Pause the affected company/channel/agent only after previewing the scope.

---

### Screen 03 — Pipeline & Run Explorer

**Owner question:** Why did this specific ticket take this path, and where did it fail?

**Required detail panel**

- Run/ticket/company IDs and timestamps.
- Pipeline version, variant tier and lane.
- Classification, intent and complexity.
- Selected agent, tool and provider.
- Retrieved knowledge document IDs, scores and versions.
- Each node's timing and outcome.
- Quality component values and CoVe claim results.
- Action audit and approval state.
- Retry/loop history.
- Delivery channel, attempts, message reference and fallback.
- CRM provider, attempts, push status and related DLQ ID.
- Redacted error detail and linked incident.
- Final ticket status, delivery status and CRM status as three separate facts.

**Existing sources**

- `backend/app/core/parwa_pipeline/graph_v2.py`
- `backend/app/core/parwa_pipeline/state_v2.py`
- `backend/app/core/parwa_pipeline/nodes/node_1_ingest_classify.py`
- `backend/app/core/parwa_pipeline/nodes/node_2_smart_route.py`
- `backend/app/core/parwa_pipeline/nodes/node_3_knowledge_fetch.py`
- `backend/app/core/parwa_pipeline/nodes/node_4_reasoning_engine.py`
- `backend/app/core/parwa_pipeline/nodes/node_4_5_cove.py`
- `backend/app/core/parwa_pipeline/nodes/node_5_act_verify.py`
- `backend/app/core/parwa_pipeline/nodes/node_6_quality_format.py`
- `backend/app/core/parwa_pipeline/nodes/node_6_5_deliver.py`
- `backend/app/core/parwa_pipeline/nodes/node_7_simple_resolver.py`
- `backend/app/core/parwa_pipeline/nodes/node_8_super_node.py`
- `backend/app/core/parwa_pipeline/dlq.py`
- `backend/database/models/langgraph_dlq.py` (legacy/related DLQ model; verify actual active writer before combining it with the graph-execution DLQ).

**Important data modelling issue**

The repository contains more than one DLQ-related model/table shape, including `graph_execution_dlq` from the pipeline DLQ service and `langgraph_dlq_entries` in `database/models/langgraph_dlq.py`. The Control Room must not merge their counts or recovery semantics until their active writers, readers and migration status have been traced. The UI should label the source queue.

**New work**

- Add a unified run/event index that links the current ticket, pipeline run, DLQ entry, model calls, tools, delivery attempts and audit events by IDs.
- Keep raw customer message content out of the operational event index.
- Add a secure, separately authorized “view original ticket” action for cases that require reading the customer conversation.
- Add run comparison so the owner can compare a failed run and its retry without overwriting the first attempt.

---

### Screen 04 — Agent Control

**Owner question:** Which agents are active, what work are they doing, and are they performing correctly?

Keep these three layers separate:

1. **Tenant agents** — customer-company agents configured for support.
2. **Pipeline components** — SHOBH's LangGraph nodes, techniques and execution stages.
3. **Jarvis operational agents** — escalation, SLA protection, quality recovery, reassignment, notification and pipeline-query specialists.

**Existing sources**

- Tenant agent ORM: `backend/database/models/core.py` — `Agent`.
- AI agent assignments and Superglue linkage: `backend/app/api/ai_agent.py`, `backend/app/services/agent_assignment_service.py`.
- Pipeline selection fields: `PipelineV2State` in `backend/app/core/parwa_pipeline/state_v2.py`.
- Pipeline route/selection: `backend/app/core/parwa_pipeline/nodes/node_2_smart_route.py`.
- Builder pipeline: `backend/app/core/builder_agent/`.
- Jarvis command graph: `backend/app/services/jarvis_agents/command_graph.py`.
- Jarvis specialists: `backend/app/services/jarvis_agents/nodes/`.
- Quality recovery agent: `backend/app/services/jarvis_agents/nodes/quality_recovery_agent.py`.
- Tenant frontend agent UI: `src/app/dashboard/agents/page.tsx`.

**Current limitations**

- Tenant-facing agent APIs are company-scoped; they are not owner-wide.
- Existing agent performance cards do not establish complete execution telemetry.
- A configured agent with status “active” is not proof that its tools work or that it is currently processing tickets.
- Jarvis command graph activity and customer support pipeline activity are different workloads.

**New work**

- Build an owner-wide agent inventory with separate tabs for tenant agents, core pipeline nodes/techniques and Jarvis specialists.
- Add last-executed time, success/error rate, p50/p95 latency, affected-company count, ticket count, tool success rate and quality outcome, all with sample counts.
- Record each agent invocation and its originating run ID.
- Add scoped pause/resume for a specific tenant agent or pipeline component only where the runtime supports it. Do not create a fake “disable node” button for a compiled graph component that cannot actually be toggled.
- Add agent configuration diff/version history before permitting owner edits.

**Owner actions**

- Inspect configuration and recent runs.
- Pause/resume a supported tenant agent.
- Disable a broken tenant agent with an impact preview.
- Run a synthetic test using a non-customer fixture.
- Revert a versioned configuration only after validation.

---

### Screen 05 — Quality & Evaluations

**Owner question:** Are SHOBH's answers genuinely correct, grounded, safe and useful?

This is a first-class Control Room section. Do not compress it into one quality percentage.

**Existing sources**

| Quality area | Current implementation |
|---|---|
| Pipeline quality aggregation | `backend/app/core/parwa_pipeline/nodes/node_6_quality_format.py` |
| Claim extraction and KB overlap verification | `backend/app/core/parwa_pipeline/nodes/node_4_5_cove.py` |
| Seven-signal confidence engine | `backend/app/core/confidence_scoring_engine.py` |
| Hallucination detection | `backend/app/core/hallucination_detector.py` |
| Guardrails | `backend/app/core/guardrails_engine.py`, `backend/database/models/ai_pipeline.py` — `GuardrailBlock`, `GuardrailRule` |
| CLARA gate | `backend/app/core/clara_quality_gate.py` |
| Per-conversation QA report | `backend/app/services/qa_service.py`, `backend/database/models/qa_score.py` — `QAReportCard` |
| QA API | `backend/app/api/qa_metrics.py` — `/api/qa/summary`, `/api/qa/conversations` |
| QA officer verdict | `qa_service.py` — confirm / correct / fail |
| Technique execution metrics | `backend/app/core/technique_metrics.py`, `backend/app/core/technique_metrics_pipeline.py` |
| Ticket feedback and customer outcomes | `backend/database/models/tickets.py` — `TicketFeedback`; `TicketAnalyticsService` |
| AI confidence persistence model | `backend/database/models/ai_pipeline.py` — `ConfidenceScore` |

**Existing behavior that must be surfaced honestly**

1. Node 6's Reflexion and CRP prompts are deliberately generous: they tell the evaluator to start at 10 and deduct only for egregious problems. If a parsed score is missing, some code paths default to 0.95.
2. The Node 6 aggregation adds bonuses and contains floors that can raise scores to at least 0.95 or 0.97 in specified conditions. The adequacy score is returned in details but is not included in the base weighted sum in the same way as the other listed components.
3. Node 6 uses heuristics such as length, query-word overlap, formatting, term overlap and keyword rules. These are not semantic proof of correctness.
4. Node 4.5 CoVe splits answer text into claims and checks significant-word overlap with knowledge text. It has a relatively permissive verification threshold (0.30 in its current configuration), and it can regenerate once.
5. When Node 4.5 has no knowledge text, it returns a verification score of 1.0 with a “skipped_no_kb” result. The Control Room must show this as **not evaluated / skipped**, never as “100% verified”.
6. Node 6's knowledge grounding also uses term overlap. A high score must not be presented as a factuality guarantee.
7. CLARA's QA report card is a separate quality mechanism. The QA record is durable in `qa_report_card`, but the QA officer review is started with an in-process asynchronous task. That review can be interrupted by a process restart unless it is moved to a durable task queue.
8. Confidence scoring, QA report-card scoring, Node 6 quality, CoVe verification and QA officer verdict are different measurements. Do not average them into one “truth score”.
9. The current repository does not show a complete, independently versioned regression-evaluation runner connected to the production release process. The QA officer is not a substitute for a fixed evaluation dataset.

**Required Quality UI**

- Quality overview: separate measures and trends, sample counts and evaluation coverage.
- Response-level inspector: every Node 6 component, weights, bonuses, defaults and final score.
- CoVe inspector: extracted claims, supported/unsupported/uncertain/skipped, KB document references and exact reason.
- Confidence inspector: all seven signals with score, evidence and limitations.
- Hallucination inspector: detected signal, evidence, severity and reviewer status.
- Guardrail inspector: layer, rule, decision, block/flag, severity, policy version and review outcome.
- CLARA report cards: check-by-check results, evidence, flag reasons and stage timeouts.
- QA officer: pending, reviewed, capped, error, verdict, score, notes and model used.
- Customer outcomes: repeat question, reopen, escalation, CSAT/feedback and unresolved result.
- Regression lab: fixed test cases, model/prompt/pipeline version, expected facts/actions, actual result, pass/fail and diffs.
- Quality drift: breakdown by company, channel, category, model, agent, pipeline version and time window.

**Independent evaluation suite to build**

Create deterministic, versioned support fixtures for at least:

- FAQ and policy questions with known source facts.
- Multi-part questions and missing-information cases.
- Conflicting/outdated knowledge articles.
- Refund, cancellation and billing questions with amount and authorization boundaries.
- Technical troubleshooting where unsupported actions must not be invented.
- PII and secret leakage tests.
- Prompt injection and malicious content tests.
- Tool-call success, tool-call failure, ambiguous outcome and duplicate-action prevention.
- Escalation and human-approval decisions.
- Delivery failure, channel fallback and CRM push-back failure.

Each fixture needs expected facts, permitted actions, prohibited actions, required escalation behavior, and source documents. Measure factual accuracy, grounding precision, missing claims, unsupported claims, policy compliance, tool correctness, action success, escalation correctness, PII leakage and customer-problem resolution separately.

Run the suite on pull requests and before model, prompt, retrieval, guardrail or pipeline-version changes. Use a shadow/canary stage before broad rollout. Critical policy/action failures should block release regardless of average score.

**Owner actions**

- Open failed examples and inspect evidence.
- Mark a QA finding as reviewed with a reason.
- Run the fixed evaluation suite.
- Compare model/prompt/pipeline versions.
- Roll back a versioned configuration after a failed evaluation.
- Pause an affected agent or route if critical failures are recurring.

Do not let the owner manually edit a historical grade. Corrections should create a review/audit record that preserves the original evaluation.

---

### Screen 06 — Models & AI Providers

**Owner question:** Which model/provider is being used, how is it performing, and why is failover happening?

**Existing sources**

- Main LLM wrapper and provider pool: `backend/app/core/parwa_pipeline/llm_client.py`.
- Failover manager and circuit breaker: `backend/app/core/model_failover.py`.
- Smart Router: `backend/app/core/smart_router.py`.
- Durable model usage table: `backend/database/models/ai_pipeline.py` — `ModelUsageLog`.
- Global provider catalogue: `backend/database/models/ai_pipeline.py` — `APIProvider`.
- Tenant provider configuration: `ServiceConfig` in `ai_pipeline.py`.
- Existing platform provider catalogue APIs: `backend/app/api/admin.py` — `/api/admin/api-providers`.
- Provider debug endpoint: `backend/app/api/debug.py` — `/provider-pool`, inside the development-only debug router.

**Implemented initial owner view**

- `GET /api/admin/control-room/models` and `/admin/control-room/models` expose the global provider catalogue, safe aggregate counts of tenant `ServiceConfig` rows, and model-usage rows recorded in `ModelUsageLog`.
- The platform reader receives only catalogue metadata and configuration columns needed for counts. Encrypted keys, secrets, endpoints and provider settings are not granted.
- Recorded usage is labelled as sampled/incompletely verified. The existing schema cannot prove every call was captured or distinguish provider-reported tokens from estimates.
- Runtime health and circuit/cooldown state remain unavailable because the pool and failover manager are process-local. No live health or failover state is fabricated.

**Current limitations**

- The actual `ProviderPool` in `llm_client.py` keeps counts, cooldowns and last errors in process memory.
- The separate `FailoverManager` also keeps circuit state and failover event lists in memory. Do not assume these two systems are one shared source of truth.
- The provider-pool debug route is explicitly excluded outside development; it is not a production owner API.
- `ModelUsageLog` is a durable model, but every runtime LLM call must be audited to confirm it writes a complete record. Existence of a table is not proof of complete coverage.
- Token counts from `AIMonitoringService` are estimates from text length, not provider-reported usage.
- Source comments and active configuration include potentially inconsistent descriptions of the provider backbone and provider enablement. The Control Room must read the actual effective runtime configuration, not duplicate comments or hard-code a provider list.
- Never return `ServiceConfig.api_key_encrypted`, `api_secret_encrypted`, raw credentials, environment variables or provider secrets.

**Required UI**

- Provider/model registry and effective active state.
- Health state, last successful call, last error class, cooldown/circuit state.
- Calls, successes, failures, timeouts, rate limits and auth/quota failures.
- Provider-reported input/output tokens and estimated-token fallback clearly distinguished.
- p50/p95/p99 latency.
- Failover chain per tier and the actual provider selected per call.
- Retry attempts and reasons.
- Cost per model/provider/company/time window, with pricing source and effective date.
- Configuration version and who changed it.

**New instrumentation**

- Instrument the shared `llm_call` wrapper and every alternate LLM entry point.
- Capture provider, model, purpose/node, tenant, ticket, run, attempt, latency, status code, retry/fallback, actual usage fields and a redacted error code.
- Persist provider health transitions and cooldown/circuit events.
- Add a model-cost pricing table with currency, source, effective-from/effective-to dates and units. If price or token usage is unknown, show cost as unknown, not zero.
- Add optional OpenTelemetry/Langfuse export only as an observability sink. It must not be required for the Control Room to operate, and prompts/completions must remain disabled or redacted by default.

**Owner actions**

- Run a provider connectivity test using a harmless synthetic request.
- Change an approved routing order or model setting through versioned configuration.
- Disable a provider only after impact preview and confirmation.
- Reset a circuit only through a guarded action and immediately run a synthetic health test.
- Roll back the previous configuration if the test fails.

---

### Screen 07 — Integrations & Channels

**Owner question:** Can SHOBH reliably read from and act through the integrations customers have connected?

**Implemented initial owner view**

- `GET /api/admin/control-room/integrations` and `/admin/control-room/integrations` show integration type/status aggregates, distinct tenant counts, stored last-sync/config-update timestamps, the global channel registry and ticket intake by channel.
- The platform reader accesses only `Integration.company_id`, type, name, status and timestamps, `Channel` catalogue metadata, and `Ticket.channel` plus the ticket count fields needed for aggregation.
- Encrypted integration credentials, the free-form `settings` JSON (which currently contains health-check metadata), webhook secrets, endpoints and free-form error messages are excluded.
- Stored integration status and ticket channel volume are not live connection checks or outbound delivery success measurements.

**Existing sources**

- Integration endpoints and catalog: `backend/app/api/integrations.py` — `/api/integrations`.
- Integration logic: `backend/app/services/integration_service.py`.
- Integration state and connection model: `backend/database/models/integration.py`.
- Integration connection requirements and verification: `backend/app/services/integration_requirements.py`.
- Provider configurations table is also ensured in startup code in `backend/app/main.py`.
- Customer delivery and fallback: `backend/app/core/parwa_pipeline/nodes/node_6_5_deliver.py`.
- CRM push-back, retries and DLQ: `node_6_5_deliver.py`, `backend/app/core/parwa_pipeline/dlq.py`.
- Auto-retry after a missing integration arrives: `backend/app/services/auto_retry_service.py`.
- Email/SMS/voice routes and services: `backend/app/api/email_channel.py`, `sms_channel.py`, `voice_channel.py` and corresponding services.
- Superglue tool integration: `backend/app/api/superglue_actions.py`, `backend/app/api/superglue_systems.py`, `mcp_server/integrations/external_tool_bus.py`.

**Current limitations**

- The current integration API is company-scoped and is not a platform-wide owner view.
- The integration response schema includes a config field. It must be sanitized before any owner-wide endpoint returns it; never expose credential values.
- A connected integration is not necessarily healthy at this moment.
- A successful connection test is not proof that every action method is operational.
- A delivery can be stored internally, sent externally, stubbed or failed. These statuses have different meanings.
- SMS stub mode must never be displayed as a successful external SMS delivery.
- CRM push-back is a separate post-delivery operation. A successful customer delivery does not mean CRM synchronization succeeded.

**Required UI**

- Company → integration inventory.
- Provider/category, verification state, enabled state and last test.
- Last successful operation and last failed operation.
- Connection-test latency and failure reason.
- Tool/action-level success rate.
- Email/SMS/chat/voice channel state and fallback behavior.
- Customer delivery and CRM synchronization shown separately.
- Unresolved missing-connection escalations and tickets requeued after a connection arrives.

**Owner actions**

- Test an integration with a safe read-only probe by default.
- Reconnect using an approved provider OAuth/configuration flow.
- Disable a connector for a selected company after impact preview.
- Requeue eligible tickets only through the auto-retry safety guard.
- Never trigger a payment, refund, cancellation, email or other customer side effect as a “health check”.

---

### Screen 08 — Companies & Accounts

**Owner question:** Which companies and users are active, what are their usage and support loads, and is a customer account causing a platform incident?

**Implemented initial owner view**

- `GET /api/admin/control-room/companies` and `/admin/control-room/companies` provide a filtered, paginated tenant directory.
- Rows include stored company plan/subscription/trial fields plus aggregate counts for total/active users, tickets created in the last 30 days, open backlog, open SLA-breached flags, high-priority open tickets, configured agents and stored integration records.
- The endpoint does not return user emails/names, customer information, ticket subjects/messages, payment-provider IDs or tenant configuration secrets.
- The list is read-only. Suspend/reactivate and subscription changes remain disabled until a separate audited owner-action flow supports preview, confirmation, idempotency and post-action verification.

**Existing sources**

- `Company`, `User`, `Agent`, `EmergencyState` in `backend/database/models/core.py`.
- Company list/detail and subscription update: `backend/app/api/admin.py`.
- Ticket and usage data: `database/models/tickets.py`, billing models and usage tracking service.
- Company-scoped ticket analytics: `backend/app/services/ticket_analytics_service.py`.
- Company-scoped QA: `backend/app/services/qa_service.py`.
- Integration inventory: `backend/app/services/integration_service.py`.

**Existing API status**

- `GET /api/admin/clients` and `GET /api/admin/clients/{company_id}` require `require_platform_admin`.
- Existing tenant analytics and QA routes are scoped to the signed-in user's company. Do not call them with a target company ID and assume they become cross-tenant.

**Required UI**

- Company list with search, plan/subscription state and creation date.
- User count, active users and recent account activity.
- Ticket volume/status/priority and SLA risk.
- Connected integrations and channels.
- Active tenant agents and their recent results.
- Quality and escalation indicators.
- Usage limits, billed usage, payment/subscription health.
- Account-level incidents and configuration history.

**Owner actions**

- Open company detail.
- Suspend/reactivate through a dedicated audited workflow.
- Change subscription/configuration only through a previewed, versioned owner action.
- Inspect tenant settings and integration status without revealing secrets.
- View tenant activity with cross-company access logged.

---

### Screen 09 — Infrastructure & Queues

**Owner question:** Are the API, database, Redis, Celery workers, LangGraph, real-time transport and background queues operating?

**Implemented initial owner view**

- `GET /api/admin/control-room/infrastructure` and `/admin/control-room/infrastructure` perform point-in-time database `SELECT 1`, Redis `PING`, Celery broker connection and worker discovery.
- Durable queue metrics aggregate only `jarvis_message_queue` status, timestamps and retry count, and `platform_operation_runs` status/start timestamps.
- The platform reader receives only six Jarvis queue metadata columns; message bodies, responses, user/session IDs, worker IDs, queue payloads and error strings are excluded.
- Historical uptime, CPU/memory/disk, container restart history, Redis/Celery per-task queue depth and durable DLQ health remain unavailable and are not represented as zero.

**Existing sources**

- Public health/readiness/metrics routes: `backend/app/api/health.py` — `/health`, `/ready`, `/health/detail`, `/metrics`.
- Authenticated system-health API: `backend/app/api/system_health.py` — `/api/system/health`.
- Prometheus-compatible registry: `backend/app/core/metrics.py`.
- Health checks: `backend/app/core/health_check.py`.
- Celery worker health: `backend/app/tasks/celery_health.py`.
- Queue and worker tasks: `backend/app/tasks/`.
- Redis health: `backend/app/core/redis_health_tracker.py`.
- Sentry: `backend/app/core/sentry.py`.
- Queue tables created/ensured in startup code: `backend/app/main.py` includes `llm_request_queue`, `superglue_call_queue` and `jarvis_message_queue`.
- Durable graph failure records: `backend/app/core/parwa_pipeline/dlq.py`.

**Existing limitations that must be fixed before relying on the current health card**

- `/api/system/health` requires an authenticated user, but not specifically a platform admin.
- The API health check reports a fixed 99.9% uptime assumption while the endpoint is responding; that is not measured historical uptime.
- Database and Redis checks report fixed 99.9% uptime values after a successful probe; they are live availability checks, not historical uptime measurement.
- Some email/SMS health checks instantiate a service object; that does not prove an external message can be delivered.
- Queue `completed` and `failed` fields are currently returned as zero in the system-health queue response, rather than measured totals.
- Queue inspect can undercount or be unavailable. Show “unavailable” rather than zero when a source cannot be read.
- The custom metrics registry is process-local. It is not a durable metrics history on its own.

**Required UI**

- API instances/build versions/uptime since process start.
- Database connectivity and latency, connection pool pressure and recent failures.
- Redis connectivity/latency and key queue depths.
- Celery worker heartbeat, active/reserved/scheduled tasks and worker count.
- Queue depth by queue, oldest pending age, active, completed, failed, retrying and dead-letter counts.
- LangGraph checkpoint store and graph readiness.
- Socket.IO connected clients and event delivery failures.
- Sentry/error event rate and last exception group.
- Host resource metrics only when supplied by the actual host/infrastructure API; do not invent CPU/RAM/disk data from application probes.

**Owner actions**

- Run a health probe.
- Inspect a worker or queue.
- Drain/pause a queue only through a dedicated guarded procedure.
- Restart/scale infrastructure only if the hosting provider exposes a verified action and its API is explicitly integrated. Otherwise provide a link/instructions, not a fake control.

---

### Screen 10 — Incidents & Recovery

**Owner question:** What failed, can SHOBH recover it safely, and has it really recovered?

**Existing sources**

- Graph execution DLQ: `backend/app/core/parwa_pipeline/dlq.py`.
- DLQ API: `backend/app/api/dlq.py`.
- Periodic retry task: `backend/app/tasks/dlq_retry_tasks.py`.
- Ticket missing-connection auto-retry: `backend/app/services/auto_retry_service.py`.
- Ticket lifecycle and state machine: `backend/app/services/ticket_lifecycle_service.py`, `ticket_state_machine.py`.
- Emergency state: `EmergencyState` in `backend/database/models/core.py`.
- Jarvis command service and command graph: `backend/app/services/jarvis_command_service.py`, `backend/app/services/jarvis_agents/command_graph.py`.
- Approval queue: `backend/app/api/approval.py`.
- Self-healing service: `backend/app/services/self_healing_service.py`.
- Webhook recovery: `backend/app/tasks/webhook_recovery.py`.

**Critical recovery warning**

The current `POST /api/dlq/entries/{entry_id}/retry` endpoint is documented in the source as a manual retry marker: it increments retry metadata and does **not** re-execute the graph. It must not be labelled “Replay succeeded” or “Retry execution” in the Control Room.

The actual graph retry path is handled elsewhere (including the periodic DLQ task and the graph DLQ retry service). A new owner action must call a tested re-execution service and return its real result. Do not simply reuse the marker endpoint.

Also, the current DLQ retry/resolve routes need a dedicated authorization and tenant-scope review before reuse. Their mutation handlers do not visibly enforce the same explicit company ownership filter as the list query. New owner recovery endpoints must use platform-admin authorization and an exact target-record check.

**Required recovery workflows**

1. Inspect error type, linked run, company, ticket and state snapshot.
2. Classify retry eligibility.
3. Check whether the original side effect may already have happened.
4. Verify idempotency/replay key and downstream action state.
5. Preview affected items and maximum batch size.
6. Require owner confirmation; high-risk operations require step-up authentication.
7. Execute through the existing domain service or a newly tested recovery service.
8. Verify resulting ticket status, tool outcome, customer delivery and CRM push separately.
9. Record the operator, reason, target IDs, action result and follow-up verification.
10. Keep the original failure record and link the recovery attempt; never rewrite history.

**First recovery actions to implement**

- Retry a failed, idempotent graph run.
- Retry an eligible DLQ record with a real replay, not just a marker.
- Requeue tickets waiting for a missing integration using the existing 3-retry thrash guard and bounded batch size.
- Reconcile customer delivery and CRM status.
- Pause/resume a scoped AI channel or supported tenant agent.
- Re-run a provider/integration synthetic health test.
- Resolve/acknowledge incident only after verification.

**Actions that must not be added until separately proven safe**

- Bulk refunds or payment actions.
- Blind replay of tool calls with ambiguous external outcomes.
- Delete/purge customer data or historical runs.
- Arbitrary production database changes.
- “Restart all workers” unless the hosting provider API supports it and the action has a safe drain/rollback plan.

---

### Screen 11 — Usage & Cost

**Owner question:** How much work is SHOBH processing, what resources are being consumed and what does it cost?

**Existing sources**

- `ModelUsageLog` in `backend/database/models/ai_pipeline.py`.
- `AIMonitoringService` in `backend/app/core/ai_monitoring_service.py`.
- `UsageTrackingService` in `backend/app/services/usage_tracking_service.py`.
- Company and subscription models in `backend/database/models/core.py`.
- Billing and usage models in `backend/database/models/billing.py` and `billing_extended.py`.
- Ticket analytics service for ticket volume and outcomes.
- Provider/model registry and LLM calls in `llm_client.py` and `smart_router.py`.

**Current limitations**

- AIMonitoringService estimates tokens from text length and holds up to 50 records per company in memory.
- Provider call counters are process-local.
- ModelUsageLog exists, but coverage and actual provider usage fields must be verified across every LLM call path.
- Cost cannot be computed reliably if token counts, cache usage, model price or provider billing units are missing.

**Required UI**

- Tickets and conversations handled by period.
- AI calls per provider/model/tier.
- Actual input/output tokens versus estimates.
- Provider-reported cost, estimated cost and unknown cost separated.
- Cost per ticket, resolved ticket and company.
- Tool/integration API usage.
- Retry/failover cost.
- QA/evaluation cost.
- Tenant usage versus included quota and plan.
- Cost anomalies and unusual growth.

Every cost chart must include currency, pricing source and the effective date of the rate card.

---

### Screen 12 — Security & Audit

**Owner question:** Who accessed or changed SHOBH, what did they do and what was the result?

**Existing sources**

- Audit writer: `backend/app/services/audit_service.py`.
- Audit API: `backend/app/api/audit.py`.
- Jarvis command history: `JarvisCommand` in `backend/database/models/jarvis_cc.py`.
- Approval queue: `backend/app/api/approval.py`.
- Platform admin authorization: `require_platform_admin` in `backend/app/api/deps.py`.
- User platform-admin flag: `User.is_platform_admin` in `backend/database/models/core.py`.
- MFA and authentication routes: `backend/app/api/auth.py`, `mfa.py`.

**Existing limitations**

- Audit API's helper treats a user with role `admin` as admin for some cross-company queries, in addition to `is_platform_admin`. That is not the correct permission boundary for the Control Room.
- The existing audit writer expects a company ID. A platform-level action may not naturally belong to one tenant. Do not attach a fake tenant ID to global actions.
- Jarvis command audit is useful but does not replace an immutable platform-admin action log.

**New work**

- Create a platform-scope owner action log with optional target company, target resource, actor, action, reason, confirmation, step-up-auth result, before/after safe snapshots, idempotency key, execution result and timestamps.
- Preserve append-only history. Corrections are additional records, not edits.
- Record all cross-tenant reads of sensitive details, exports, credential tests and configuration changes.
- Do not record secrets or full customer content in audit payloads.

**Owner actions**

- Search and export audit history.
- Inspect an action's before/after safe diff.
- Revoke a supported integration or token through the domain service.
- Review pending approvals and security incidents.

---

### Screen 13 — Platform Configuration

**Owner question:** What is the effective platform configuration, and how can I change it safely?

**Existing sources**

- Global API provider catalogue: `APIProvider` and `/api/admin/api-providers`.
- Tenant provider configuration: `ServiceConfig`.
- Tenant feature/technique config: `backend/app/api/technique_config.py`.
- Prompt templates: `PromptTemplate` in `backend/database/models/ai_pipeline.py`.
- System emergency state: `EmergencyState`.
- Application settings and runtime environment: `backend/app/config.py`.

**Current limitations**

- TechniqueConfigStore is in memory and has no durable config history.
- Tenant settings, global provider catalogue and runtime environment settings are different configuration scopes. They must not be presented as one editable list.
- Secrets are backend-only and never readable from the owner UI.
- Updating a provider catalogue row does not necessarily change the live LLM routing chain. The Control Room must show effective runtime config, source and precedence.

**New work**

- Add versioned, validated, scoped configuration records.
- Show draft → validate → preview impact → apply → verify → rollback.
- Keep separate global platform settings, tenant settings and secret references.
- Show which component consumes each setting.
- Make prompt/model/routing/guardrail changes trigger the appropriate regression suite before rollout.

---

## 5. Unified operational data model to build

The Control Room needs a durable source of truth that joins existing subsystems without storing customer conversations or secrets in the telemetry layer.

Before creating new tables, inspect migrations and writers for existing lifecycle, audit, DLQ, usage and event tables. Reuse what is genuinely durable and correctly scoped. Do not duplicate an existing source simply because its name sounds similar.

### 5.1 Pipeline run record

Proposed table: **platform_operation_runs**

One row per execution attempt, not one row per ticket.

Minimum fields:

- `id` / run ID
- `trace_id`
- `company_id`
- `ticket_id` or conversation ID
- `channel`
- `variant_tier`
- `pipeline_version`
- `selected_agent_id`
- `status`: queued, running, completed, degraded, failed, escalated, cancelled
- `started_at`, `completed_at`, `duration_ms`
- `retry_of_run_id` (nullable)
- `final_ticket_status`
- `delivery_status`
- `crm_push_status`
- `safe_summary_json`

### 5.2 Append-only operational events

Proposed table: **platform_operation_events**

One row per meaningful event, with a stable sequence per run.

Minimum fields:

- `id`, `run_id`, `trace_id`, `company_id`
- `ticket_id`, `event_type`, `component_type`, `component_name`
- `stage_name`, `agent_id`, `provider`, `model`, `tool`, `integration_id`
- `attempt_number`, `status`, `started_at`, `completed_at`, `duration_ms`
- `error_code`, `redacted_error_summary`
- `safe_metadata_json`
- `created_at`

Recommended event types:

- run_started / run_completed / run_failed
- lane_selected / route_selected
- stage_started / stage_completed / stage_skipped / stage_failed
- llm_call_started / llm_call_completed / llm_call_failed
- provider_cooldown / circuit_open / circuit_recovered / failover
- retrieval_completed / retrieval_empty / retrieval_conflict
- quality_evaluated / quality_failed / claim_unsupported
- guardrail_passed / guardrail_flagged / guardrail_blocked
- tool_started / tool_succeeded / tool_failed / tool_outcome_ambiguous
- approval_requested / approval_approved / approval_rejected
- escalation_created
- delivery_attempted / delivery_succeeded / delivery_failed / delivery_fallback
- crm_push_attempted / crm_push_succeeded / crm_push_failed
- dlq_created / dlq_replay_started / dlq_replay_completed / dlq_replay_failed
- incident_opened / incident_acknowledged / incident_resolved
- owner_action_requested / owner_action_completed / owner_action_failed

Do not store prompt text, completion text, raw tool arguments, raw HTTP bodies or secrets in this event table.

### 5.3 Platform incidents

Proposed table: **platform_incidents**

Minimum fields:

- incident ID and stable fingerprint
- severity and category
- source component
- affected company IDs / run IDs / ticket IDs (bounded and queryable)
- first_seen_at, last_seen_at, occurrence_count
- current status: open, acknowledged, investigating, recovering, resolved, ignored
- owner/assignee
- detected evidence and suspected cause with confidence
- linked corrective actions
- resolved_at and verification evidence

Deduplicate repeated alerts by fingerprint and time window so one provider outage does not create thousands of identical incident cards.

### 5.4 Platform owner action log

Proposed table: **platform_admin_action_log**

Minimum fields:

- action ID, actor user ID, action name and target resource
- optional target company ID
- human-entered reason
- request ID and idempotency key
- precondition/impact preview
- approval and step-up-auth evidence
- safe before/after configuration snapshots
- started/completed timestamps
- result status and verification result
- linked incident/run IDs

This is separate from tenant audit entries because a global platform operation may not have a truthful tenant company ID.

### 5.5 Evaluation run and case records

Proposed tables: **quality_eval_runs**, **quality_eval_cases**, **quality_eval_results**.

Store dataset version, test case ID, model/provider, prompt/config version, pipeline version, expected fact/action constraints, actual structured result, evaluator version, pass/fail, reason and run timestamp. Store test fixtures, not real customer conversations.

### 5.6 Existing tables to reuse where valid

- Tickets and ticket messages: `tickets`, `ticket_messages`.
- QA: `qa_report_card`.
- Guardrail blocks/rules: `guardrail_blocks`, `guardrail_rules`.
- Confidence: `confidence_scores`.
- Provider call usage: `model_usage_logs` after verifying writer coverage.
- Integrations: `integrations`, `db_connections`, provider configuration tables.
- DLQ: use the actual active graph DLQ writer and clearly separate other legacy DLQ tables.
- Jarvis command/audit: `jarvis_commands`, `jarvis_awareness_snapshots`.
- Tenant-level audit: existing `audit_trail` via `audit_service.py`.

---

## 6. Backend API map

All routes in this section that already exist are tenant-facing or have existing permission semantics. The new Control Room must expose a new, consistently protected owner namespace.

### Existing sources to consume internally

| Source | Existing route / service | Scope and caveat |
|---|---|---|
| Company management | `/api/admin/clients`, `/api/admin/clients/{id}` | Platform admin protected |
| Provider catalogue | `/api/admin/api-providers` | Platform admin protected; catalogue is not live routing state |
| Basic admin health | `/api/admin/health` | Returns a simple status message, not a complete health probe |
| Detailed system health | `/api/system/health` | Authenticated user, not platform-admin-only |
| Public health and metrics | `/health`, `/ready`, `/health/detail`, `/metrics` | Designed not to expose tenant data; public endpoints are not owner controls |
| Ticket analytics | `ticket_analytics.py` router | Tenant-scoped; verify the final mounted prefix when wiring |
| QA report card | `/api/qa/summary`, `/api/qa/conversations` | Tenant-scoped |
| DLQ | `/api/dlq/entries`, `/api/dlq/stats` | List supports platform-admin cross-tenant filtering; mutation semantics need hardening |
| Integrations | `/api/integrations` | Tenant-scoped and includes a config field requiring secret sanitization |
| AI agents | `/api/ai/agents` | Tenant-scoped |
| Jarvis operations | `jarvis_routes.py` route groups | Authenticated tenant context; not a platform-admin API |
| Approvals | `/api/approvals` | Company-scoped |
| Audit | `/api/v1/audit` | Existing helper's admin definition is broader than the Control Room boundary |
| Provider pool debug | `/debug/provider-pool` under the debug router | Development-only; do not expose in production |
| Technique config | `technique_config.py` | Company-scoped in-memory store |

### New owner-only endpoints

Create these under a new owner router or a carefully separated section of `backend/app/api/admin.py`. Do not change the auth requirements of existing tenant APIs to make them “owner APIs”.

| Proposed endpoint | Purpose |
|---|---|
| GET `/api/admin/control-room/overview` | Platform summary and freshness metadata |
| GET `/api/admin/control-room/incidents` | Filtered incident list |
| GET `/api/admin/control-room/operations` | Live/recent run feed |
| GET `/api/admin/control-room/runs/{run_id}` | Full sanitized run trace |
| GET `/api/admin/control-room/companies/{company_id}` | Owner-only company operational detail |
| GET `/api/admin/control-room/agents` | Cross-company tenant agent and internal-agent inventory |
| GET `/api/admin/control-room/quality/overview` | Quality aggregates with provenance |
| GET `/api/admin/control-room/quality/runs/{run_id}` | Per-run quality detail |
| GET `/api/admin/control-room/evaluations` | Evaluation history and coverage |
| POST `/api/admin/control-room/evaluations/run` | Start approved synthetic evaluation suite |
| GET `/api/admin/control-room/providers` | Effective provider/model health |
| POST `/api/admin/control-room/providers/{provider}/test` | Safe synthetic connectivity probe |
| GET `/api/admin/control-room/integrations` | Sanitized cross-company integration inventory |
| POST `/api/admin/control-room/integrations/{id}/test` | Safe provider-specific test |
| GET `/api/admin/control-room/queues` | Durable queue and worker measurements |
| GET `/api/admin/control-room/dlq` | Unified, source-labelled DLQ list |
| POST `/api/admin/control-room/dlq/{id}/replay` | Real guarded replay, not a retry marker |
| POST `/api/admin/control-room/runs/{id}/retry` | Retry one eligible run with idempotency protection |
| POST `/api/admin/control-room/actions` | Validated action dispatcher |
| GET `/api/admin/control-room/audit` | Platform owner action log |

Each endpoint must enforce both authenticated platform-admin status and the explicit owner allowlist. For the initial single-owner deployment, the allowlist should be configured server-side. The browser must never receive the allowlist secret or provider credentials.

### Frontend server proxy

Use a Next.js server-side proxy under `src/app/api/internal/control-room/*`:

- Read the existing HttpOnly auth cookie server-side.
- Forward only to the configured backend.
- Never forward environment secrets to the browser.
- Preserve CSRF protections on mutating requests.
- Do not rely on middleware alone; backend checks remain authoritative.

---

## 7. Permission and operational safety model

### Read permissions

- Owner can read platform aggregates and run metadata.
- Access to original customer conversations is a separate privileged action, not part of default telemetry.
- Any cross-company access to ticket/customer data must be audited.
- Provider secrets, service tokens, encrypted keys and raw configuration payloads are never displayed.

### Action permissions

Classify each action:

| Risk level | Examples | Required safeguards |
|---|---|---|
| Read-only | View status, inspect run, view redacted errors | Owner authorization |
| Low | Refresh probe, run synthetic test, acknowledge alert | Owner authorization, rate limit, audit |
| Medium | Pause one tenant agent, requeue one safe job, change routing setting | Preview, reason, idempotency, confirmation, audit |
| High | Global AI pause, bulk replay, disable integration fleet, configuration rollback with external impact | Step-up MFA, impact preview, explicit typed confirmation, bounded batch, rollback/verification plan |
| Prohibited by default | Bulk financial action, blind duplicate tool replay, arbitrary SQL, secret display | No Control Room button; use a dedicated domain workflow with its own approvals |

For every side-effecting action:

1. Verify the caller's platform-admin flag and owner allowlist.
2. Validate the resource and current state.
3. Check for an existing external side effect.
4. Validate idempotency and replay eligibility.
5. Build an impact preview.
6. Require confirmation proportionate to risk.
7. Persist the owner action request before execution.
8. Execute via an existing domain service or a dedicated tested service.
9. Verify the actual result from the authoritative source.
10. Persist the outcome and emit an incident/update event.

A successful HTTP response from the action handler is not proof that the external operation succeeded.

---

## 8. Instrumentation plan by code location

This table is the engineering task map for connecting the source code to the new operational event ledger.

| Code location | Instrumentation to add |
|---|---|
| `graph_v2.py` pipeline entry/exit | Create run ID and trace ID; persist run start/end/error; link retry-of run |
| Graph node functions | Stage start/end/duration, chosen edges, skip reason, retry count, sanitized output summary |
| `node_1_ingest_classify.py` | Classification result, lane, message type and confidence; no raw customer text in event |
| `node_2_smart_route.py` | Chosen tier/provider/agent/tool and route reason |
| `node_3_knowledge_fetch.py` | Retrieval count, source IDs, scores, version, empty/contradictory result; no document body |
| `node_4_reasoning_engine.py` | Model calls, latency, retries, output state references; no prompt/completion body |
| `node_4_5_cove.py` | Claims checked, supported/unsupported/skipped, reason code, verification method and KB source IDs |
| `node_5_act_verify.py` | Each proposed/executed tool action, authorization decision, idempotency status, external receipt and verification result |
| `node_6_quality_format.py` | Every component score, default/fallback used, weight/bonus, rule violation and final decision |
| `node_6_5_deliver.py` | Every channel attempt, fallback, provider message ID, delivery status and CRM push status |
| `llm_client.py` | Every provider call, usage, status, retry, cooldown, fallback and error |
| `model_failover.py` | Circuit state transitions and failover attempts; correlate with the run |
| `CallLifecycleManager` | Bridge lifecycle events to durable events; retain in-memory manager only as a fast view/cache |
| `AIMonitoringService` | Replace or supplement in-memory-only records with durable aggregation |
| `TechniqueMetricsCollector` | Persist technique execution events and time series |
| Integration service and external tool bus | Health checks, action attempts, outcome certainty and provider reference |
| Ticket lifecycle/state machine | State transition event with actor, source and reason |
| DLQ persistence/retry tasks | DLQ created, replay eligibility, real replay start/end and result |
| `audit_service.py` | Keep tenant audit and add platform owner action audit |
| System health and Celery health | Real probes, worker heartbeats, queue state and measurable counters |

### Correlation rules

- One ticket can have multiple runs.
- One run has one trace ID and many operation events.
- One LLM call has its own call ID and links to its run.
- One tool invocation has its own action ID and links to the run and idempotency key.
- Customer delivery and CRM push-back are distinct operation IDs and statuses.
- A retry creates a new run linked to the original run. Never overwrite the failed run.
- Every error should link to the closest run/stage/action, not merely log as an unstructured string.

---

## 9. Quality integrity corrections to implement

These should be handled before showing the owner a headline “quality” metric.

### P0 — Fix misleading states

- CoVe with no KB must produce `not_evaluated` / `skipped_no_kb`, not a successful verification score.
- Missing or unparseable Reflexion/CRP output must be marked missing/invalid, not silently replaced with a high default score.
- Expose the exact Node 6 formula, weights, bonuses and floors. Do not conceal calibration behavior.
- Keep score families separate: Node 6, CoVe, confidence, CLARA checklist, QA officer and independent regression.
- Label lexical overlap checks as heuristics, not factual verification.
- Make score cards show coverage and sample count; missing data must not be treated as a pass.

### P1 — Independent evaluation

- Add versioned synthetic fixtures and known-answer expectations.
- Validate source facts and numeric/policy claims against expected references.
- Test action correctness independently from answer wording.
- Add negative tests where the correct result is abstention/escalation.
- Run the suite on PRs and before rollout.
- Add model/prompt/pipeline comparison and regression history.

### P2 — Production feedback loop

- Link QA officer corrections and human outcomes to test-case generation.
- Require human review before adding customer-originated examples to the evaluation dataset.
- Track reopened tickets and repeat questions without treating every repeat as proof of model failure.
- Track quality changes by customer segment, ticket type, channel, model and version.
- Do not auto-train or auto-change prompts from a single QA result.

---

## 10. UI design and interaction requirements

**Brand and shell**

- Use SHOBH's actual dark grey palette, including the existing charcoal surfaces around `#2C2C31` and related greys, with restrained silver/light-grey accents.
- Use Archivo body typography and the existing Anton wordmark.
- Keep the interface operational and information-dense, not a marketing landing page.
- Design desktop-first for the owner, but make incident and recovery actions usable on smaller screens.
- Use clear severity and status labels. Avoid decorative green success banners and excessive badges.
- Tables must support search, filters, sorting, pagination and saved filter presets.
- Every chart must show its data window and source.
- Every empty state must distinguish “no events” from “not instrumented” and “source unavailable”.
- Every action must display current state, impact preview, reason input when required and outcome.

**Global controls**

- Company scope selector: all companies or one selected company.
- Time range selector with explicit timezone.
- Search across ticket ID, run ID, company name/ID, agent ID, integration ID and incident ID.
- Live/pause feed control (pausing the browser feed must not pause customer processing).
- Last updated timestamp and source freshness.
- Export only sanitized operational data, with an audit record.

---

## 11. Implementation phases and delivery order

The build should be incremental and testable. Do not attempt to build all 13 screens before the data foundation exists.

### Phase 0 — Foundation and security

1. Re-index Graphify against current `main`.
2. Trace the active writers/readers for every relevant existing table.
3. Verify router mount prefixes in `backend/app/main.py`.
4. Add owner-only frontend layout and server proxy.
5. Add backend owner guard: authenticated user + `is_platform_admin` + explicit owner allowlist.
6. Add access-control tests for tenant user, company admin, platform admin not on allowlist and allowlisted owner.
7. Verify CSRF protection, audit behavior and no secret/customer-content leakage.

**Exit criteria:** A tenant user cannot load owner pages or call owner APIs. A non-allowlisted platform admin cannot load owner data. The allowlisted owner can read a safe test endpoint.

### Phase 1 — Durable operational telemetry

1. Add migrations for the unified run/event/incident/action records after schema reconciliation.
2. Add trace/run correlation.
3. Instrument the V2 pipeline graph.
4. Instrument LLM calls and provider failover.
5. Instrument retrieval, tools/actions, quality and delivery.
6. Bridge current in-memory lifecycle/metrics managers into durable records.
7. Add redaction and structured event-schema tests.
8. Add retention and indexing policy.

**Exit criteria:** A synthetic ticket can be followed from entry through every executed stage, model call, action and delivery attempt after a backend restart, without storing the customer's raw message in the telemetry ledger.

### Phase 2 — First useful Control Room screens

Build in this order:

1. Command Center.
2. Live Operations.
3. Pipeline & Run Explorer.
4. Quality & Evaluations overview.
5. Provider and Integration health.

**Exit criteria:** The owner can find a failed synthetic ticket, open its trace, identify the failed stage and see actual evidence rather than guessed metrics.

### Phase 3 — Safe recovery

1. Build real DLQ replay service and test it separately from the existing retry marker.
2. Add one-run retry with idempotency and before/after verification.
3. Add missing-integration ticket requeue workflow using current guard limits.
4. Add scoped pause/resume and emergency control with impact preview.
5. Add integration/provider synthetic test actions.
6. Add incident lifecycle and owner action log.

**Exit criteria:** Every recovery action has a permission test, duplicate-action test, failure test, audit record and successful verification test.

### Phase 4 — Broader platform operations

1. Agent Control.
2. Companies & Accounts.
3. Infrastructure & Queues.
4. Usage & Cost.
5. Security & Audit.
6. Platform Configuration.

**Exit criteria:** Every screen uses a documented source of truth and every mutating control is connected to a tested backend action.

### Phase 5 — Quality and reliability gates

1. Build the independent synthetic evaluation suite.
2. Run it in CI and before version changes.
3. Add a shadow/canary evaluation process.
4. Add drift, incident and cost trend detection.
5. Complete privacy, authorization, tenant-isolation and action-safety reviews.
6. Test the complete frontend/backend flow on the chosen non-Render environment.

**Exit criteria:** CI passes; Graphify review is current; authorization isolation is proven; the owner can operate the Control Room end to end; no production-ready claim is made until real hosting configuration and live integration tests pass.

---

## 12. Minimum acceptance checklist

### Security

- [ ] Owner route is not visible to tenant users.
- [ ] Backend enforces platform-admin and explicit owner allowlist.
- [ ] Non-allowlisted platform admins are denied.
- [ ] Every cross-company read is permission-checked.
- [ ] No secrets or raw customer content in general telemetry responses.
- [ ] Mutating requests enforce CSRF and idempotency where relevant.
- [ ] Sensitive detail views and exports create audit records.

### Data integrity

- [ ] Every run has a unique run ID and trace ID.
- [ ] Retries create new runs and preserve original history.
- [ ] Every event is linked to the correct company and run.
- [ ] Delivery, CRM push-back and ticket status are separate values.
- [ ] Estimated values are labelled as estimated.
- [ ] Unknown/unavailable values are never rendered as zero.
- [ ] All persisted times are UTC and the UI renders the viewer's local timezone.

### Quality

- [ ] Skipped CoVe is not counted as verified.
- [ ] Invalid/missing evaluator output is not counted as a high score.
- [ ] Node 6 formula and calibration behavior are inspectable.
- [ ] All quality mechanisms remain separately visible.
- [ ] Independent fixtures cover factuality, grounding, tools, policy, escalation and PII.
- [ ] Critical action/policy failures block release regardless of aggregate average.

### Recovery

- [ ] DLQ retry performs a real replay or is clearly labelled as a marker.
- [ ] Retry checks whether the previous external side effect already happened.
- [ ] Batch actions have bounded scope and preview.
- [ ] Every action has a recorded actor, reason, result and verification.
- [ ] Failed recovery leaves a visible incident and does not erase the original failure.

### UI and CI

- [ ] UI follows SHOBH's actual visual identity and assets.
- [ ] All visible controls work; no decorative buttons pretending to operate the system.
- [ ] Loading, error, empty and unavailable states are distinct.
- [ ] Frontend lint/typecheck/build/unit/E2E pass.
- [ ] Backend unit/integration/security tests pass.
- [ ] Owner-only authorization tests pass.
- [ ] Graphify has been refreshed and final review findings addressed.
- [ ] A live synthetic run is visible end-to-end on the chosen environment.

---

## 13. Explicit items not to claim yet

Until the work above is complete, do not claim:

- “99% factual quality” based on Node 6 or a keyword-overlap score.
- “100% uptime” based on fixed health-check values.
- “Zero failed jobs” when the queue endpoint returns a placeholder zero.
- “All LLM costs are tracked” until every call path writes actual usage or is labelled estimated.
- “DLQ retry replays the graph” for the current manual retry marker endpoint.
- “All tools are verified” because an integration is connected.
- “All operations are visible” while lifecycle and metrics history remain process-local.
- “Production ready” before live environment secrets, deployment, external integrations, failure recovery and end-to-end owner isolation have been tested.

---

## 14. Foundational delivery status

The original first vertical slice has been delivered as a read-only foundation:

1. Private owner shell and secured overview endpoint — implemented.
2. Durable operation-run and operation-event records — migration, writer and tests implemented.
3. Pipeline telemetry — instrumented into the actual V2 pipeline path; live production write coverage still requires an end-to-end synthetic ticket check.
4. Run timeline — implemented with separate ticket, delivery and CRM outcomes.
5. Quality detail — initial read-only Quality & Evaluations dashboard implemented, with deterministic and model-judged outcomes kept distinct.
6. Safe recovery action — deliberately not implemented; the existing DLQ marker endpoint does not re-execute the graph.
7. Recovery verification/audit trail — blocked until a verified idempotent recovery service and platform-scope audit trail exist.

This is a live operational console, not a mock dashboard. It is not yet a full self-healing control plane. The next production gate is the dedicated PostgreSQL reader and a real synthetic-ticket end-to-end verification, followed by the remaining durable health, audit, recovery and configuration capabilities.

**Source-of-truth rule:** This implementation map is the blueprint. Before each implementation task, fetch the current relevant files from `main` again, because source code may change after this review. Update this document whenever a source, route, data contract, action or status changes.

### Platform Insights incremental delivery

Commit `b6d34c87fd4766e5ac7739370b36e732fa5e2673` adds the read-only `/admin/control-room/insights` page and `GET /api/admin/control-room/insights` endpoint without replacing the Agent Monitoring changes already on `main`.

The endpoint aggregates existing durable records from `model_usage_logs`, `qa_scores`, `agents`, `integrations`, `audit_trail` and `transactions`. Model usage is grouped by provider/model/status and the total request sample count is independently counted for the selected window. The reader role receives only the exact columns required by these aggregates and audit metadata; the existing agent-assignment grants remain intact.

Provider availability, true agent health, live integration tests, authoritative model costs and durable platform incidents are explicitly marked not instrumented. Transaction amounts are grouped by currency/status/type and are not presented as revenue or margin. The endpoint is read-only and does not invoke external provider actions.


### Quality & Evaluations incremental delivery

The owner-only \`GET /api/admin/control-room/quality\` endpoint and \`/admin/control-room/quality\` page use the separately stored \`qa_report_card\` model, not the legacy \`qa_scores\` table used by Platform Insights. Alembic migration \`060_qa_report_card\` creates the missing table and tenant RLS policies. The platform reader is granted only the IDs, company/channel, deterministic score/pass, flagged status, approved flag-reason JSON, officer status/verdict/score and timestamp columns.

The endpoint reports deterministic CLARA checks separately from the LLM officer's model-judged review. It allowlists fixed reason codes and does not select customer excerpts, evidence payloads, checklists or free-form officer notes. These metrics do not establish factual accuracy. The setup SQL must be applied only after migration 060 has been applied.


### Models & AI Providers incremental delivery

The owner-only \`GET /api/admin/control-room/models\` endpoint and \`/admin/control-room/models\` page read \`APIProvider\`, safe aggregate columns from \`ServiceConfig\`, and recorded rows from \`ModelUsageLog\`. The platform reader does not receive encrypted credentials, endpoints, provider settings or free-form usage error messages.

This is an inventory and recorded-usage view, not a live provider-health dashboard. The existing provider pool and circuit-breaker state are in-memory, and durable model-usage writer coverage has not been proven complete. Token provenance, latency percentiles and model pricing are not stored in a verifiable rate-card schema, so these remain explicitly unknown.


### Integrations & Channels incremental delivery

The owner-only \`GET /api/admin/control-room/integrations\` endpoint and \`/admin/control-room/integrations\` page aggregate \`Integration\`, \`Channel\` and \`Ticket\` records. The reader grants only integration identifiers/company/type/name/status/timestamps, channel catalogue metadata and ticket channel attribution; it does not read credentials, settings JSON, endpoints, webhook secrets or free-form error text.

The current integration service stores health-check metadata inside the general \`Integration.settings\` JSON. That field is intentionally not queried by the Control Room. A separate normalized, append-only integration health event record is required before reliable test history or live connection health can be presented.


### Companies & Accounts incremental delivery

The owner-only \`GET /api/admin/control-room/companies\` endpoint and \`/admin/control-room/companies\` page aggregate \`Company\`, \`User\`, \`Ticket\`, \`Agent\` and \`Integration\` records. The reader is granted only company fields required for account labels/subscription/trial status, user IDs/company/activity flags for counts, ticket status/priority/SLA flag and creation time, agent status/counters, and integration IDs/company IDs for counts.

The endpoint returns no user identity, customer data, ticket content, payment-provider identifiers or configuration secrets. Subscription status and SLA breach values are stored fields, not proof of billing-provider reconciliation or a recalculated future SLA prediction. Mutating account actions are intentionally disabled.


### Infrastructure & Queues incremental delivery

The owner-only \`GET /api/admin/control-room/infrastructure\` endpoint and \`/admin/control-room/infrastructure\` page perform live point-in-time database, Redis and Celery probes, then aggregate only status/timestamp/retry fields from \`jarvis_message_queue\` and durable status/start fields from \`platform_operation_runs\`.

The dedicated reader is granted only \`id\`, \`status\`, \`queued_at\`, \`processing_started_at\`, \`completed_at\` and \`retry_count\` from the Jarvis queue. No queue content, response, user/session ID, worker ID or error payload is accessible. These probes do not create uptime history; host resource metrics and a durable, reader-safe DLQ remain future work.

### Production-hardening follow-up — Companies & Accounts

The Companies endpoint selects only the approved company columns rather than hydrating the full \`Company\` ORM entity. This is required for PostgreSQL deployments using the Control Room's column-scoped platform reader: billing-provider identifiers and unrelated tenant fields remain inaccessible. The owner UI honours the API's page/per-page contract and provides bounded 25/50/100-row pagination, preserving active search and subscription filters.

### Incidents & Recovery incremental delivery

The owner-only \`GET /api/admin/control-room/incidents\` endpoint and \`/admin/control-room/incidents\` page list failed, degraded and escalated durable pipeline attempts. They show run/trace/ticket identifiers, delivery and CRM outcomes, and only the redacted failure metadata already recorded in \`platform_operation_events\`. Raw exceptions, event payloads, customer content and state snapshots are not exposed. The page links to the existing run timeline; no retry/replay control is exposed because the legacy DLQ marker endpoint is not graph re-execution.

### Security & Audit incremental delivery

The owner-only \`GET /api/admin/control-room/audit\` endpoint and \`/admin/control-room/audit\` page read the existing tenant \`audit_trail\` metadata. They show actor IDs/types, action/resource identifiers, company and timestamp, while omitting before/after values, IP addresses and user-agent strings. This is not a platform-scope immutable owner-action log and does not yet record every Control Room read/export or rejected cross-tenant access.

### Usage & Cost incremental delivery

The owner-only \`GET /api/admin/control-room/usage\` endpoint and \`/admin/control-room/usage\` page aggregate \`usage_records\`, recorded \`model_usage_logs\` and transaction totals by currency/status/type. The dedicated reader receives only daily ticket/voice meter fields and the model-usage company identifier in addition to previously approved columns. No prompts, completions, error messages, payment IDs or credentials are read. Model/provider cost, platform margin and cost per ticket remain unknown because there is no verified effective-dated model rate card or proven provider-reported usage coverage; transaction totals are not presented as platform cost or revenue margin.

### Platform Configuration initial inventory

The owner-only GET /api/admin/control-room/configuration endpoint and /admin/control-room/configuration page show safe validated Settings fields, boolean secret/provider-key presence, Smart Router candidate registry metadata and current worker-process provider-pool counters. Secret values, URLs, endpoints, raw provider errors and prompts are never returned.

The view keeps three sources separate: validated application Settings, the static Smart Router candidate registry, and volatile per-worker provider-pool counters. These are not collapsed into an “effective route” because the current code has multiple routing/failover layers and process-local state. Editing is disabled: durable configuration versions, deployment-aware preview/apply/verify/rollback and a platform-scope audit record are not implemented. Production environment secrets remain in the deployment secret manager.
