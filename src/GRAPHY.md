# FRONTEND GRAPHY (src/)
_Auto-generated from code · commit 5005b09 (main)_

Next.js App Router at repo root. Parent: /GRAPHY.md. Paths relative to `src/`. Test files excluded.

## APP ROUTES (src/app) (132)
| File | Exports | Purpose |
|---|---|---|
| `app/(auth)/forgot-password/page.tsx` | 1 | ─── Step Types ────────────────────────────────────────────────────────────── |
| `app/(auth)/layout.tsx` | 2 | Auth Layout |
| `app/(auth)/login/page.tsx` | 1 | — |
| `app/(auth)/reset-password/page.tsx` | 1 | Use relative URLs so requests go through our Next.js proxy routes |
| `app/(auth)/signup/page.tsx` | 1 | — |
| `app/api/admin/[...path]/route.ts` | 4 | Admin API proxy route. |
| `app/api/ai/[...path]/route.ts` | 4 | AI proxy route. |
| `app/api/ai/instances/route.ts` | 2 | /api/ai/instances — Variant instances endpoint |
| `app/api/analytics/[...path]/route.ts` | 2 | Analytics catch-all proxy route. |
| `app/api/analytics/route.ts` | 1 | Analytics base proxy route. |
| `app/api/api-keys/[...path]/route.ts` | 5 | API Keys proxy route. |
| `app/api/approvals/[...path]/route.ts` | 4 | Approvals proxy route. |
| `app/api/approvals/route.ts` | 2 | Approvals root proxy route. |
| `app/api/audit/[...path]/route.ts` | 2 | SHOBH Audit Trail API Proxy (Phase 9) |
| `app/api/auth/check-email/route.ts` | 1 | POST /api/auth/check-email |
| `app/api/auth/google/route.ts` | 1 | SHOBH Google OAuth API Route |
| `app/api/auth/login/route.ts` | 1 | SHOBH Login API Route |
| `app/api/auth/logout/route.ts` | 1 | — |
| `app/api/auth/me/route.ts` | 1 | GET /api/auth/me |
| `app/api/auth/me-proxy/route.ts` | 1 | SHOBH Auth Me Proxy |
| `app/api/auth/refresh/route.ts` | 1 | SHOBH Token Refresh API Route |
| `app/api/auth/register/route.ts` | 1 | SHOBH Register API Route |
| `app/api/auth/reset-password/route.ts` | 1 | POST /api/auth/reset-password |
| `app/api/auth/verify-email/route.ts` | 1 | GET /api/auth/verify-email |
| `app/api/auth/verify-otp/route.ts` | 1 | POST /api/auth/verify-otp |
| `app/api/billing/[...path]/route.ts` | 5 | Billing proxy route. |
| `app/api/billing/invoices/route.ts` | 1 | GET /api/billing/invoices |
| `app/api/billing/status/route.ts` | 1 | GET /api/billing/status |
| `app/api/book-demo/route.ts` | 1 | — |
| `app/api/builder-agent/[...path]/route.ts` | 2 | — |
| `app/api/channel-status/route.ts` | 1 | GET /api/channel-status |
| `app/api/chat/route.ts` | 1 | POST /api/chat — Jarvis AI Chat Endpoint |
| `app/api/client/[...path]/route.ts` | 5 | Client API proxy route. |
| `app/api/cron/keep-alive/route.ts` | 3 | Vercel Cron — Keep Render Backend Awake |
| `app/api/cross-channel/[...path]/route.ts` | 2 | SHOBH Cross-Channel API Proxy (Phase 8) |
| `app/api/dlq/[...path]/route.ts` | 4 | DLQ API proxy route (BC-018). |
| `app/api/escalations/route.ts` | 2 | Escalation API proxy route. |
| `app/api/fake-crm/[...path]/route.ts` | 3 | FakeCRM Proxy API Route |
| `app/api/flexpay/[planId]/[action]/route.ts` | 2 | — |
| `app/api/flexpay/create-plan/route.ts` | 2 | — |
| `app/api/flexpay/plan/[planId]/route.ts` | 3 | — |
| `app/api/flexpay/process-installments/route.ts` | 2 | FlexPay Process Installments API Endpoint |
| `app/api/flexpay/tokenize/route.ts` | 1 | Legacy frontend FlexPay tokenization was a simulation: it fabricated |
| `app/api/forgot-password/route.ts` | 1 | POST /api/forgot-password |
| `app/api/ghostwriter/[...path]/route.ts` | 4 | Ghostwriter API proxy route. |
| `app/api/health/route.ts` | 1 | Health-check proxy — forwards to the Render backend's /health endpoint. |
| `app/api/integration-cache/[...path]/route.ts` | 2 | SHOBH Integration Cache API Proxy (Phase 7) |
| `app/api/integrations/[...path]/route.ts` | 5 | SHOBH Integrations Actions API Proxy (catch-all) |
| `app/api/integrations/[id]/route.ts` | 3 | SHOBH Integration Instance API Proxy |
| `app/api/integrations/analyze/route.ts` | 1 | POST /api/integrations/analyze |
| `app/api/integrations/analyze/stored/route.ts` | 1 | GET /api/integrations/analyze/stored |
| `app/api/integrations/available/route.ts` | 1 | SHOBH Integrations Available API Proxy |
| `app/api/integrations/catalog/route.ts` | 1 | SHOBH Integration Catalog API Proxy |
| `app/api/integrations/custom/[...path]/route.ts` | 4 | SHOBH Custom Connector & OpenAPI Import API Proxy |
| `app/api/integrations/industry-change-impact/route.ts` | 1 | SHOBH Industry Change Impact API Proxy |
| `app/api/integrations/route.ts` | 2 | SHOBH Integrations API Proxy |
| `app/api/integrations/webhooks/[webhookId]/route.ts` | 1 | SHOBH Outbound Webhook Item API Proxy |
| `app/api/integrations/webhooks/[webhookId]/test/route.ts` | 1 | SHOBH Outbound Webhook Test API Proxy |
| `app/api/integrations/webhooks/route.ts` | 2 | SHOBH Outbound Webhooks API Proxy |
| `app/api/jarvis/[...path]/route.ts` | 4 | SHOBH Jarvis API — Next.js Catch-All Route Handler |
| `app/api/kb/[...path]/route.ts` | 3 | KB catch-all proxy — forwards /api/kb/* to backend /api/kb/* |
| `app/api/kb/connect/route.ts` | 1 | SHOBH Knowledge Base Connect API |
| `app/api/kb/create-text/route.ts` | 1 | POST /api/kb/create-text — Create a Knowledge Base article from plain text. |
| `app/api/kb/documents/[id]/retry/route.ts` | 1 | SHOBH Knowledge Base Document Retry API Proxy |
| `app/api/kb/documents/[id]/route.ts` | 1 | SHOBH Knowledge Base Document API Proxy |
| `app/api/kb/documents/route.ts` | 1 | SHOBH Knowledge Base Documents API Proxy |
| `app/api/kb/list/route.ts` | 1 | SHOBH Knowledge Base List API |
| `app/api/mfa/[...path]/route.ts` | 5 | SHOBH MFA Proxy Route |
| `app/api/onboarding/[...path]/route.ts` | 3 | SHOBH Onboarding API Proxy (Catch-All) |
| `app/api/onboarding/activate/route.ts` | 1 | SHOBH Onboarding Activate API |
| `app/api/onboarding/complete-step/route.ts` | 1 | SHOBH Onboarding Complete Step API |
| `app/api/onboarding/details/route.ts` | 1 | SHOBH Onboarding Details API (Step 1) |
| `app/api/onboarding/route.ts` | 2 | SHOBH Onboarding API Proxy |
| `app/api/onboarding/state/route.ts` | 2 | SHOBH Onboarding State API |
| `app/api/onboarding-build/[...path]/route.ts` | 2 | SHOBH Onboarding Build Proxy Route |
| `app/api/pipeline/[...path]/route.ts` | 5 | Jarvis Pipeline API proxy route. |
| `app/api/qa/[...path]/route.ts` | 1 | AI QA (Report Card) API proxy route. |
| `app/api/razorpay/create-order/route.ts` | 1 | SHOBH Create Razorpay Order API |
| `app/api/razorpay/verify-payment/route.ts` | 1 | SHOBH Verify Razorpay Payment API |
| `app/api/route.ts` | 1 | Health check endpoint for Docker / load balancer probes |
| `app/api/send-email/route.ts` | 1 | M-28 FIX: Sanitize user-supplied content before passing to Brevo API. |
| `app/api/send-sms/route.ts` | 2 | — |
| `app/api/shadow-mode/[...path]/route.ts` | 4 | Shadow Mode API proxy route. |
| `app/api/superglue/[...path]/route.ts` | 3 | SHOBH Superglue Systems Proxy Route |
| `app/api/system/health/route.ts` | 1 | System health proxy route. |
| `app/api/ticket-solve/route.ts` | 1 | — |
| `app/api/tickets/route.ts` | 1 | GET /api/tickets |
| `app/api/user/[...path]/route.ts` | 3 | SHOBH User API Proxy (Catch-All) |
| `app/api/v1/[...path]/route.ts` | 4 | V1 API proxy route. |
| `app/api/v1/presence/route.ts` | 2 | Stub /api/v1/presence endpoint. |
| `app/api/verification/send-otp/route.ts` | 1 | SHOBH Send OTP (business email verification) |
| `app/api/verification/verify-otp/route.ts` | 1 | SHOBH Verify OTP (business email verification) |
| `app/api/voice/[...path]/route.ts` | 4 | SHOBH Voice API — Next.js Catch-All Proxy Route |
| `app/api/webhooks/events/route.ts` | 1 | SHOBH Webhook Event Log API Proxy |
| `app/auth/layout.tsx` | 2 | — |
| `app/auth/mfa-setup/page.tsx` | 1 | ── Loading Fallback ────────────────────────────────────────────────── |
| `app/auth/mfa-verify/page.tsx` | 1 | — |
| `app/auth/verify-email/page.tsx` | 1 | Use relative URLs to hit our Next.js proxy routes |
| `app/dashboard/agents/new/page.tsx` | 1 | Create New Agent Page (/dashboard/agents/new) |
| `app/dashboard/agents/page.tsx` | 1 | — |
| `app/dashboard/agents/setup/page.tsx` | 1 | Agent Setup Page (/dashboard/agents/setup) |
| `app/dashboard/billing/page.tsx` | 1 | — |
| `app/dashboard/calls/page.tsx` | 1 | /dashboard/calls — REMOVED (redundant with ticket channel field) */ |
| `app/dashboard/channels/page.tsx` | 1 | /dashboard/channels — REMOVED (channel is captured at ticket creation time) */ |
| `app/dashboard/cost-breakdown/page.tsx` | 1 | /dashboard/cost-breakdown — REDIRECTED to /dashboard/billing |
| `app/dashboard/crm-dlq/page.tsx` | 1 | CRM DLQ Page (/dashboard/crm-dlq) — BC-018 |
| `app/dashboard/error.tsx` | 1 | — |
| `app/dashboard/escalations/page.tsx` | 2 | — |
| `app/dashboard/integrations/page.tsx` | 1 | /dashboard/integrations — one recommendations area and one provider catalogue. |
| `app/dashboard/jarvis/page.tsx` | 1 | Jarvis Dashboard Page (/dashboard/jarvis) |
| `app/dashboard/knowledge/page.tsx` | 1 | — |
| `app/dashboard/layout.tsx` | 2 | — |
| `app/dashboard/loading.tsx` | 1 | — |
| `app/dashboard/monitoring/page.tsx` | 1 | /dashboard/monitoring — REMOVED (no real backend, waste of LLM tokens) */ |
| `app/dashboard/page.tsx` | 1 | /dashboard — REDIRECTED to /dashboard/tickets |
| `app/dashboard/qa/page.tsx` | 1 | AI Quality — The Report Card (/dashboard/qa) |
| `app/dashboard/settings/page.tsx` | 1 | — |
| `app/dashboard/shadow-mode/page.tsx` | 1 | Shadow Mode Dashboard Page (/dashboard/shadow-mode) |
| `app/dashboard/tickets/page.tsx` | 1 | — |
| `app/dashboard/variants/page.tsx` | 1 | /dashboard/variants — REDIRECTED to /dashboard/tickets (combined) */ |
| `app/error.tsx` | 1 | Root Error Boundary |
| `app/jarvis/page.tsx` | 1 | Jarvis Chat Page |
| `app/layout.tsx` | 3 | Archivo — site-wide default typeface (modern grotesque, variable weight). |
| `app/models/page.tsx` | 1 | — |
| `app/not-found.tsx` | 1 | — |
| `app/onboarding/page.tsx` | 1 | SHOBH Onboarding Page — /onboarding |
| `app/page.tsx` | 1 | — |
| `app/pricing/page.tsx` | 1 | — |
| `app/profile/page.tsx` | 1 | SHOBH Profile Page |
| `app/roi-calculator/page.tsx` | 0 | Re-export the clean ROI calculator component |
| `app/test-razorpay/page.tsx` | 1 | — |
| `app/welcome/details/page.tsx` | 1 | /welcome/details — DELETED. Redirects to /onboarding */ |

## COMPONENTS (173)
| File | Exports | Purpose |
|---|---|---|
| `components/AccessibilityAnnouncer.tsx` | 2 | SHOBH AccessibilityAnnouncer |
| `components/AgentPresenceBadge.tsx` | 1 | — |
| `components/ClientToaster.tsx` | 1 | — |
| `components/CollisionBanner.tsx` | 1 | Use primitive selectors to avoid infinite loop with useSyncExternalStore |
| `components/ConnectionStatus.tsx` | 1 | SHOBH ConnectionStatus |
| `components/DashboardSkeleton.tsx` | 4 | SHOBH DashboardSkeleton |
| `components/DemoBanner.tsx` | 1 | — |
| `components/ErrorBoundary.tsx` | 1 | — |
| `components/InteractiveBackground.tsx` | 1 | SHOBH Interactive Background |
| `components/LockedFeature.tsx` | 3 | PARWA LockedFeature Component |
| `components/OfflineBanner.tsx` | 1 | SHOBH OfflineBanner |
| `components/SkipLink.tsx` | 1 | SHOBH SkipLink Component |
| `components/TypingIndicator.tsx` | 1 | Use primitive selectors to avoid infinite loop with useSyncExternalStore |
| `components/auth/LoginForm.tsx` | 1 | — |
| `components/auth/SignupForm.tsx` | 2 | — |
| `components/auth/SocialLogin.tsx` | 1 | — |
| `components/auth/index.ts` | 1 | Auth Components Index |
| `components/chat/ChatWidget.tsx` | 1 | — |
| `components/common/UserMenu.tsx` | 1 | SHOBH UserMenu Component |
| `components/dashboard/ActiveCallCard.tsx` | 1 | SHOBH ActiveCallCard |
| `components/dashboard/AgentPerformanceTable.tsx` | 1 | — |
| `components/dashboard/CallDetailPanel.tsx` | 1 | SHOBH CallDetailPanel |
| `components/dashboard/CallHistoryRow.tsx` | 1 | SHOBH CallHistoryRow |
| `components/dashboard/CategoryChart.tsx` | 1 | — |
| `components/dashboard/ChannelCard.tsx` | 1 | — |
| `components/dashboard/DashboardHeader.tsx` | 1 | ── Props ───────────────────────────────────────────────────────────── |
| `components/dashboard/DashboardLayout.tsx` | 1 | SHOBH DashboardLayout |
| `components/dashboard/DashboardSidebar.tsx` | 1 | ── Navigation Items ────────────────────────────────────────────────── |
| `components/dashboard/DateRangeSelector.tsx` | 1 | ── Preset Ranges ───────────────────────────────────────────────────── |
| `components/dashboard/KPICard.tsx` | 1 | ── KPI Card Types ──────────────────────────────────────────────────── |
| `components/dashboard/MakeCallDialog.tsx` | 1 | SHOBH MakeCallDialog |
| `components/dashboard/ResponseTimeChart.tsx` | 1 | — |
| `components/dashboard/SLAChart.tsx` | 1 | — |
| `components/dashboard/SystemHealthMonitor.tsx` | 1 | SHOBH SystemHealthMonitor |
| `components/dashboard/TrendChart.tsx` | 1 | — |
| `components/dashboard/TrialBanner.tsx` | 1 | SHOBH TrialBanner |
| `components/dashboard/VoiceConfigCard.tsx` | 1 | SHOBH VoiceConfigCard |
| `components/dashboard/WelcomeCard.tsx` | 1 | SHOBH WelcomeCard |
| `components/dashboard/index.ts` | 0 | — |
| `components/demo/BookDemoModal.tsx` | 1 | — |
| `components/flexpay/FlexPayDashboard.tsx` | 2 | FlexPay Dashboard Component — Production-Ready Payment Progress UI |
| `components/flexpay/index.ts` | 0 | FlexPay Components — Export Index |
| `components/ghostwriter/GhostwriterDraftsCard.tsx` | 1 | GhostwriterDraftsCard — the self-extending loop's human gate. |
| `components/integrations/CRMAnalyzerCard.tsx` | 1 | CRMAnalyzerCard — Smart Integration Recommendations |
| `components/integrations/IntegrationRequirementsChecklist.tsx` | 1 | — |
| `components/integrations/StoredAnalysisCard.tsx` | 1 | StoredAnalysisCard — Shows CRM analysis results from onboarding in Dashboard |
| `components/integrations/SuperglueIntegrationsSection.tsx` | 1 | SuperglueIntegrationsSection — replaces the removed NangoConnectButton. |
| `components/jarvis/ActionTicketCard.tsx` | 1 | SHOBH ActionTicketCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/ApiKeyInputCard.tsx` | 4 | SHOBH ApiKeyInputCard (Integration Setup) |
| `components/jarvis/BillSummary.tsx` | 1 | BillSummary Component |
| `components/jarvis/BillSummaryCard.tsx` | 1 | SHOBH BillSummaryCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/ChatErrorBoundary.tsx` | 1 | SHOBH ChatErrorBoundary (Week 6 — Day 3 — Gap Fix 6) |
| `components/jarvis/ChatHeader.tsx` | 1 | SHOBH ChatHeader Component |
| `components/jarvis/ChatInput.tsx` | 1 | SHOBH ChatInput Component (Week 6 — Day 3 Phase 5) |
| `components/jarvis/ChatMessage.tsx` | 1 | SHOBH ChatMessage Component (Week 6 — Day 3 Phase 5, Updated Day 4 Phase 6) |
| `components/jarvis/ChatWindow.tsx` | 1 | SHOBH ChatWindow Component (Week 6 — Day 3 Phase 5) |
| `components/jarvis/ConnectionErrorCard.tsx` | 2 | SHOBH ConnectionErrorCard (Integration Setup) |
| `components/jarvis/ConnectionStatusCard.tsx` | 2 | SHOBH ConnectionStatusCard (Integration Setup) |
| `components/jarvis/DemoCallCard.tsx` | 1 | SHOBH DemoCallCard (Week 6 — Day 4 Phase 6, Gap Fixed) |
| `components/jarvis/DemoPackCTA.tsx` | 1 | SHOBH DemoPackCTA (Week 6 — Day 4 Phase 6) |
| `components/jarvis/ErrorBanner.tsx` | 1 | SHOBH ErrorBanner Component (Week 6 — Day 3 Phase 5) |
| `components/jarvis/HandoffCard.tsx` | 1 | SHOBH HandoffCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/IndustrySuggestionCard.tsx` | 3 | SHOBH IndustrySuggestionCard (Integration Setup) |
| `components/jarvis/IntegrationSummaryCard.tsx` | 4 | SHOBH IntegrationSummaryCard (Integration Setup) |
| `components/jarvis/JarvisChat.tsx` | 1 | SHOBH JarvisChat — Main Container Component (Week 6 — Day 3 Phase 5) |
| `components/jarvis/LimitReachedCard.tsx` | 1 | SHOBH LimitReachedCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/MessageCounter.tsx` | 1 | SHOBH MessageCounter (Week 6 — Day 4 Phase 6) |
| `components/jarvis/OtpVerificationCard.tsx` | 1 | SHOBH OtpVerificationCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/PackExpiredCard.tsx` | 1 | SHOBH PackExpiredCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/PaymentCard.tsx` | 1 | SHOBH PaymentCard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/PipelineInsightCard.tsx` | 1 | SHOBH PipelineInsightCard (Week 8-11 Integration) |
| `components/jarvis/PostCallSummaryCard.tsx` | 1 | SHOBH PostCallSummaryCard (Week 6 — Day 4 Phase 6, Gap Fixed) |
| `components/jarvis/ProviderSelectorCard.tsx` | 3 | SHOBH ProviderSelectorCard (Integration Setup) |
| `components/jarvis/RechargeCTACard.tsx` | 1 | SHOBH RechargeCTACard (Week 6 — Day 4 Phase 6) |
| `components/jarvis/TypingIndicator.tsx` | 1 | SHOBH TypingIndicator Component (Week 6 — Day 3 Phase 5) |
| `components/jarvis/index.ts` | 6 | SHOBH Jarvis Component Barrel Export (Week 6 — Day 3 Phase 5, Updated Day 4 Phase 6) |
| `components/jarvis-cc/AlertCard.tsx` | 2 | AlertCard — Displays a single proactive alert with severity styling and action buttons |
| `components/jarvis-cc/CCChatInput.tsx` | 2 | CCChatInput — Input component for Jarvis CC chat |
| `components/jarvis-cc/CCChatMessage.tsx` | 2 | CCChatMessage — Message bubble for Jarvis CC chat |
| `components/jarvis-cc/JarvisAwarenessFeed.tsx` | 2 | JarvisAwarenessFeed — Real-time feed of proactive alerts |
| `components/jarvis-cc/JarvisAwarenessOverview.tsx` | 2 | JarvisAwarenessOverview — Dashboard overview of awareness state |
| `components/jarvis-cc/JarvisCCChat.tsx` | 2 | JarvisCCChat — Main chat container for Jarvis Customer Care |
| `components/jarvis-cc/JarvisCommandPalette.tsx` | 2 | JarvisCommandPalette — Cmd+K style command palette |
| `components/jarvis-cc/JarvisQuickActions.tsx` | 2 | JarvisQuickActions — Quick action buttons for common Jarvis operations |
| `components/jarvis-cc/MetricCard.tsx` | 2 | MetricCard — Reusable metric display card for Jarvis CC Dashboard |
| `components/jarvis-cc/VariantInstanceCard.tsx` | 3 | VariantInstanceCard — Displays variant instance status with real-time metrics |
| `components/jarvis-cc/index.ts` | 0 | Jarvis CC Barrel Export (Phase 5) |
| `components/knowledge/CrmHistoryBackfillCard.tsx` | 1 | Phase 2 — "Learn from CRM history" card (Knowledge page). |
| `components/landing/DogfoodingBanner.tsx` | 1 | DogfoodingBanner Component |
| `components/landing/FeatureCarousel.tsx` | 1 | — |
| `components/landing/Footer.tsx` | 1 | Footer - Dark premium footer with orange accents |
| `components/landing/HeroSection.tsx` | 1 | HeroSection - Dark premium theme with orange animated background |
| `components/landing/HowItWorks.tsx` | 1 | HowItWorks - Dark premium orange theme |
| `components/landing/JarvisDemo.tsx` | 1 | JarvisDemo - Premium orange animated background |
| `components/landing/NavigationBar.tsx` | 1 | NavigationBar Component |
| `components/landing/QaDashboardPreview.tsx` | 1 | — |
| `components/landing/TrustSection.tsx` | 1 | — |
| `components/landing/WhyChooseUs.tsx` | 1 | WhyChooseUs - Dark premium orange theme |
| `components/landing/index.ts` | 0 | — |
| `components/models/AntiArbitrageMatrix.tsx` | 1 | — |
| `components/notifications/NotificationBell.tsx` | 1 | SHOBH NotificationBell |
| `components/notifications/RealtimeToast.tsx` | 1 | SHOBH RealtimeToast |
| `components/notifications/UsageWarningModal.tsx` | 1 | SHOBH UsageWarningModal |
| `components/onboarding/AgentBuildingStep.tsx` | 1 | Agent Building Step (Onboarding Step 4) |
| `components/onboarding/CustomIntegrationForm.tsx` | 1 | — |
| `components/onboarding/DetailsVerificationStep.tsx` | 1 | — |
| `components/onboarding/FirstVictory.tsx` | 1 | — |
| `components/onboarding/IndustryVariantStep.tsx` | 4 | — |
| `components/onboarding/IntegrationStep.tsx` | 2 | IntegrationStep — the single customer-facing provider catalogue. |
| `components/onboarding/KnowledgeUpload.tsx` | 1 | — |
| `components/onboarding/OnboardingWizard.tsx` | 1 | — |
| `components/onboarding/ProgressIndicator.tsx` | 1 | — |
| `components/onboarding/SuperglueOnboardingFlow.tsx` | 1 | SuperglueOnboardingFlow — progressive integration flow. |
| `components/pages/ROICalculatorPage.tsx` | 1 | — |
| `components/pricing/IndustrySelector.tsx` | 5 | — |
| `components/pricing/QuantitySelector.tsx` | 2 | — |
| `components/pricing/TotalSummary.tsx` | 3 | — |
| `components/pricing/VariantCard.tsx` | 3 | — |
| `components/pricing/index.ts` | 4 | — |
| `components/razorpay/RazorpayCheckout.tsx` | 2 | — |
| `components/shadow-mode/ComparisonTable.tsx` | 2 | ComparisonTable — Table showing live vs shadow comparison results |
| `components/shadow-mode/EnableShadowModeDialog.tsx` | 2 | EnableShadowModeDialog — Modal dialog for enabling shadow mode |
| `components/shadow-mode/ShadowModeMetricsGrid.tsx` | 2 | ShadowModeMetricsGrid — Key metrics for shadow mode performance |
| `components/shadow-mode/ShadowModeStatusCard.tsx` | 2 | ShadowModeStatusCard — Large status indicator for shadow mode state |
| `components/shadow-mode/index.ts` | 0 | Shadow Mode Components — Barrel Export |
| `components/ui/accordion.tsx` | 0 | — |
| `components/ui/alert-dialog.tsx` | 0 | — |
| `components/ui/alert.tsx` | 0 | — |
| `components/ui/aspect-ratio.tsx` | 0 | — |
| `components/ui/avatar.tsx` | 0 | — |
| `components/ui/badge.tsx` | 0 | — |
| `components/ui/breadcrumb.tsx` | 0 | — |
| `components/ui/button.tsx` | 0 | — |
| `components/ui/calendar.tsx` | 0 | — |
| `components/ui/card.tsx` | 0 | — |
| `components/ui/carousel.tsx` | 0 | — |
| `components/ui/chart.tsx` | 1 | Format: { THEME_NAME: CSS_SELECTOR } |
| `components/ui/checkbox.tsx` | 0 | — |
| `components/ui/collapsible.tsx` | 0 | — |
| `components/ui/command.tsx` | 0 | — |
| `components/ui/context-menu.tsx` | 0 | — |
| `components/ui/dialog.tsx` | 0 | — |
| `components/ui/drawer.tsx` | 0 | — |
| `components/ui/dropdown-menu.tsx` | 0 | — |
| `components/ui/form.tsx` | 0 | — |
| `components/ui/hover-card.tsx` | 0 | — |
| `components/ui/input-otp.tsx` | 0 | — |
| `components/ui/input.tsx` | 0 | — |
| `components/ui/label.tsx` | 0 | — |
| `components/ui/menubar.tsx` | 0 | — |
| `components/ui/navigation-menu.tsx` | 0 | — |
| `components/ui/pagination.tsx` | 0 | — |
| `components/ui/popover.tsx` | 0 | — |
| `components/ui/progress.tsx` | 0 | — |
| `components/ui/radio-group.tsx` | 0 | — |
| `components/ui/resizable.tsx` | 0 | — |
| `components/ui/scroll-area.tsx` | 0 | — |
| `components/ui/select.tsx` | 0 | — |
| `components/ui/separator.tsx` | 0 | — |
| `components/ui/sheet.tsx` | 0 | — |
| `components/ui/sidebar.tsx` | 0 | — |
| `components/ui/skeleton.tsx` | 0 | — |
| `components/ui/slider.tsx` | 0 | — |
| `components/ui/sonner.tsx` | 0 | — |
| `components/ui/switch.tsx` | 0 | — |
| `components/ui/table.tsx` | 0 | — |
| `components/ui/tabs.tsx` | 0 | — |
| `components/ui/textarea.tsx` | 0 | — |
| `components/ui/toast.tsx` | 0 | — |
| `components/ui/toaster.tsx` | 1 | — |
| `components/ui/toggle-group.tsx` | 0 | — |
| `components/ui/toggle.tsx` | 0 | — |
| `components/ui/tooltip.tsx` | 0 | — |

## LIB (51)
| File | Exports | Purpose |
|---|---|---|
| `lib/agents-store.ts` | 10 | SHOBH Agents Store |
| `lib/ai-pipeline.ts` | 30 | SHOBH AI Pipeline — Week 8-11 Pipeline Integration |
| `lib/analytics-api.ts` | 1 | SHOBH Analytics API |
| `lib/api-auth.ts` | 1 | Resolve the account identity only from a cryptographically verified access |
| `lib/api.ts` | 11 | SHOBH API Client |
| `lib/approval-store.ts` | 10 | SHOBH Approval Store |
| `lib/auth-cookies.ts` | 3 | SHOBH — HTTP-only Cookie Helpers |
| `lib/auth.ts` | 3 | SHOBH Dashboard — JWT Auth Verification (C-01 Fix + Week 6 RS256) |
| `lib/authenticated-user.ts` | 3 | Read an access token from the standard bearer header or httpOnly cookie. */ |
| `lib/backend-proxy.ts` | 1 | SHOBH — Backend Proxy Helper |
| `lib/backend-url.ts` | 1 | SHOBH — Backend URL Helper |
| `lib/billing-store.ts` | 5 | SHOBH Billing Store |
| `lib/call-store.ts` | 4 | SHOBH Voice Call Store (Zustand) |
| `lib/channels-api.ts` | 8 | SHOBH Channels API Client |
| `lib/collision-store.ts` | 3 | SHOBH Collision Detection Store |
| `lib/csrf-origin.ts` | 1 | Validate browser origin metadata for cookie-authenticated state changes. |
| `lib/db.ts` | 1 | — |
| `lib/dlq-api.ts` | 10 | SHOBH DLQ API Client (BC-018) |
| `lib/email-brevo.ts` | 4 | SHOBH Email Service - Brevo (SendinBlue) Integration |
| `lib/email.ts` | 1 | SHOBH Email Service — Backend Proxy |
| `lib/escalation-store.ts` | 17 | ── Types ──────────────────────────────────────────────────────────── |
| `lib/flexpay/core.ts` | 28 | FlexPay Core Algorithm — Smart Payment Splitting Calculator |
| `lib/flexpay/razorpay-integration.ts` | 16 | FlexPay Razorpay Integration — Tokenization & Recurring Charges |
| `lib/flexpay/scheduler.ts` | 23 | FlexPay Scheduler — Daily Payment Processing System |
| `lib/flexpay/setup.ts` | 3 | FlexPay Setup — Initialize with Razorpay Integration |
| `lib/ghostwriter-api.ts` | 7 | SHOBH Ghostwriter API Client |
| `lib/integration-catalog.ts` | 14 | SHOBH Unified Integration Catalog |
| `lib/jarvis/legacy-guest-guard.ts` | 1 | The legacy marketing/guest Jarvis API stores sessions in process memory. |
| `lib/jarvis-ai-engine.ts` | 1 | PARWA Jarvis AI Engine — Knowledge-Based Conversational Intelligence |
| `lib/jarvis-cc-api.ts` | 7 | SHOBH Jarvis CC API Client (Phase 5) |
| `lib/jarvis-pipeline-api.ts` | 30 | SHOBH Jarvis Pipeline API Client |
| `lib/jwt.ts` | 6 | SHOBH — JWT Utility (Edge-compatible using jose) |
| `lib/local-auth.ts` | 7 | SHOBH — Local Auth Fallback (sandbox / dev resilience) |
| `lib/mfa-store.ts` | 3 | SHOBH MFA Store — Zustand state for Multi-Factor Authentication |
| `lib/notification-store.ts` | 9 | SHOBH Notification Store |
| `lib/notifications.ts` | 3 | SHOBH Notification Service |
| `lib/presence-store.ts` | 3 | SHOBH Presence Store — Agent Online/Offline Presence |
| `lib/pricing-config.ts` | 21 | PARWA Pricing Configuration — Frontend Single Source of Truth |
| `lib/qa-api.ts` | 4 | SHOBH AI QA API Client — The Report Card |
| `lib/safe-redirect.ts` | 2 | Client-safe redirect validation. |
| `lib/shadow-mode-api.ts` | 1 | SHOBH Shadow Mode API Client |
| `lib/sms.ts` | 5 | SHOBH SMS Service — Backend Proxy |
| `lib/socket-client.ts` | 4 | SHOBH Socket.io Client Manager |
| `lib/store.ts` | 4 | — |
| `lib/supabase-db.ts` | 24 | SHOBH Database Utility - Supabase Direct |
| `lib/system-health-store.ts` | 12 | SHOBH System Health Store |
| `lib/ticket-store.ts` | 28 | ── Types ──────────────────────────────────────────────────────────── |
| `lib/typing-store.ts` | 2 | SHOBH Typing Indicator Store |
| `lib/utils.ts` | 7 | Merge class names with Tailwind CSS classes. |
| `lib/variant-store.ts` | 9 | PARWA Variant Store |
| `lib/voice-api.ts` | 1 | SHOBH Voice API Client |

## HOOKS (16)
| File | Exports | Purpose |
|---|---|---|
| `hooks/use-mobile.ts` | 1 | — |
| `hooks/use-toast.ts` | 1 | Inspired by react-hot-toast library |
| `hooks/useAuth.ts` | 0 | SHOBH useAuth Hook |
| `hooks/useFocusTrap.ts` | 1 | SHOBH useFocusTrap Hook |
| `hooks/useGhostwriterDrafts.ts` | 2 | useGhostwriterDrafts — React hook for Ghostwriter draft management |
| `hooks/useJarvisCC.ts` | 10 | SHOBH Jarvis CC Hooks (Phase 5) |
| `hooks/useJarvisChat.ts` | 1 | SHOBH useJarvisChat Hook (Week 6 — Day 2 Phase 4) |
| `hooks/useJarvisPipeline.ts` | 13 | SHOBH Jarvis Pipeline Hooks |
| `hooks/useKeyboardShortcut.ts` | 3 | SHOBH useKeyboardShortcut Hook |
| `hooks/useNetworkStatus.ts` | 2 | SHOBH useNetworkStatus Hook |
| `hooks/usePollingFallback.ts` | 1 | SHOBH Polling Fallback Hook |
| `hooks/useRealtimeEvents.ts` | 1 | SHOBH useRealtimeEvents Hook |
| `hooks/useRetryWithBackoff.ts` | 3 | SHOBH useRetryWithBackoff Hook |
| `hooks/useShadowMode.ts` | 2 | useShadowMode — React hook for Shadow Mode state management |
| `hooks/useSocket.ts` | 2 | SHOBH useSocket Hook |
| `hooks/useVariant.ts` | 2 | SHOBH useVariant Hook |

## CONTEXTS (1)
| File | Exports | Purpose |
|---|---|---|
| `contexts/AuthContext.tsx` | 2 | — |

## PROVIDERS (1)
| File | Exports | Purpose |
|---|---|---|
| `providers/SocketProvider.tsx` | 3 | SHOBH Socket Provider |

## TYPES (9)
| File | Exports | Purpose |
|---|---|---|
| `types/analytics.ts` | 19 | SHOBH Analytics Types |
| `types/auth.ts` | 15 | SHOBH Auth Types |
| `types/globals.d.ts` | 0 | CSS module declarations for TypeScript |
| `types/jarvis-cc.ts` | 44 | SHOBH Jarvis Customer Care Types (Phase 5 — Jarvis CC Dashboard) |
| `types/jarvis.ts` | 49 | SHOBH Jarvis Types (Week 6 — Day 2 Phase 4) |
| `types/onboarding-jarvis.ts` | 17 | SHOBH Onboarding Jarvis — Type Definitions |
| `types/onboarding.ts` | 21 | SHOBH Onboarding Types |
| `types/shadow-mode.ts` | 12 | SHOBH Shadow Mode Types |
| `types/voice.ts` | 20 | SHOBH Voice Channel Types |

## MIDDLEWARE (1)
| File | Exports | Purpose |
|---|---|---|
| `middleware.ts` | 2 | SHOBH — Next.js Middleware (SIMPLIFIED) |
