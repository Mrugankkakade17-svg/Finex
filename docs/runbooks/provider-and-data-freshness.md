# Runbook: provider outage, quota, and data freshness

## Purpose

Use this runbook when market quotes or AI responses become stale, unavailable,
slow, rate-limited, or unexpected.

## Immediate safety checks

1. Confirm the environment (`local`, `uat`, or `production`) and feature flags.
2. Read provider flags from the authenticated operations endpoint. For a local
   API, use its configured origin; for another environment, use that
   environment's approved API origin. Populate `$operatorToken` from the
   approved secret manager without printing or saving it:

```powershell
$api = 'http://127.0.0.1:8000'
$headers = @{ Authorization = "Bearer $operatorToken" }
$flags = Invoke-RestMethod -Method Get -Uri "$api/api/v1/ops/flags" -Headers $headers
$flags.data |
  Where-Object { $_.flag_key -like 'FEATURE_PROVIDER_*' } |
  Format-Table flag_key, enabled, safe_fallback
```

Use loopback HTTP only for local testing. For UAT or production, set `$api` to
the approved **HTTPS** origin; never send a bearer token to a remote HTTP
endpoint.

The expected result is HTTP 200 with the current persisted flag rows. A 401/403
is an authentication/authorization issue; do not bypass it. A flag being
enabled reports configuration only, not provider reachability, model
availability, or quota.

3. For a local run, start the API from the repository root in a console you can
   monitor:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-backend.ps1 `
  -EnableLocalApplication -Reload
```

`-ExecutionPolicy Bypass` applies to this child process only; it does not change
the machine or user policy. Inspect that process's standard output/error
console. In deployed environments use the deployment's approved stdout/stderr
log viewer; this repository does not configure a central log service or a
portable remote-log command. Search for the sanitized messages
`Cloudflare hosted provider failed` and `Executing safe deterministic fallback`.
The first indicates a failed Cloudflare attempt; the second indicates the
deterministic stage ran. Startup model names and enabled flags are not health
checks.

4. The repository has no API endpoint exposing per-request successful provider
   identity. Do not infer Cloudflare success from `/api/v1/ops/flags` or
   `/api/v1/ops/observability`; the latter currently reports placeholder
   dependency states/latencies. A successful generic AI response alone also
   does not prove which provider answered. When a supported model is configured,
   verify one synthetic request against the provider account's own usage or
   request records as well as the application fallback logs.

5. The configured Cloudflare model
   `@cf/google/gemma-3-12b-it` was reported unavailable by the official model
   catalog on 2026-12-02. Do not use it as an assumed fallback. If an
   environment has this stage enabled, an authorized administrator can
   disable it with the audited admin-only flag endpoint:

```powershell
Invoke-RestMethod -Method Post `
  -Uri "$api/api/v1/ops/flags/FEATURE_PROVIDER_CLOUDFLARE/toggle?enabled=false" `
  -Headers $headers
```

Read `/api/v1/ops/flags` again and confirm `FEATURE_PROVIDER_CLOUDFLARE`
reports `enabled = false`. The toggle is persistent and shared; use only under
the environment's change procedure. A non-admin receives 403. Re-enable only
after a separately reviewed runtime change selects a model listed as available
and a bounded provider-specific smoke test has verified it. This docs-only
change does not change model defaults or runtime flags.

6. Do not paste secrets, tokens, user prompts, or financial payloads into
   tickets or logs.
7. Mark or remove fixture values from any end-user workflow until suitability
   is confirmed.
8. Stop retry storms. Do not repeatedly restart or hammer a provider.

## LLM provider runbook

### Ollama is unavailable

Configured order: Ollama -> Gemini -> Groq -> Cloudflare -> deterministic.
Stages may be skipped by their flags/settings. This is not a guarantee that
each vendor/model is currently available. In particular, the Cloudflare model
currently configured in this repository is not available in the catalog; do
not rely on that stage until a separately reviewed runtime update is verified.

1. Verify Ollama health locally:

```powershell
Invoke-WebRequest http://127.0.0.1:11434/api/tags
```

2. Confirm `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, and `LLM_TIMEOUT_SECONDS`.
3. Check process logs for connection or timeout errors.
4. Watch the API process console for sanitized cascade failure messages and
   `Executing safe deterministic fallback`. This proves a fallback was attempted,
   not that a hosted provider succeeded.
5. If hosted fallback is not configured or is disabled, the deterministic
   provider should remain available, provided its feature flag is enabled.
6. Do not treat a deterministic fallback as verified external advice or current
   market information.

### Hosted provider returns 429, 404, or quota/model errors

1. Stop automatic provider retry loops.
2. Check the provider's linked official model and quota documentation in
   [provider limits and freshness](../market-data/provider-limits-and-freshness.md),
   then check the account console for the actual model, plan, and quota.
3. Verify the matching environment variable:
   `GEMINI_API_KEY`, `GROQ_API_KEY`, or `CLOUDFLARE_API_TOKEN`.
4. For Cloudflare 404/model-not-found, compare the configured model with the
   current [Workers AI model catalog](https://developers.cloudflare.com/workers-ai/models/).
   Do not assume a model listed on a pricing page is callable.
5. If the stage is unavailable, an authorized administrator may use the
   admin-only `/api/v1/ops/flags/{flag_key}/toggle?enabled=false` endpoint above.
   Do not remove credentials from or edit production configuration outside the
   approved change process.
6. Confirm the composite cascade proceeds to the next enabled stage or
   deterministic fallback.
7. Re-enable only after the model is listed as available, account quota and
   credentials are confirmed, a bounded provider-specific request succeeds,
   and the incident/change is recorded. Confirm vendor-side usage as the API
   response does not identify which provider succeeded.

### All providers are disabled

This is intentional fail-safe behavior. The provider may return an error rather
than produce a silent response.

1. Confirm `FEATURE_PROVIDER_DETERMINISTIC` is still enabled.
2. Review all provider feature flags.
3. Restore one provider at a time and verify through a bounded test request.

## Market-data runbook

### Quote appears stale or is `is_stale=True`

1. Record symbol, timestamp, application environment, and response/correlation ID.
2. Do not present it as a live or exchange-delayed quote.
3. Check whether the value came from a known fixture or a positive caller
   fallback. These are demo or stale values, not observed market trades.
4. Stop automated trading, alerts, or recommendations that rely on the value.
   FinEx paper simulation may continue only for clearly labeled demo scenarios.
5. Identify which quote path produced the response:
   - The rich `get_quote_with_freshness()` / paper-trading response includes
     `source`, `as_of`, `fetched_at`, `freshness`, `is_stale`, and `error`.
     YFinance fixture results report `DELAYED`; normal secondary fixture results
     report `CACHED`; the last-good cache reports `CACHED` within its cache TTL,
     then `STALE` until its stale-retention TTL expires.
   - Once the provider chain and cache are exhausted, the rich response reports
     `freshness=UNAVAILABLE`, `source=none`, `as_of=null`, `is_stale=true`, and
     an error. If the caller supplied a positive fallback price, `price` can
     still be positive. Treat `freshness`, `source`, and `error` as authoritative,
     never price presence by itself.
   - The compatibility `get_quote()` port drops `source`, `freshness`, and
     `error`. On the same exhausted-chain response, a positive fallback becomes
     a positive `MarketQuote` with `is_stale=true`; without a positive fallback
     the method raises `ProviderUnavailableException`. Consumers of this port
     cannot distinguish the original `UNAVAILABLE` enum from that stale
     fallback by inspecting price alone.
6. Do not silently convert either an unavailable response or a positive stale
   fallback into a current quote, zero price, or successful trading input.

### YFinance-named adapter is failing

The current repository adapter is synthetic. Failure modes are test simulations,
not evidence of Yahoo service status.

1. Check `fail_mode`, circuit-breaker state, and market-service chain logs.
2. The synthetic rate limiter is 30 requests per 60 seconds in the default
   `MarketService` chain.
3. The yfinance circuit breaker opens after 3 failures and uses a 30-second
   recovery timeout.
4. The secondary fixture circuit breaker opens after 5 failures and uses a
   15-second recovery timeout.
5. Do not describe the adapter as live Yahoo data or as a production integration.

### API receives excessive requests

The API limiter is process-local:

- General API: 1000 requests/client/60 seconds by default.
- Authentication: 100 requests/client/60 seconds by default.
- Health endpoints are exempt.

1. Verify `X-Forwarded-For` or client-address handling in the deployment.
2. Check that reverse proxies preserve expected client identity.
3. Tune only the named environment variables:
   `RATE_LIMIT_REQUESTS_PER_WINDOW`,
   `RATE_LIMIT_WINDOW_SECONDS`,
   `AUTH_RATE_LIMIT_REQUESTS_PER_WINDOW`, and
   `AUTH_RATE_LIMIT_WINDOW_SECONDS`.
4. Restarting or load-balancing processes changes the process-local counter.
   Use a shared limiter before relying on this threshold across replicas.

## Database and backup caution

Provider incidents must not trigger deletion or recreation of the application
database. Use the backup/restore runbook for a database-specific incident:

- [S8-MR02 backup and restore](s8-mr02-backup-restore.md)

Never remove a saved database while diagnosing a provider issue.

## Escalation checklist

Before escalation, collect:

- Task or release identifier
- UTC incident start and detection time
- Environment
- Correlation ID and sanitized log excerpt
- Provider name as configured
- HTTP or application error code
- Whether the result was fixture, stale, unavailable, or unknown
- Last known configuration change
- Time and result of recovery attempt

Do not collect or attach:

- API keys or bearer tokens
- Full database exports
- User financial payloads
- Raw provider secrets or private response content

## Recovery verification

For market data:

1. Use one bounded, authorized request to the same API operation used by the
   affected consumer (paper trading uses the rich freshness response).
2. Record `source`, `as_of`, `fetched_at`, `freshness`, `is_stale`, `error`, and
   whether a caller fallback was supplied.
3. Confirm a known fixture is labeled as fixture/cache data, not live data.
4. For a forced test outage, confirm the rich path reports `UNAVAILABLE` even
   when it retains a positive fallback `price`; confirm compatibility callers
   mark that fallback stale or raise `ProviderUnavailableException`.
5. Do not make live or trading decisions from this verification request.

For AI:

1. Only after selecting a currently supported model, checking the account's
   plan/quota, and enabling its feature flag through an authorized change,
   submit **one** synthetic generic message to `POST /api/v1/ai/chat` (never a
   user's prompt or financial data). Do not loop or automatically retry.
2. Confirm the response is well-formed and the service did not return a
   provider/model error. Check application console for sanitized stage failure
   and deterministic-fallback messages.
3. Confirm the provider account's own usage/request record changed as expected.
   FinEx does not expose a per-request successful provider name in its API, so
   the response alone is insufficient to certify a particular hosted stage.
4. Confirm no raw secret or personal/financial data appears in logs. Keep the
   deterministic fallback labeled as offline educational behavior, not an
   external provider response.
