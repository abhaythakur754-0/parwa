# BACKEND/APP GRAPHY
_Auto-generated from code · commit 5005b09 (main)_

Parent: /GRAPHY.md · Deep-dive for `backend/app/`. All paths relative to `backend/app/`. Tests excluded.

## ENTRYPOINTS (root) (4)
| File | Defs | Purpose |
|---|---|---|
| `config.py` | 5 | — |
| `exceptions.py` | 11 | — |
| `logger.py` | 3 | — |
| `main.py` | 7 | — |

## API ROUTERS (90)
| File | Defs | Purpose |
|---|---|---|
| `api/admin.py` | 13 | — |
| `api/admin_bootstrap.py` | 8 | — |
| `api/ai_agent.py` | 13 | — |
| `api/ai_classification.py` | 10 | — |
| `api/ai_engine.py` | 45 | — |
| `api/ai_signals.py` | 9 | — |
| `api/api_keys.py` | 5 | — |
| `api/api_utils.py` | 5 | — |
| `api/approval.py` | 9 | — |
| `api/audit.py` | 12 | — |
| `api/auth.py` | 16 | — |
| `api/billing.py` | 36 | — |
| `api/billing_razorpay.py` | 13 | — |
| `api/bounce_complaint.py` | 6 | — |
| `api/builder_agent.py` | 8 | — |
| `api/carrier_actions.py` | 9 | — |
| `api/channels.py` | 9 | — |
| `api/chat_widget.py` | 24 | — |
| `api/classification.py` | 4 | — |
| `api/client.py` | 11 | — |
| `api/collisions.py` | 10 | — |
| `api/crm_actions.py` | 13 | — |
| `api/crm_webhooks.py` | 16 | — |
| `api/cross_channel.py` | 5 | — |
| `api/custom_connectors.py` | 6 | — |
| `api/custom_fields.py` | 16 | — |
| `api/customers.py` | 11 | — |
| `api/debug.py` | 16 | — |
| `api/deps.py` | 7 | — |
| `api/dlq.py` | 14 | — |
| `api/ecommerce_actions.py` | 15 | — |
| `api/email_channel.py` | 8 | — |
| `api/escalation.py` | 20 | — |
| `api/flexpay.py` | 18 | — |
| `api/ghostwriter.py` | 5 | — |
| `api/health.py` | 16 | — |
| `api/identity.py` | 5 | — |
| `api/integration_cache.py` | 4 | — |
| `api/integrations.py` | 49 | — |
| `api/jarvis.py` | 25 | — |
| `api/jarvis_cc.py` | 33 | — |
| `api/jarvis_chat.py` | 8 | — |
| `api/jarvis_integrations.py` | 24 | — |
| `api/jarvis_onboarding.py` | 24 | — |
| `api/jarvis_queue.py` | 5 | — |
| `api/jarvis_routes.py` | 41 | — |
| `api/knowledge_base.py` | 16 | — |
| `api/mfa.py` | 19 | — |
| `api/models.py` | 35 | — |
| `api/notifications.py` | 27 | — |
| `api/onboarding.py` | 13 | — |
| `api/onboarding_agent_builder.py` | 5 | — |
| `api/onboarding_build.py` | 8 | — |
| `api/onboarding_builder_from_kb.py` | 8 | — |
| `api/onboarding_recommendations.py` | 6 | — |
| `api/ooo_detection.py` | 8 | — |
| `api/pricing.py` | 14 | — |
| `api/public.py` | 3 | — |
| `api/qa_metrics.py` | 2 | — |
| `api/rag.py` | 7 | — |
| `api/razorpay_checkout.py` | 2 | — |
| `api/response.py` | 34 | — |
| `api/schemas/workflow.py` | 33 | — |
| `api/shadow_mode.py` | 12 | — |
| `api/signals.py` | 4 | — |
| `api/sla.py` | 10 | — |
| `api/sms_channel.py` | 13 | — |
| `api/sse.py` | 4 | — |
| `api/superglue_actions.py` | 8 | PARWA Superglue Actions Router — manage tool action safety classifications. |
| `api/superglue_systems.py` | 32 | — |
| `api/system_health.py` | 12 | — |
| `api/technique_config.py` | 10 | — |
| `api/ticket_analytics.py` | 14 | — |
| `api/ticket_assignment.py` | 23 | — |
| `api/ticket_bulk.py` | 9 | — |
| `api/ticket_classification.py` | 15 | — |
| `api/ticket_lifecycle.py` | 29 | — |
| `api/ticket_merge.py` | 5 | — |
| `api/ticket_messages.py` | 12 | — |
| `api/ticket_notes.py` | 12 | — |
| `api/ticket_search.py` | 14 | — |
| `api/ticket_templates.py` | 15 | — |
| `api/ticket_timeline.py` | 8 | — |
| `api/tickets.py` | 24 | — |
| `api/triggers.py` | 11 | — |
| `api/user_details.py` | 7 | — |
| `api/verification.py` | 8 | — |
| `api/voice_channel.py` | 20 | — |
| `api/webhooks.py` | 12 | — |
| `api/workflow.py` | 19 | — |

## SERVICES (163)
| File | Defs | Purpose |
|---|---|---|
| `services/activity_log_service.py` | 1 | — |
| `services/activity_store.py` | 16 | — |
| `services/agent_assignment_service.py` | 24 | — |
| `services/agent_template_manager.py` | 2 | — |
| `services/ai_service.py` | 8 | — |
| `services/analytics_service.py` | 10 | — |
| `services/anti_arbitrage_service.py` | 10 | — |
| `services/api_key_service.py` | 10 | — |
| `services/assignment_service.py` | 2 | — |
| `services/attachment_service.py` | 1 | — |
| `services/audit_log_service.py` | 15 | — |
| `services/audit_service.py` | 12 | — |
| `services/auth_service.py` | 12 | — |
| `services/auto_retry_service.py` | 5 | Phase 3 — Auto-retry escalated tickets when the missing connection arrives. |
| `services/bounce_complaint_service.py` | 1 | — |
| `services/brand_voice_service.py` | 18 | — |
| `services/bulk_action_service.py` | 5 | — |
| `services/business_email_otp_service.py` | 6 | — |
| `services/category_service.py` | 1 | — |
| `services/channel_service.py` | 1 | — |
| `services/chat_widget_service.py` | 1 | — |
| `services/classification_service.py` | 3 | — |
| `services/client_factory.py` | 7 | — |
| `services/client_refund_service.py` | 4 | — |
| `services/collision_service.py` | 1 | — |
| `services/company_service.py` | 8 | — |
| `services/conversation_service.py` | 8 | — |
| `services/cost_protection_service.py` | 10 | — |
| `services/crm_analyzer_service.py` | 1 | — |
| `services/crm_history_backfill.py` | 9 | Phase 2 — Learn from CRM history (admin-triggered backfill). |
| `services/crm_resolution_service.py` | 1 | — |
| `services/cross_channel_service.py` | 1 | — |
| `services/custom_connector_service.py` | 2 | — |
| `services/custom_field_service.py` | 1 | — |
| `services/customer_service.py` | 1 | — |
| `services/data_freshness_service.py` | 4 | — |
| `services/demo_billing_service.py` | 1 | — |
| `services/demo_knowledge_base_service.py` | 1 | — |
| `services/demo_output_filter.py` | 3 | — |
| `services/demo_usage_service.py` | 1 | — |
| `services/demo_variant_bridge.py` | 1 | — |
| `services/email_channel_service.py` | 1 | — |
| `services/email_service.py` | 16 | — |
| `services/embedding_service.py` | 4 | — |
| `services/entitlement_middleware.py` | 11 | — |
| `services/escalation_ask.py` | 5 | Structured escalation asks — "here is my problem, here is what I need". |
| `services/escalation_notify.py` | 4 | — |
| `services/fake_request_generator.py` | 6 | — |
| `services/file_storage_service.py` | 1 | — |
| `services/flexpay_scheduler.py` | 5 | — |
| `services/flexpay_service.py` | 12 | — |
| `services/ghostwriter_service.py` | 11 | — |
| `services/identity_resolution_service.py` | 1 | — |
| `services/incident_service.py` | 2 | — |
| `services/integration_cache_service.py` | 3 | — |
| `services/integration_requirements.py` | 17 | Normalize CRM Analyser requirements and reconcile them with PARWA-owned evidence. |
| `services/integration_service.py` | 3 | — |
| `services/intent_prompt_templates.py` | 2 | — |
| `services/intent_technique_mapper.py` | 3 | — |
| `services/internal_note_service.py` | 1 | — |
| `services/invoice_service.py` | 5 | — |
| `services/jarvis/_shared.py` | 3 | — |
| `services/jarvis/chat.py` | 33 | — |
| `services/jarvis/handoff.py` | 10 | — |
| `services/jarvis/payment.py` | 10 | — |
| `services/jarvis/tickets.py` | 34 | — |
| `services/jarvis/utils.py` | 30 | — |
| `services/jarvis_activity_store.py` | 18 | — |
| `services/jarvis_agents/command_graph.py` | 7 | — |
| `services/jarvis_agents/command_state.py` | 5 | — |
| `services/jarvis_agents/nodes/approval_gate.py` | 5 | — |
| `services/jarvis_agents/nodes/command_executor.py` | 10 | — |
| `services/jarvis_agents/nodes/command_router.py` | 4 | — |
| `services/jarvis_agents/nodes/escalation_agent.py` | 1 | — |
| `services/jarvis_agents/nodes/jarvis_awareness_injector.py` | 9 | — |
| `services/jarvis_agents/nodes/notification_agent.py` | 1 | — |
| `services/jarvis_agents/nodes/pipeline_query_agent.py` | 5 | — |
| `services/jarvis_agents/nodes/quality_recovery_agent.py` | 1 | — |
| `services/jarvis_agents/nodes/reassignment_agent.py` | 1 | — |
| `services/jarvis_agents/nodes/sla_protection_agent.py` | 1 | — |
| `services/jarvis_agents/pipeline_feedback.py` | 7 | — |
| `services/jarvis_agents/variant_bridge.py` | 17 | — |
| `services/jarvis_agents/zai_client.py` | 2 | — |
| `services/jarvis_awareness_alerts.py` | 5 | — |
| `services/jarvis_awareness_engine.py` | 47 | — |
| `services/jarvis_cc_service.py` | 16 | — |
| `services/jarvis_command_service.py` | 37 | — |
| `services/jarvis_event_dispatcher.py` | 7 | — |
| `services/jarvis_function_registry.py` | 7 | — |
| `services/jarvis_knowledge_service.py` | 5 | — |
| `services/jarvis_lightweight_pipeline.py` | 1 | — |
| `services/jarvis_onboarding_service.py` | 17 | — |
| `services/jarvis_orchestrator.py` | 51 | — |
| `services/jarvis_proactive_injector.py` | 6 | — |
| `services/jarvis_product_commands.py` | 12 | — |
| `services/jarvis_queue_worker.py` | 3 | — |
| `services/jarvis_safety_gate.py` | 11 | — |
| `services/jarvis_service.py` | 0 | — |
| `services/langgraph_dlq_service.py` | 1 | — |
| `services/lead_service.py` | 11 | — |
| `services/message_service.py` | 1 | — |
| `services/mfa_service.py` | 9 | — |
| `services/notification_preference_service.py` | 2 | — |
| `services/notification_service.py` | 1 | — |
| `services/notification_template_service.py` | 1 | — |
| `services/onboarding_service.py` | 11 | — |
| `services/ooo_detection_service.py` | 1 | — |
| `services/openapi_importer_service.py` | 1 | — |
| `services/outbound_email_service.py` | 1 | — |
| `services/outbound_webhook_service.py` | 5 | — |
| `services/overage_service.py` | 3 | — |
| `services/password_reset_service.py` | 5 | — |
| `services/payment_failure_service.py` | 4 | — |
| `services/payment_service.py` | 5 | — |
| `services/phone_otp_service.py` | 4 | — |
| `services/pii_scan_service.py` | 1 | — |
| `services/pipeline_dispatcher.py` | 11 | — |
| `services/pricing_service.py` | 5 | — |
| `services/priority_service.py` | 1 | — |
| `services/prompt_template_service.py` | 14 | — |
| `services/proration_service.py` | 4 | — |
| `services/provider_management_service.py` | 13 | — |
| `services/qa_service.py` | 9 | — |
| `services/razorpay_service.py` | 19 | — |
| `services/response_template_service.py` | 10 | — |
| `services/rule_migration_service.py` | 1 | — |
| `services/self_healing_service.py` | 8 | — |
| `services/sentiment_technique_mapper.py` | 2 | — |
| `services/session_service.py` | 4 | — |
| `services/shadow_mode_service.py` | 4 | — |
| `services/sla_service.py` | 5 | — |
| `services/sms_channel_service.py` | 1 | — |
| `services/spam_detection_service.py` | 1 | — |
| `services/stale_ticket_service.py` | 1 | — |
| `services/subscription_service.py` | 8 | — |
| `services/superglue_action_service.py` | 5 | Business logic service for Superglue Action Safety. |
| `services/tag_service.py` | 1 | — |
| `services/task_decomposition_service.py` | 9 | — |
| `services/technique_cache_service.py` | 8 | — |
| `services/template_service.py` | 1 | — |
| `services/ticket_analytics_service.py` | 8 | — |
| `services/ticket_lifecycle_service.py` | 1 | — |
| `services/ticket_merge_service.py` | 6 | — |
| `services/ticket_search_service.py` | 1 | — |
| `services/ticket_service.py` | 1 | — |
| `services/ticket_state_machine.py` | 2 | — |
| `services/token_budget_service.py` | 9 | — |
| `services/training_data_isolation.py` | 11 | — |
| `services/trigger_service.py` | 1 | — |
| `services/usage_burst_protection.py` | 10 | — |
| `services/usage_tracking_service.py` | 4 | — |
| `services/user_details_service.py` | 10 | — |
| `services/variant_capability_service.py` | 11 | — |
| `services/variant_instance_service.py` | 24 | — |
| `services/variant_limit_service.py` | 4 | — |
| `services/variant_orchestration_service.py` | 17 | — |
| `services/verification_service.py` | 6 | — |
| `services/voice_channel_service.py` | 1 | — |
| `services/voice_conversation_engine.py` | 2 | Voice Conversation Engine — the AI brain for live phone calls. |
| `services/webhook_action_processor.py` | 8 | — |
| `services/webhook_ordering_service.py` | 11 | — |
| `services/webhook_processor.py` | 9 | — |
| `services/webhook_service.py` | 9 | — |

## MIDDLEWARE (11)
| File | Defs | Purpose |
|---|---|---|
| `middleware/activity_capture.py` | 1 | — |
| `middleware/ai_entitlement.py` | 4 | — |
| `middleware/api_key_auth.py` | 4 | — |
| `middleware/csrf.py` | 2 | — |
| `middleware/error_handler.py` | 4 | — |
| `middleware/ip_allowlist.py` | 1 | — |
| `middleware/rate_limit.py` | 2 | — |
| `middleware/request_logger.py` | 2 | — |
| `middleware/security_headers.py` | 1 | PARWA Security Headers Middleware — Rust-accelerated. |
| `middleware/tenant.py` | 2 | — |
| `middleware/variant_check.py` | 1 | — |

## SCHEMAS (34)
| File | Defs | Purpose |
|---|---|---|
| `schemas/admin.py` | 23 | — |
| `schemas/api_key.py` | 5 | — |
| `schemas/approval.py` | 15 | — |
| `schemas/assignment.py` | 5 | — |
| `schemas/auth.py` | 11 | — |
| `schemas/billing.py` | 25 | — |
| `schemas/bounce_complaint.py` | 8 | — |
| `schemas/bulk_action.py` | 12 | — |
| `schemas/channel.py` | 4 | — |
| `schemas/chat_widget.py` | 22 | — |
| `schemas/customer.py` | 23 | — |
| `schemas/email.py` | 8 | — |
| `schemas/email_channel.py` | 7 | — |
| `schemas/file_storage.py` | 6 | — |
| `schemas/integration.py` | 27 | — |
| `schemas/jarvis.py` | 27 | — |
| `schemas/jarvis_cc.py` | 29 | — |
| `schemas/jarvis_chat.py` | 6 | — |
| `schemas/mfa.py` | 14 | — |
| `schemas/notification.py` | 22 | — |
| `schemas/onboarding.py` | 16 | — |
| `schemas/ooo_detection.py` | 9 | — |
| `schemas/pagination.py` | 2 | — |
| `schemas/phone_otp.py` | 4 | — |
| `schemas/public.py` | 3 | — |
| `schemas/sla.py` | 17 | — |
| `schemas/sms_channel.py` | 12 | — |
| `schemas/superglue_actions.py` | 7 | Pydantic schemas for Superglue Actions API. |
| `schemas/technique.py` | 9 | — |
| `schemas/ticket.py` | 22 | — |
| `schemas/ticket_lifecycle.py` | 15 | — |
| `schemas/ticket_message.py` | 7 | — |
| `schemas/variant_schemas.py` | 7 | — |
| `schemas/webhook.py` | 2 | — |

## SECURITY (5)
| File | Defs | Purpose |
|---|---|---|
| `security/command_authorization.py` | 1 | Authorization rules for side-effecting Jarvis Customer Care commands. |
| `security/custom_connector_credentials.py` | 2 | Encrypted storage helpers for custom connector authentication settings. |
| `security/hmac_verification.py` | 6 | — |
| `security/outbound_url.py` | 7 | SSRF-safe outbound HTTPS for user-configured integration destinations. |
| `security/voice_call_policy.py` | 1 | Tenant-controlled privacy policy for outbound voice recordings. |

## TASKS (Celery) (35)
| File | Defs | Purpose |
|---|---|---|
| `tasks/ai_engine_tasks.py` | 4 | — |
| `tasks/ai_tasks.py` | 5 | — |
| `tasks/analytics_tasks.py` | 3 | — |
| `tasks/approval_tasks.py` | 3 | — |
| `tasks/base_task.py` | 7 | — |
| `tasks/billing_tasks.py` | 9 | — |
| `tasks/celery_app.py` | 5 | — |
| `tasks/celery_health.py` | 4 | — |
| `tasks/dlq_retry_tasks.py` | 3 | — |
| `tasks/email_channel_tasks.py` | 4 | — |
| `tasks/email_tasks.py` | 5 | — |
| `tasks/error_callbacks.py` | 2 | — |
| `tasks/event_tasks.py` | 2 | — |
| `tasks/example_tasks.py` | 3 | — |
| `tasks/jarvis_awareness_tasks.py` | 4 | — |
| `tasks/jarvis_command_tasks.py` | 2 | — |
| `tasks/knowledge_tasks.py` | 5 | — |
| `tasks/notification_tasks.py` | 11 | — |
| `tasks/payment_failure_tasks.py` | 5 | — |
| `tasks/periodic.py` | 14 | — |
| `tasks/pipeline_tasks.py` | 1 | — |
| `tasks/reconciliation_tasks.py` | 11 | — |
| `tasks/redis_cleanup_tasks.py` | 3 | — |
| `tasks/self_healing_tasks.py` | 5 | — |
| `tasks/sla_tasks.py` | 6 | — |
| `tasks/sms_tasks.py` | 3 | — |
| `tasks/technique_tasks.py` | 4 | — |
| `tasks/ticket_lifecycle_tasks.py` | 10 | — |
| `tasks/ticket_tasks.py` | 17 | — |
| `tasks/training_tasks.py` | 10 | — |
| `tasks/usage_tasks.py` | 5 | — |
| `tasks/webhook/example_webhook_task.py` | 1 | — |
| `tasks/webhook_recovery.py` | 7 | — |
| `tasks/webhook_tasks.py` | 5 | — |
| `tasks/workflow_tasks.py` | 6 | — |

## WEBHOOKS (3)
| File | Defs | Purpose |
|---|---|---|
| `webhooks/brevo_handler.py` | 9 | — |
| `webhooks/shopify_handler.py` | 7 | — |
| `webhooks/twilio_handler.py` | 9 | — |

## CLIENTS (1)
| File | Defs | Purpose |
|---|---|---|
| `clients/razorpay_client.py` | 6 | — |

## SHARED (5)
| File | Defs | Purpose |
|---|---|---|
| `shared/knowledge_base/chunker.py` | 2 | — |
| `shared/knowledge_base/manager.py` | 1 | — |
| `shared/knowledge_base/reindexing.py` | 3 | — |
| `shared/knowledge_base/retriever.py` | 3 | — |
| `shared/knowledge_base/vector_search.py` | 8 | — |

## CORE · parwa_pipeline (MAIN product pipeline: graph_v2.py + nodes) (21)
| File | Defs | Purpose |
|---|---|---|
| `core/parwa_pipeline/ai_wiki_store.py` | 14 | — |
| `core/parwa_pipeline/delivery_circuit_breaker.py` | 4 | — |
| `core/parwa_pipeline/dlq.py` | 9 | — |
| `core/parwa_pipeline/graph_v2.py` | 16 | — |
| `core/parwa_pipeline/llm_client.py` | 28 | — |
| `core/parwa_pipeline/nodes/node_1_ingest_classify.py` | 17 | — |
| `core/parwa_pipeline/nodes/node_2_smart_route.py` | 11 | — |
| `core/parwa_pipeline/nodes/node_3_5_few_shot.py` | 4 | — |
| `core/parwa_pipeline/nodes/node_3_knowledge_fetch.py` | 50 | — |
| `core/parwa_pipeline/nodes/node_4_5_cove.py` | 6 | — |
| `core/parwa_pipeline/nodes/node_4_reasoning_engine.py` | 34 | — |
| `core/parwa_pipeline/nodes/node_5_act_verify.py` | 25 | — |
| `core/parwa_pipeline/nodes/node_6_5_deliver.py` | 12 | — |
| `core/parwa_pipeline/nodes/node_6_quality_format.py` | 27 | — |
| `core/parwa_pipeline/nodes/node_7_simple_resolver.py` | 18 | — |
| `core/parwa_pipeline/nodes/node_8_super_node.py` | 11 | — |
| `core/parwa_pipeline/nvidia_embedding.py` | 6 | — |
| `core/parwa_pipeline/parwa_bridge.py` | 9 | — |
| `core/parwa_pipeline/pipeline_config.py` | 0 | — |
| `core/parwa_pipeline/retry.py` | 5 | LLM call retry with exponential backoff for LangGraph nodes. |
| `core/parwa_pipeline/state_v2.py` | 2 | — |

## CORE · jarvis_pipeline (admin pipeline: graph.py Sense→Evaluate→Notify) (24)
| File | Defs | Purpose |
|---|---|---|
| `core/jarvis_pipeline/agent_provisioner.py` | 2 | — |
| `core/jarvis_pipeline/approval_gates.py` | 4 | — |
| `core/jarvis_pipeline/command_parser.py` | 13 | — |
| `core/jarvis_pipeline/confidence_engine.py` | 5 | — |
| `core/jarvis_pipeline/copilot_mode.py` | 6 | — |
| `core/jarvis_pipeline/graph.py` | 4 | — |
| `core/jarvis_pipeline/health_scorer.py` | 4 | — |
| `core/jarvis_pipeline/jarvis_auth.py` | 6 | — |
| `core/jarvis_pipeline/jarvis_db.py` | 10 | — |
| `core/jarvis_pipeline/jarvis_storage.py` | 11 | Restricted PostgreSQL connection shared by Jarvis and the escalation vault. |
| `core/jarvis_pipeline/nodes/jarvis_1_sense.py` | 2 | — |
| `core/jarvis_pipeline/nodes/jarvis_2_evaluate.py` | 10 | — |
| `core/jarvis_pipeline/nodes/jarvis_3_notify.py` | 19 | — |
| `core/jarvis_pipeline/notification_center.py` | 9 | — |
| `core/jarvis_pipeline/pipeline_command_executor.py` | 17 | — |
| `core/jarvis_pipeline/quality_coach.py` | 7 | — |
| `core/jarvis_pipeline/report_generator.py` | 7 | — |
| `core/jarvis_pipeline/semantic_batcher.py` | 9 | — |
| `core/jarvis_pipeline/sentiment_router.py` | 2 | — |
| `core/jarvis_pipeline/signal_collectors.py` | 8 | — |
| `core/jarvis_pipeline/skill_instructor.py` | 4 | — |
| `core/jarvis_pipeline/sla_calculator.py` | 5 | — |
| `core/jarvis_pipeline/state.py` | 2 | Jarvis Pipeline — State Definition |
| `core/jarvis_pipeline/variant_recommender.py` | 4 | — |

## CORE · techniques (16)
| File | Defs | Purpose |
|---|---|---|
| `core/techniques/base_technique.py` | 3 | — |
| `core/techniques/chain_of_thought.py` | 6 | — |
| `core/techniques/crp.py` | 3 | — |
| `core/techniques/gst.py` | 9 | — |
| `core/techniques/least_to_most.py` | 8 | — |
| `core/techniques/react.py` | 6 | — |
| `core/techniques/react_tools.py` | 6 | — |
| `core/techniques/reflexion.py` | 10 | — |
| `core/techniques/reverse_thinking.py` | 7 | — |
| `core/techniques/self_consistency.py` | 9 | — |
| `core/techniques/step_back.py` | 5 | — |
| `core/techniques/stub_nodes.py` | 12 | — |
| `core/techniques/technique_llm_client.py` | 2 | — |
| `core/techniques/thread_of_thought.py` | 6 | — |
| `core/techniques/tree_of_thoughts.py` | 9 | — |
| `core/techniques/universe_of_thoughts.py` | 7 | — |

## CORE · providers (LLM/channel providers) (14)
| File | Defs | Purpose |
|---|---|---|
| `core/providers/api_key_detector.py` | 1 | — |
| `core/providers/base.py` | 0 | Compatibility shim. |
| `core/providers/base_provider.py` | 7 | — |
| `core/providers/email_brevo.py` | 1 | — |
| `core/providers/email_mailgun.py` | 1 | — |
| `core/providers/email_postmark.py` | 1 | — |
| `core/providers/email_sendgrid.py` | 1 | — |
| `core/providers/email_ses.py` | 1 | — |
| `core/providers/payment_stripe.py` | 1 | — |
| `core/providers/registry.py` | 2 | — |
| `core/providers/sms_twilio.py` | 1 | — |
| `core/providers/sms_vonage.py` | 1 | — |
| `core/providers/voice/base_voice_provider.py` | 5 | Voice provider adapter layer — bring-your-own calling platform. |
| `core/providers/voice/twilio_voice_provider.py` | 1 | Twilio voice provider adapter (adapter #1). |

## CORE · react_tools (ReAct agent toolbelt) (12)
| File | Defs | Purpose |
|---|---|---|
| `core/react_tools/base.py` | 0 | Compatibility shim. |
| `core/react_tools/base_tool.py` | 6 | — |
| `core/react_tools/billing_tool.py` | 4 | — |
| `core/react_tools/config_validator.py` | 2 | — |
| `core/react_tools/crm_tool.py` | 6 | — |
| `core/react_tools/custom_connector_client.py` | 10 | — |
| `core/react_tools/diagnostic_chain.py` | 3 | — |
| `core/react_tools/ecommerce_client.py` | 6 | — |
| `core/react_tools/known_issue_detector.py` | 2 | — |
| `core/react_tools/order_tool.py` | 3 | — |
| `core/react_tools/service_health_checker.py` | 3 | — |
| `core/react_tools/ticket_tool.py` | 4 | — |

## CORE · oss_stack (10)
| File | Defs | Purpose |
|---|---|---|
| `core/oss_stack/channels/poller.py` | 3 | Channel pollers — email (imap-tools) + telegram (aiogram). |
| `core/oss_stack/docparse.py` | 3 | — |
| `core/oss_stack/embeddings.py` | 8 | — |
| `core/oss_stack/entities.py` | 2 | — |
| `core/oss_stack/guard.py` | 4 | — |
| `core/oss_stack/hub.py` | 7 | — |
| `core/oss_stack/intent.py` | 4 | — |
| `core/oss_stack/kb.py` | 6 | — |
| `core/oss_stack/pii.py` | 4 | — |
| `core/oss_stack/structured.py` | 4 | — |

## CORE · enhancements (5)
| File | Defs | Purpose |
|---|---|---|
| `core/enhancements/billing_intelligence.py` | 1 | — |
| `core/enhancements/churn_retention.py` | 1 | — |
| `core/enhancements/emotional_intelligence.py` | 1 | — |
| `core/enhancements/shipping_intelligence.py` | 1 | — |
| `core/enhancements/tech_diagnostics.py` | 1 | — |

## CORE · rag (3)
| File | Defs | Purpose |
|---|---|---|
| `core/rag/hyde.py` | 7 | — |
| `core/rag/llm_reranker.py` | 4 | — |
| `core/rag/multi_query.py` | 6 | — |

## CORE · escalation_vault (4)
| File | Defs | Purpose |
|---|---|---|
| `core/escalation_vault/guidance_ticket_flow.py` | 7 | — |
| `core/escalation_vault/resume_pipeline.py` | 2 | — |
| `core/escalation_vault/vault_db.py` | 6 | — |
| `core/escalation_vault/vault_manager.py` | 1 | — |

## CORE · builder_agent (4)
| File | Defs | Purpose |
|---|---|---|
| `core/builder_agent/builder_llm.py` | 2 | — |
| `core/builder_agent/builder_non_llm.py` | 33 | — |
| `core/builder_agent/builder_pipeline.py` | 17 | — |
| `core/builder_agent/builder_state.py` | 3 | — |

## CORE · bridges (sms/payment/crm/email) (4)
| File | Defs | Purpose |
|---|---|---|
| `core/sms_bridge/sms_bridge.py` | 5 | — |

| `core/payment_bridge/payment_bridge.py` | 4 | — |

| `core/crm_bridge/crm_bridge.py` | 7 | — |

| `core/email_bridge/email_bridge.py` | 5 | — |


## CORE · security (1)
| File | Defs | Purpose |
|---|---|---|
| `core/security/security_utils.py` | 3 | — |

## CORE · root engines (112)
| File | Defs | Purpose |
|---|---|---|
| `core/action_safety.py` | 4 | — |
| `core/ai_assignment_engine.py` | 11 | — |
| `core/ai_monitoring_service.py` | 20 | — |
| `core/ai_pipeline.py` | 4 | — |
| `core/assignment_engine.py` | 20 | — |
| `core/async_db.py` | 1 | — |
| `core/blocked_response_manager.py` | 13 | — |
| `core/call_lifecycle.py` | 14 | — |
| `core/capacity_monitor.py` | 4 | — |
| `core/carrier_api_connector.py` | 1 | — |
| `core/channel_dispatcher.py` | 2 | — |
| `core/channel_permissions.py` | 3 | — |
| `core/clara_quality_gate.py` | 6 | — |
| `core/classification_engine.py` | 4 | — |
| `core/cold_start_service.py` | 7 | — |
| `core/confidence_scoring_engine.py` | 9 | — |
| `core/context_compression.py` | 7 | — |
| `core/context_health.py` | 8 | — |
| `core/conversation_summarization.py` | 13 | — |
| `core/crm_analyser_client.py` | 4 | — |
| `core/cross_variant_interaction.py` | 15 | — |
| `core/cross_variant_routing.py` | 10 | — |
| `core/custom_provider_healthcheck.py` | 1 | Authenticated health checks for customer-defined provider integrations. |
| `core/db_rls.py` | 8 | — |
| `core/draft_composer.py` | 5 | — |
| `core/dspy_integration.py` | 7 | — |
| `core/dynamic_signal_updater.py` | 4 | — |
| `core/edge_case_handlers.py` | 32 | — |
| `core/email_renderer.py` | 1 | — |
| `core/email_utils.py` | 7 | — |
| `core/event_buffer.py` | 5 | — |
| `core/event_emitter.py` | 11 | — |
| `core/events.py` | 12 | — |
| `core/external_tool_bus.py` | 4 | — |
| `core/external_tool_executor.py` | 6 | — |
| `core/fake_voting.py` | 5 | — |
| `core/generic_api_executor.py` | 3 | — |
| `core/graceful_escalation.py` | 15 | — |
| `core/gsd_engine.py` | 12 | — |
| `core/guardrails_engine.py` | 20 | — |
| `core/hallucination_detector.py` | 3 | — |
| `core/health_check.py` | 15 | — |
| `core/hmac_verify.py` | 1 | — |
| `core/industry_enum.py` | 6 | — |
| `core/integration_catalog.py` | 12 | — |
| `core/integration_disconnect_handler.py` | 5 | — |
| `core/integration_rate_limiter.py` | 2 | Tenant-aware rate limiting for outbound integration calls. |
| `core/jwt_auth.py` | 15 | — |
| `core/lane_router.py` | 5 | — |
| `core/langgraph_workflow.py` | 6 | — |
| `core/language_pipeline.py` | 9 | — |
| `core/llm_action_executor.py` | 8 | — |
| `core/llm_gateway.py` | 4 | — |
| `core/load_aware_distribution.py` | 9 | — |
| `core/loophole_engine.py` | 5 | — |
| `core/loophole_registry.py` | 5 | — |
| `core/metrics.py` | 18 | — |
| `core/model_failover.py` | 7 | — |
| `core/pagination_utils.py` | 9 | — |
| `core/partial_failure.py` | 14 | — |
| `core/parwa_core_bridge.py` | 26 | — |
| `core/parwa_core_wrapper.py` | 1 | — |
| `core/parwa_graph_state.py` | 4 | — |
| `core/per_tenant_config.py` | 11 | — |
| `core/pipeline_notification_persister.py` | 1 | — |
| `core/pricing_config.py` | 6 | — |
| `core/production_connector.py` | 4 | — |
| `core/prompt_injection_defense.py` | 10 | — |
| `core/prompt_templates.py` | 4 | — |
| `core/rag_reranking.py` | 13 | — |
| `core/rag_retrieval.py` | 3 | — |
| `core/redis.py` | 19 | — |
| `core/redis_fallback.py` | 1 | — |
| `core/redis_health_tracker.py` | 3 | — |
| `core/redis_key_manager.py` | 14 | — |
| `core/redis_url_safety.py` | 3 | Safe parsing helpers for Redis connection URLs. |
| `core/regulatory_guardrails.py` | 6 | — |
| `core/remote_builder_client.py` | 5 | — |
| `core/response_formatters.py` | 20 | — |
| `core/response_generator.py` | 4 | — |
| `core/rule_ai_migration.py` | 20 | — |
| `core/rule_to_ai_migration.py` | 18 | — |
| `core/schema_metadata.py` | 10 | Privacy-preserving database schema metadata normalization. |
| `core/self_healing_engine.py` | 16 | — |
| `core/semantic_clustering.py` | 10 | — |
| `core/sentiment_engine.py` | 12 | — |
| `core/sentry.py` | 14 | — |
| `core/session_continuity.py` | 13 | — |
| `core/shared_gsd.py` | 5 | — |
| `core/signal_extraction.py` | 3 | — |
| `core/smart_router.py` | 11 | — |
| `core/socketio.py` | 11 | — |
| `core/state_migration.py` | 9 | — |
| `core/state_serialization.py` | 21 | — |
| `core/storage.py` | 12 | — |
| `core/superglue_client.py` | 41 | — |
| `core/superglue_tenant_accounts.py` | 3 | Tenant-scoped Superglue service-account provisioning. |
| `core/superglue_tool_generator.py` | 20 | — |
| `core/technique_caching.py` | 3 | — |
| `core/technique_executor.py` | 3 | — |
| `core/technique_metrics.py` | 6 | — |
| `core/technique_metrics_pipeline.py` | 5 | — |
| `core/technique_router.py` | 12 | — |
| `core/technique_tier_access.py` | 4 | — |
| `core/temp_agent_expiry.py` | 5 | — |
| `core/tenant_context.py` | 12 | — |
| `core/ticket_events.py` | 17 | — |
| `core/variant_pipeline_bridge.py` | 12 | — |
| `core/variant_router.py` | 15 | — |
| `core/variant_service.py` | 3 | — |
| `core/variant_tier_mapper.py` | 8 | — |
| `core/variant_transition.py` | 7 | — |
