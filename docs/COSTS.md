# Models and cost controls

Defaults were verified against [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) on 2026-11-27: `deepseek-flash` and `deepseek-v4-pro`. Both are configurable. [Native tool calling](https://api-docs.deepseek.com/guides/tool_calls/) uses the Chat Completions HTTP protocol. No OpenAI SDK/subscription is required.

Flash with thinking disabled is the default. Explicit Pro requests require `PAIS_ALLOW_PRO=true`. There is no silent escalation. All agents share one provider client and key.

Example prices use conservative peak cache-miss USD rates per million tokens: Flash $0.30 input / $1.20 output; Pro $1.32 / $3.96. Recheck before use. **Every USD amount is an estimate at configured rates**, even when token counts are provider-reported. It is not confirmed billing or an account balance. Cache hits, time-dependent pricing and provider adjustments can differ.

Before each call, the service reserves a conservative UTF-8-byte input bound plus the requested maximum output. This is intentionally stricter than typical tokenization. Application-wide serialized reservations check all users' UTC daily/monthly usage. Defaults are $1/day and $10/month. Clients can lower but cannot raise the server task budget.

Reported usage replaces reservations. Missing usage, cancellation, connection errors and truncated streams retain uncertain reservations because they may have been billed. A request definitely not sent due to a missing key has zero cost. There is no automatic provider-billing reconciliation yet; compare uncertain entries with the provider account before adjusting them.

Rate-limit responses use bounded exponential backoff. Ambiguous failed billable requests are not blindly retried. Cancellation closes the active stream. Structured output validation happens before findings or citations are stored. Context uses selected memories, bounded history and compressed completed tool exchanges. Discovery results have a short cache; action-bearing LLM responses are not cached.

Configure `PAIS_TASK_TOKEN_BUDGET`, input/output caps, maximum rounds, task timeout and spending caps. Exceeding a limit produces a persisted `budget_exhausted` result; retrieved sources are retained when available. Complex development may require a newly submitted continuation task after a bounded partial result.
