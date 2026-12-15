# PARWA — MASTER GRAPHY
_Auto-generated code graph. Maps every module, model, route, and file._
_Last synced: 2026-12-15 · commit 5005b09 (main) · 1,202 source units mapped · 0 missing (cross-check verified)_

> Regenerated from code by the GRAPHY tooling (`scripts` extraction walk + coverage cross-check).
> Test files are intentionally NOT mapped (see per-area headers). `.graphifyignore` patterns honored.

## 1. SYSTEM OVERVIEW
Parwa = AI customer-support platform (multi-tenant SaaS).
- **Backend**: FastAPI (`backend/app`) + Celery workers (`backend/app/tasks`, `backend/worker`) + Postgres (SQLAlchemy models in `backend/database/models`, Alembic in `backend/database/alembic` — 58 migrations).
- **Frontend**: Next.js App Router at repo root (`src/app`) — moved from `frontend/` to root in the 2026 restructure.
- **MCP server**: `mcp_server/` (26 units) exposes tool surface.
- **Mini services**: `mini-services/` — llm-shim (:3040), whisper ASR (:3041), fake-crm.
- **Auth/tenancy**: company_id isolation is a hard boundary (BC-001). LLM calls must go through `app/core/llm_gateway.py` (BC-007) — never call providers directly. Gateway never crashes; falls back to deterministic templates (BC-008).

## 2. AREA INDEX
| Area | GRAPHY | Units | Contents |
|---|---|---|---|
| backend/app | `backend/app/GRAPHY.md` | 581 py | FastAPI core: api, services, core engines, schemas, tasks, webhooks |
| backend (rest) | `backend/GRAPHY.md` | 124 py/sql | parwa_core, shared, security, worker, scripts, database models + 58 alembic migrations |
| src (frontend) | `src/GRAPHY.md` | 384 ts/tsx | App routes, components, lib, hooks, contexts, providers, types |
| mcp_server | `mcp_server/GRAPHY.md` | 26 | MCP tool server |
| mini-services | `mini-services/GRAPHY.md` | 5 | LLM shim, whisper, fake-crm |
| scripts (root) | `scripts/GRAPHY.md` | 82 | Ops + verification scripts |

## 3. DATA MODEL MAP (41 model files → `backend/database/models/`)
Full per-file table with tablenames: `backend/GRAPHY.md` §DATABASE MODELS. Highlights:
| File | Tables | Domain |
|---|---|---|
| core.py | tenants/users/agents & platform core | Multi-tenant root |
| billing.py, billing_extended.py, flexpay.py | billing/subscription/limits | Payments (parwa $500 refund/$200 credit caps; high unlimited) |
| ticket.py, conversation.py | tickets, conversations + events/messages | Support lifecycle |
| jarvis.py, jarvis_cc.py, jarvis_activity.py | Jarvis admin AI tables | Admin copilot |
| qa / analytics / crm_analysis | QA + analytics | Reporting |
| integration.py, email_*, outbound_*, chat_widget | Channels | Email/web/widget ingestion + delivery |

## 4. REQUEST FLOW (PARWA Pipeline V2 — `app/core/parwa_pipeline/graph_v2.py`)
LangGraph StateGraph. Two agent pipelines exist and are SEPARATE (CLAUDE.md P-001) — never mix them.

**PARWA Pipeline (graph_v2.py) — MAIN product pipeline, 8 nodes + half-steps:**
```
Ticket/Msg → Node 1 ingest_classify → [Phase 11: Jarvis Awareness bridge — reads pause/red_alert/co-pilot from Redis]
  → Node 2 smart_route (tier + lane routing: INSTANT / SIMPLE / FULL)
      INSTANT → direct answer, no LLM
      SIMPLE  → Node 7 simple_resolver (1 LLM call)
      FULL    → Node 3 knowledge_fetch → 3.5 few_shot_injection
              → Node 4 reasoning_engine → 4.5 chain_of_verification (CoVe)
              → Node 5 act_verify → Node 6 quality_format → 6.5 deliver
              → Node 8 super_node (high-tier deep path)
```
- Phase 8 rationale: few-shot + CoVe make weak models (Llama 3.1 8B) viable without HEAVY tiers.
- Techniques (`app/core/techniques/`, 13 files): chain_of_thought, universe_of_thoughts, tree_of_thoughts, thread_of_thought, step_back, react, react_tools, reflexion, self_consistency, least_to_most, reverse_thinking, crp, gst — all registered via `TECHNIQUE_REGISTRY` (base_technique.py), all LLM calls via `llm_gateway` → SmartRouter → LiteLLM → Google/Cerebras/Groq (z-ai gateway mode for testing/China).
- Tiers (P-002): PARWA ($2,999/mo) + PARWA High ($3,999/mo). Mini PARWA removed 2026-07-26; legacy "mini"/"starter" strings auto-upgrade via `normalize_variant_name()`. Same 8-node pipeline for all tiers — Node 2 routes internally.

**Jarvis Pipeline (`app/core/jarvis_pipeline/graph.py`) — admin pipeline:**
```
Sense → Evaluate → Notify   (admin commands, monitoring, notifications)
```

## 5. RELIABILITY LAYERS (as wired today)
- **Grounded**: Node 3.5 few-shot injection; CLARA quality gate (`clara_quality_gate.py`).
- **Verified**: Node 4.5 CoVe (`node_4_5_cove.py`); guardrails + `confidence_scoring_engine.py`; `blocked_response_manager.py`.
- **Gated**: low confidence → Groq escalation; `escalation_vault/` for human handoff; `awaiting_human` state machine.
- **Safety**: `action_safety.py`, `llm_action_executor.py` gate financial/refund actions per tier limits (P-002).

## 6. BOUNDARIES (behavior contracts)
| ID | Rule |
|---|---|
| BC-001 | company_id isolation on every query |
| BC-007 | all AI model interaction via llm_gateway |
| BC-008 | never crash — graceful fallback always returns usable response |
| BC-012 | health/ready/metrics + structured JSON errors (app/main.py) |

## 7. CONVENTIONS
- `CLAUDE.md` = behavioral rules (P-001/P-002/P-003). `AGENTS.md` = lazy-senior-dev ladder + git discipline (work on `main`, run checks before push, report unverified checks). `ECC.md` = PARWA workflow playbook.
- `worklog.md` = daily receipts; `STATE.md` = current project state; `CTO_BRIEF.md` = risk register (truthified against code).
- GRAPHY files are per-area markdown: read the area file before touching code in that area.
