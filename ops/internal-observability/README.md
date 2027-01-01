# SHOBH private AI observability dashboard

This feature is application code only. It does not create infrastructure or deploy Langfuse.

## Routes

- Admin page: `/admin/ai-observability` (server-side owner guard; non-owner accounts receive a 404 before the dashboard UI renders)
- Private page access probe: `/api/admin/internal/ai-observability/access`
- Same-origin Next.js proxy: `/api/internal/ai-observability/overview`
- FastAPI endpoint (mounted under the platform-admin router): `/api/admin/internal/ai-observability/overview`

The route is intentionally not added to tenant dashboard navigation.

## Access control

The FastAPI endpoint requires:

1. A valid SHOBH session.
2. `is_platform_admin=True`.
3. The signed-in user's database ID to be present in the backend-only environment variable `SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID`.

Set that variable to the one owner account's user ID. It accepts one ID only. Keep it out of `NEXT_PUBLIC_*` variables. If it is unset, the endpoint fails closed and returns the current platform admin's own user ID to help configure the allowlist.

## Langfuse backend environment

Configure these only on the SHOBH backend:

- `LANGFUSE_BASE_URL`: base URL of the self-hosted Langfuse instance, without a trailing slash.
- `LANGFUSE_PUBLIC_KEY`: project public key used by the SHOBH pipeline SDK.
- `LANGFUSE_SECRET_KEY`: project secret key. Keep it backend-only.
- `LANGFUSE_PROJECT_ID`: Langfuse project ID used by the dashboard's read API.

The SHOBH support pipeline creates a root observation and child observations for each pipeline node. SmartRouter's synchronous and asynchronous LiteLLM calls create generation observations with provider, model, token usage and finish reason. Only static operation names, the non-identifying product variant, model/provider metadata, usage, outcome and error type are recorded. Tenant IDs, ticket IDs, customer prompt/response payloads and tool payloads are not captured or sent to Langfuse. The dashboard uses the Public API v2 for model cost and metadata-only recent observations. It does not request prompt or completion fields. Python SDK v5 requires self-hosted Langfuse v4.59.0 or newer.

## DeepEval results

Set `DEEPEVAL_RESULTS_FOLDER` to the directory where DeepEval writes `test_run_*.json` files. If unset, the backend checks `backend/evals/results`.

The dashboard reads summary counts from the latest report. It does not return test inputs, actual outputs, prompts, or credentials.

## Local/test setup

1. Deploy or run Langfuse separately on your chosen test infrastructure.
2. Configure the backend-only environment variables above.
3. Open `/admin/ai-observability` while signed in with the owner account.
4. Copy the owner User ID shown on first access and set it as the only value in `SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID`.
5. Run the DeepEval test suite with results saved to `DEEPEVAL_RESULTS_FOLDER`.

No Render services, databases, or other infrastructure are created by this feature.
