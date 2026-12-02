# Runbook: provider outage, quota, and data freshness

## Purpose

Use this runbook when market quotes or AI responses become stale, unavailable,
slow, rate-limited, or unexpected.

## Immediate safety checks

1. Confirm the environment (`local`, `uat`, or `production`) and feature flags.
2. Check application logs with correlation IDs. Do not paste secrets or API keys.
3. Confirm which provider was used. The final LLM provider appears in composite
   provider state; market quotes expose only symbol, timestamp, and
   `is_stale` in the current contract.
4. Mark or remove fixture values from any end-user workflow until suitability
   is confirmed.
5. Stop retry storms. Do not repeatedly restart or hammer a provider.

## LLM provider runbook

### Ollama is unavailable

Expected cascade: Ollama -> Gemini -> Groq -> Cloudflare -> deterministic.

1. Verify Ollama health locally:

```powershell
Invoke-WebRequest http://127.0.0.1:11434/api/tags
```

2. Confirm `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, and `LLM_TIMEOUT_SECONDS`.
3. Check process logs for connection or timeout errors.
4. If hosted fallback is not configured or is disabled, the deterministic
   provider should remain available.
5. Do not treat a deterministic fallback as verified external advice or current
   market information.

### Hosted provider returns 429 or quota errors

1. Stop automatic provider retry loops.
2. Check the provider account console and the configured account plan.
3. Verify the matching environment variable:
   `GEMINI_API_KEY`, `GROQ_API_KEY`, or `CLOUDFLARE_API_TOKEN`.
4. Disable the affected stage with its feature flag or remove credentials only
   through deployment configuration.
5. Confirm the composite cascade proceeds to the next enabled stage or
   deterministic fallback.
6. Re-enable only after the provider confirms quota and the incident is recorded.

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
5. If all providers are exhausted, surface `UNAVAILABLE`; do not silently return
   zero or an arbitrary price.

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

1. Trigger one bounded known-symbol request.
2. Confirm source and freshness labels distinguish demo or real data.
3. Confirm stale or unavailable values are never silently converted to live.
4. Confirm unknown-symbol behavior and rate-limit behavior.

For AI:

1. Trigger one bounded test prompt.
2. Confirm provider name and fallback reason are safe to log.
3. Confirm no raw secret or PII appears in logs.
4. Confirm deterministic fallback remains safe and bounded.
