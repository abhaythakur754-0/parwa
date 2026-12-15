# BACKEND GRAPHY
_Auto-generated from code · commit 5005b09 (main)_

Parent: /GRAPHY.md. Deep-dive: `backend/app/GRAPHY.md`. Paths relative to `backend/`. `backend/tests/` (240 test files) intentionally not mapped.

## BACKEND ROOT (5)
| File | Defs | Purpose |
|---|---|---|
| `conftest.py` | 0 | — |
| `daemon.py` | 1 | — |
| `fix_database_connection.py` | 7 | — |
| `run_space_worker.py` | 9 | — |

## PARWA_CORE (0)
| File | Defs | Purpose |
|---|---|---|

## SHARED (7)
| File | Defs | Purpose |
|---|---|---|
| `shared/knowledge_base/reindexing.py` | 7 | — |
| `shared/knowledge_base/vector_search.py` | 8 | — |
| `shared/utils/datetime.py` | 5 | — |
| `shared/utils/pagination.py` | 4 | — |
| `shared/utils/security.py` | 8 | — |
| `shared/utils/token_encryption.py` | 5 | — |
| `shared/utils/validators.py` | 5 | — |

## SECURITY (2)
| File | Defs | Purpose |
|---|---|---|
| `security/api_keys.py` | 10 | — |
| `security/circuit_breaker.py` | 2 | — |

## WORKER (1)
| File | Defs | Purpose |
|---|---|---|
| `worker/main.py` | 2 | — |

## SCRIPTS (8)
| File | Defs | Purpose |
|---|---|---|
| `scripts/clean_user_data.py` | 2 | — |
| `scripts/jarvis_manual_chat.py` | 5 | — |
| `scripts/migrate_oauth_credentials_encryption.py` | 7 | One-time, idempotent migration of legacy OAuth credentials to Fernet encryption. |
| `scripts/mock_superglue_oauth.py` | 1 | Isolated Superglue-compatible OAuth stub used only by Browser Backend E2E. |
| `scripts/parwa_superglue_api_e2e.py` | 2 | Live PARWA → Superglue connection API test using disposable synthetic providers. |
| `scripts/provider_sandbox_smoke.py` | 7 | Read-only connectivity checks for configured provider sandbox credentials. |
| `scripts/seed_browser_e2e_user.py` | 0 | Create an isolated, authenticated tenant for the browser E2E workflow. |
| `scripts/superglue_gmail_read_smoke.py` | 4 | Verify a pre-authorized Gmail test tenant with a GET-only Superglue tool. |

## DATABASE MODELS (40 files → tablenames)
| File | Tablenames | Purpose |
|---|---|---|
| `database/models/activity_log.py` | activity_log | — |
| `database/models/ai_pipeline.py` | api_providers, service_configs, gsd_sessions, confidence_scores, guardrail_blocks, guardrail_rules, prompt_templates, model_usage_logs, ai_wiki_entries | — |
| `database/models/analytics.py` | metric_aggregates, roi_snapshots, drift_reports, qa_scores, training_runs | — |
| `database/models/api_key_audit.py` | api_key_audit_log | — |
| `database/models/approval.py` | approval_queues, auto_approve_rules, executed_actions, undo_log | — |
| `database/models/billing.py` | subscriptions, invoices, overage_charges, transactions, cancellation_requests | — |
| `database/models/billing_extended.py` | client_refunds, payment_methods, usage_records, variant_limits, idempotency_keys, webhook_sequences, proration_audits, payment_failures, paddle_webhook_events, paddle_reconciliation_reports | — |
| `database/models/business_email_otp.py` | business_email_otps | — |
| `database/models/chat_widget.py` | chat_widget_sessions, chat_widget_messages, canned_responses, chat_widget_configs | — |
| `database/models/core.py` | companies, users, refresh_tokens, mfa_secrets, backup_codes, api_keys, agents, emergency_states, user_notification_preferences, verification_tokens, password_reset_tokens, oauth_accounts, company_settings, llm_request_queue, superglue_call_queue, ticket_tool_executions | — |
| `database/models/core_rate_limit.py` | rate_limit_events | — |
| `database/models/crm_analysis.py` | crm_analysis_results | — |
| `database/models/email_bounces.py` | email_bounces, customer_email_status, email_deliverability_alerts | — |
| `database/models/email_channel.py` | inbound_emails, email_threads | — |
| `database/models/email_delivery_event.py` | email_delivery_events | — |
| `database/models/flexpay.py` | flexpay_plans, flexpay_installments | — |
| `database/models/ghostwriter.py` | ghostwriter_drafts | — |
| `database/models/integration.py` | integrations, superglue_tenant_accounts, rest_connectors, webhook_integrations, mcp_connections, db_connections, event_buffer, error_log, audit_trail, outgoing_webhooks | — |
| `database/models/jarvis.py` | jarvis_sessions, jarvis_messages, jarvis_knowledge_used, jarvis_action_tickets, jarvis_message_queue | — |
| `database/models/jarvis_activity.py` | jarvis_activity_events | — |
| `database/models/jarvis_cc.py` | jarvis_awareness_snapshots, jarvis_commands, jarvis_proactive_alerts | — |
| `database/models/langgraph_dlq.py` | langgraph_dlq_entries | — |
| `database/models/onboarding.py` | onboarding_sessions, consent_records, knowledge_documents, document_chunks, demo_sessions, newsletter_subscribers | — |
| `database/models/ooo_detection.py` | ooo_detection_rules, ooo_detection_log, ooo_sender_profiles | — |
| `database/models/outbound_email.py` | outbound_emails | — |
| `database/models/outbound_webhook.py` | outbound_webhooks | — |
| `database/models/phone_otp.py` | phone_otps | — |
| `database/models/provider_config.py` | provider_configurations | — |
| `database/models/qa_score.py` | qa_report_card | — |
| `database/models/remaining.py` | response_templates, email_logs, rate_limit_counters, feature_flags, classification_log, guardrails_audit_log, guardrails_blocked_queue, ai_response_feedback, confidence_thresholds, human_corrections, approval_batches, notifications, notification_preferences, notification_logs, first_victories | — |
| `database/models/shadow_mode.py` | shadow_mode_configs, shadow_mode_results | — |
| `database/models/sms_channel.py` | sms_messages, sms_conversations, sms_channel_configs | — |
| `database/models/superglue_action_safety.py` | superglue_action_safety | SuperglueActionSafety model — persisted safety classification for Superglue tools. |
| `database/models/technique.py` | technique_configurations, technique_executions, technique_versions | — |
| `database/models/tickets.py` | customers, channels, tickets, ticket_messages, ticket_attachments, ticket_internal_notes, ticket_status_changes, sla_policies, sla_timers, ticket_assignments, bulk_action_logs, ticket_merges, notification_templates, ticket_feedbacks, customer_channels, identity_match_logs, ticket_intents, classification_corrections, assignment_rules, bulk_action_failures, channel_configs, customer_merge_audits, ticket_triggers, custom_fields, ticket_collisions | — |
| `database/models/training.py` | training_datasets, training_checkpoints, agent_mistakes, agent_performance | — |
| `database/models/user_details.py` | user_details | — |
| `database/models/variant_engine.py` | variant_ai_capabilities, variant_instances, variant_workload_distribution, ai_agent_assignments, custom_categories, technique_caches, ai_token_budgets, prompt_injection_attempts, ai_performance_variant_metrics, pipeline_state_snapshots, agent_templates | — |
| `database/models/voice_channel.py` | voice_calls, voice_conversations, voice_channel_configs, voice_call_turns | — |
| `database/models/webhook_event.py` | webhook_events | — |

## ALEMBIC MIGRATIONS (59)
| Migration | Note |
|---|---|
| `database/alembic/env.py` | — |
| `database/alembic/versions/001_initial_schema.py` | 001_initial_schema: Core tables (companies, users, api_keys, sessions, etc.) |
| `database/alembic/versions/002_ticketing_tables.py` | 002_ticketing_tables: Tickets, TicketMessages, Customers, Channels + Week 4 tables |
| `database/alembic/versions/003_ai_pipeline_tables.py` | 003_ai_pipeline_tables: api_providers, service_configs, gsd_sessions, |
| `database/alembic/versions/004_integration_tables.py` | 004_integration_tables: integrations, connectors, MCP, DB connections, etc. |
| `database/alembic/versions/005_audit_billing_tables.py` | 005_audit_billing_tables: audit_trail, webhook_events, |
| `database/alembic/versions/006_analytics_onboarding_tables.py` | 006_analytics_onboarding_tables: metric_aggregates, roi_snapshots, |
| `database/alembic/versions/007_remaining_gap_tables.py` | 007_remaining_gap_tables: approval_queues, auto_approve_rules, |
| `database/alembic/versions/008_technique_tables.py` | 008_technique_tables: technique_configurations, technique_executions, |
| `database/alembic/versions/009_billing_extended_tables.py` | — |
| `database/alembic/versions/010_onboarding_extended.py` | 010_onboarding_extended: user_details table + extend onboarding_sessions |
| `database/alembic/versions/011_phase3_variant_engine.py` | 011_phase3_variant_engine: 9 tables for Phase 3 AI Engine |
| `database/alembic/versions/012_jarvis_system.py` | 012_jarvis_system: Jarvis onboarding chat system |
| `database/alembic/versions/013_email_verification_settings.py` | 013_email_verification_settings: Email verification settings & tokens |
| `database/alembic/versions/014_email_verification.py` | 014_email_verification: Email verification tokens & flow |
| `database/alembic/versions/015_business_email_otp.py` | Add business_email_otps table |
| `database/alembic/versions/016_email_channel_tables.py` | Alembic migration 016: Email channel tables. |
| `database/alembic/versions/017_outbound_email.py` | Week 13 Day 2: Outbound email tracking table |
| `database/alembic/versions/018_email_delivery_events.py` | Week 13 Day 3: Email delivery events table |
| `database/alembic/versions/019_ooo_bounce_tables.py` | Week 13 Day 3: OOO detection tables and email bounces tables |
| `database/alembic/versions/020_jarvis_cc_tables.py` | 020_jarvis_cc_tables: Jarvis Customer Care persistence |
| `database/alembic/versions/021_fix_session_ticket_fk.py` | CROSS-16: Fix orphan FK references to non-existent sessions table. |
| `database/alembic/versions/022_enable_rls.py` | 022_enable_rls: PostgreSQL Row-Level Security on all tenant-scoped tables. |
| `database/alembic/versions/023_paddle_reconciliation.py` | 023_paddle_reconciliation: Paddle webhook reconciliation tables |
| `database/alembic/versions/024_shadow_mode_tables.py` | Shadow Mode tables for Phase 4 Feature Completion. |
| `database/alembic/versions/025_production_indexes_and_constraints.py` | Production indexes and constraints |
| `database/alembic/versions/026_activity_awareness_full_coverage.py` | Activity Store full awareness coverage |
| `database/alembic/versions/027_activity_log_table.py` | Create activity_log table for Jarvis non-agentic awareness |
| `database/alembic/versions/028_subscription_scheduled_changes.py` | Add scheduled_change_type, scheduled_change_variant, metadata_json to subscriptions; make user_id nullable in  |
| `database/alembic/versions/029_voice_channel_tables.py` | Voice channel tables. |
| `database/alembic/versions/030_company_unique_id.py` | Add unique_id column to companies table |
| `database/alembic/versions/031_agent_capabilities.py` | Add domain + capabilities columns to ai_agent_assignments |
| `database/alembic/versions/032_company_trial_fields.py` | Add trial tracking columns to companies |
| `database/alembic/versions/033_enable_pgvector.py` | Enable pgvector extension for semantic knowledge-base search |
| `database/alembic/versions/034_superglue_tool_columns.py` | Add Superglue tool linkage columns to ai_agent_assignments |
| `database/alembic/versions/035_approval_gates.py` | Add approval gate columns to ai_agent_assignments |
| `database/alembic/versions/036_llm_request_queue.py` | Create llm_request_queue table — DB-backed LLM call queue (survives Render restarts) |
| `database/alembic/versions/037_superglue_call_queue.py` | Create superglue_call_queue table — DB-backed queue for Superglue execute_tool calls |
| `database/alembic/versions/038_superglue_action_safety.py` | Create superglue_action_safety table — persisted safety classification for Superglue tools |
| `database/alembic/versions/039_ticket_list_indexes.py` | Alembic migration 039: Ticket list composite indexes. |
| `database/alembic/versions/040_voice_provider_turns.py` | Voice BYO provider + conversation turns |
| `database/alembic/versions/041_embedding_dim_guard.py` | Pin document_chunks.embedding to 768 dimensions (Google text-embedding-004) |
| `database/alembic/versions/042_rls_and_view_security.py` | Auto-apply Supabase security hardening on every deploy (RLS + view security) |
| `database/alembic/versions/043_razorpay_ledger_idempotency.py` | Make Razorpay billing ledger writes idempotent. |
| `database/alembic/versions/044_emergency_state_pause.py` | Ensure persisted company-wide AI pause storage exists. |
| `database/alembic/versions/045_agent_assignment_tenant_scope.py` | Add tenant ownership and RLS to agent assignments. |
| `database/alembic/versions/046_superglue_tenant_accounts.py` | Persist encrypted per-tenant Superglue service-account credentials. |
| `database/alembic/versions/047_ticket_tool_execution_idempotency.py` | Atomic tenant-scoped idempotency for agent tool side effects. |
| `database/alembic/versions/048_superglue_call_queue_security.py` | Tenant-isolated, encrypted Superglue call recovery queue. |
| `database/alembic/versions/049_paddle_tenant_rls.py` | Add tenant row-level security to Paddle tables created after migration 022. |
| `database/alembic/versions/050_jarvis_rls_and_vault_retry.py` | Close public Jarvis table access and install the atomic vault retry RPC. |
| `database/alembic/versions/051_restrict_public_default_privileges.py` | Restrict API-role defaults for future Postgres-owned public objects. |
| `database/alembic/versions/052_escalation_vault_payload_columns.py` | Add the complete Supabase escalation-vault payload columns. |
| `database/alembic/versions/053_revoke_public_app_function_execution.py` | Remove public API execution from app-owned PostgreSQL functions. |
| `database/alembic/versions/054_jarvis_restricted_storage.py` | Create isolated, tenant-scoped PostgreSQL storage for Jarvis and the vault. |
| `database/alembic/versions/055_reconcile_company_id_rls.py` | Reconcile Row-Level Security for every public table carrying company_id. |
| `database/alembic/versions/056_harden_public_function_search_path.py` | Pin a safe search_path on application-owned PL/pgSQL functions. |
| `database/alembic/versions/057_webhook_tenant_idempotency.py` | Scope generic webhook idempotency to the owning tenant. |
| `database/alembic/versions/058_integration_requirements.py` | Persist customer-facing integration requirements. |

## DATABASE ROOT (1)
| File | Purpose |
|---|---|
| `database/base.py` | — |

## DATABASE/SQL (1)
| File | Purpose |
|---|---|
| `database/sql/variant_agent_user.sql` | SQL schema |

## DATABASE/MIGRATIONS (1)
| File | Purpose |
|---|---|
| `database/migrations/add_unique_id.sql` | SQL schema |
