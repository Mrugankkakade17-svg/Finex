# Provider limits, data freshness, and known limitations

**Task:** S8-PA02

**Last reviewed:** 2026-12-02
**Scope:** Repository implementations and deployed configuration contracts.
External provider terms change; operators must revalidate plans and quotas before
production use.

## Executive position

FinEx is an educational and simulation-oriented application. It does not provide
live brokerage execution, verified real-money custody, or a guarantee that
market or model data is complete, timely, accurate, or suitable for investment
decisions.

No market-data provider is production-authorized merely because an adapter
exists. The mock and fixture adapters are deterministic demos. The yfinance
adapter is a simulated provider chain in this repository: it does not import
the yfinance package or make a Yahoo request.

## Provider and limit summary

| Provider or boundary | Repository behavior | Limits and fallback | Freshness |
| --- | --- | --- | --- |
| Mock market-data provider | Returns the local deterministic fixture map; unknown symbols use caller fallback or `100.0`. | No external quota. Demo-only. Caller fallback and `100.0` are stale; `100.0` is an arbitrary placeholder. | Known fixtures are marked non-stale, but the timestamp is generation time, not an observed market timestamp. |
| YFinanceMarketDataProvider | Simulates known quotes, timeout, unavailable, and rate-limit outcomes. It performs no network request. | Circuit breaker: opens after 3 failures and recovers after 30 seconds. Synthetic sliding-window limit: 30 requests/60 seconds. Falls back to the secondary fixture chain. | Always returns `is_stale=True`; no LIVE freshness is permitted. |
| Secondary fixture provider | Returns a deterministic fixture catalogue and may use a positive caller fallback. | Circuit breaker threshold is 5 failures with a 15-second recovery timeout. | Known fixtures are returned as non-stale demo snapshots only; fixture status must not be presented as live market truth. |
| MarketService cache | Maintains the last good quote for a symbol; defaults are 60 seconds for cache refresh and 300 seconds for stale retention. | Exhausted chain emits unavailable rather than silently inventing a live quote. | The compatibility `MarketQuote` port exposes only timestamp and `is_stale`; paper trading uses a richer response with source, freshness, timestamps, and error state (see below). |
| FinEx API gateway | Process-local sliding window. | 1000 requests/client/60 seconds by default; authentication routes 100 requests/client/60 seconds. Health endpoints are exempt. | Not market freshness; this only protects the application process. |
| Ollama | Local primary LLM stage using `OLLAMA_MODEL`, default `llama3.2:1b`. | Local hardware/model availability and configured `LLM_TIMEOUT_SECONDS` (default 10 seconds; 1–120 seconds). No hosted quota applies. | Generated response time only; model output is not a real-time financial source. |
| Gemini | Hosted stage configured as `gemini-3.8-flash`. | API key required. Project/model limits and retention depend on the current Google AI Studio project and account. | Generated response time only. |
| Groq | Hosted stage configured as `openai/gpt-oss-120b`. | API key required. Limits are organization/plan-specific and must be checked in the account console. | Generated response time only. |
| Cloudflare Workers AI | Code and environment defaults configure `@cf/google/gemma-3-12b-it`, but this is **not a verified working fallback**. | The current Cloudflare model catalog reports this configured model as unavailable (deprecated, removed, or not found); a pricing-table entry is not proof of availability. Do not rely on this stage until a supported model is selected in a separate runtime change and a bounded live smoke test passes. | Generated response time only. Current model availability is unverified; no operational availability is claimed. |
| Deterministic fallback | Offline final LLM fallback. | No external quota or network call. | Not a provider of market facts; it is a safe, bounded fallback for assistant behavior. |
| Databricks | Optional repository configuration for analytics/data workloads. | Production settings require explicit host, token, warehouse, catalog, and schema where enabled. | No freshness guarantee is documented until a feed and source timestamp are reviewed. |

### Current official model and quota references

Checked **2026-12-02**. Provider model catalogs, quotas, billing terms, and
account entitlements change; these links are verification sources, not fixed
FinEx guarantees.

- **Ollama:** [Llama 3.2 model page](https://ollama.com/library/llama3.2) and
  [local installed-models API](https://docs.ollama.com/api/tags). Availability
  and resource limits are specific to the operator's Ollama host.
- **Gemini:** [supported model catalog](https://ai.google.dev/gemini-api/docs/models)
  and [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits). The
  current configured model is listed as stable; quotas vary by model and
  project/tier. Use the project's AI Studio limits view for its actual values.
- **Groq:** [supported models](https://console.groq.com/docs/models) and
  [rate limits](https://console.groq.com/docs/rate-limits). The configured
  `openai/gpt-oss-120b` is listed as a production model, but live limits are
  organization/plan-specific; check the account's Limits page.
- **Cloudflare Workers AI:** [current model catalog](https://developers.cloudflare.com/workers-ai/models/),
  [rate limits](https://developers.cloudflare.com/workers-ai/platform/limits/),
  and [pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).
  On the review date, the catalog displayed “Model not available” for the
  configured `@cf/google/gemma-3-12b-it`; its model-specific URL returned 404.
  The pricing page still contains a row for that model, so treat availability
  as unresolved and the configured stage as **unverified**, not operational.
  Current general text-generation limits and free allocation are subject to
  model, account, billing plan, and Cloudflare's live terms.

## LLM fallback order

The composite provider attempts the following configured stages in order when
their code setting and operational feature flag permit:

1. Local Ollama.
2. Gemini.
3. Groq.
4. Cloudflare Workers AI (**configured but currently unverified; see above**).
5. Deterministic fallback.

This order describes code/configuration, not provider health or successful
availability. Having a feature flag enabled or credentials present does not
prove that a model exists, can be reached, or has quota. The current Cloudflare
model setting is not listed as available by the live model catalog. Do not
represent it as an operational fallback; a model change belongs in a separately
reviewed runtime configuration/code change followed by a bounded authenticated
smoke test. Feature flags can disable stages. If all stages are disabled, the
composite raises an error rather than returning a provider response. Set
secrets only through the approved environment/secret manager; never commit a
real key.

The repository-level LLM timeout is one shared per-request timeout for
Ollama and hosted adapters. It is not a provider plan limit and is not evidence
of upstream availability.

## Market-data freshness rules

The canonical `MarketQuote` contract carries:

- `symbol`
- `price`
- `change`
- `change_pct`
- `timestamp`
- `is_stale`

Operators must interpret `timestamp` according to the adapter:

- Mock fixture timestamp: generation time.
- YFinance fixture timestamp: generation time.
- Secondary fixture timestamp: generation time.
- Real provider timestamp: not available in the current canonical port. It must
  not be inferred until the contract is expanded to carry provider source,
  provider `as_of`, delay class, and currency.

The existing `is_stale=False` for a known mock or fixture quote means only that
the adapter selected a fixture value successfully. It must not be translated
to "live" or "delayed" in the UI or in investor-facing documentation.

### Rich response and compatibility port are not equivalent

`MarketService.get_quote_with_freshness()` returns the richer
`MarketQuoteResponse`: `price`, `currency`, `source`, `as_of`, `fetched_at`,
`freshness`, `is_stale`, and optional `error`. Paper trading uses this rich
response and records the `quote_freshness` value. Successful synthetic
yfinance results are `DELAYED` and stale; normal secondary fixture results are
`CACHED` (fixture data, not live data). A last-good cache entry is `CACHED`
inside the configured cache TTL and `STALE` after that TTL until stale
retention expires.

After every provider and last-good cache entry is exhausted, the rich response
is `UNAVAILABLE`, `source="none"`, `as_of=null`, `is_stale=true`, and carries
an error. Its `price` is normally null, **but can still contain a positive
caller-supplied fallback price**. Consumers must gate on `freshness`, `source`,
and `error`, never on a positive price alone.

The compatibility `MarketService.get_quote()` returns the smaller
`MarketQuote` port (`symbol`, `price`, `change`, `change_pct`, `timestamp`,
`is_stale`) and loses `source`, `freshness`, and `error`. When the richer
response is `UNAVAILABLE` but has a positive caller fallback, this method
converts it into a positive, stale `MarketQuote`; if no positive fallback is
provided, it raises `ProviderUnavailableException`. Therefore not every
consumer observes exhaustion as an `UNAVAILABLE` enum: compatibility callers
must treat `is_stale=True` as unusable live market data and preserve/report the
typed exception when no fallback exists.

Before a real feed is enabled:

1. Contractually select a provider and permitted use tier.
2. Document symbol coverage, exchange delays, update cadence, timezone, and
   vendor timestamp semantics.
3. Add provider source and source `as_of` fields to the market-data contract.
4. Add an explicit freshness state: `LIVE`, `DELAYED`, `CACHED`,
   `STALE`, or `UNAVAILABLE`.
5. Record attribution and redistribution requirements.
6. Configure upstream quotas and separate application rate limits.
7. Test unknown-symbol, timeout, 429/rate-limit, circuit-open, cache, and
   complete-outage behavior.

## Known limitations

- No verified Yahoo or other licensed real-time market feed is implemented.
- The yfinance-named classes are fixtures and do not establish Yahoo quotas,
  uptime, support, or data rights.
- Numerical limits for hosted LLM accounts are not repository guarantees and
  vary by vendor and account.
- API rate limiting is process-local. Restarting or horizontally scaling a
  process changes enforcement and is not a distributed upstream quota.
- The canonical quote contract lacks provider, currency, vendor timestamp,
  source license, and freshness status.
- Fixture fallback values can diverge significantly from current prices.
- The deterministic LLM fallback does not retrieve or verify current facts.
- The system is not a custody platform, broker, licensed adviser, or audit
  system for real transactions.

## Disclaimers

Market values, AI-generated text, projections, and saved scenarios are for
simulation and educational use. They must not be relied on as financial advice,
trade instructions, a real account statement, or a guarantee of investment
outcome.

Provider names in source code or configuration do not imply a provider
integration, endorsement, authorized commercial license, or permission to
redistribute underlying data. Review the provider's current terms for the
intended organization, geography, user count, and commercial use.

No real-money order or transfer is implied by a paper-trading or fixture
response. Operators must clearly label demo, cached, stale, unavailable, and
simulated results.

## Configuration references

- `backend/.env.example`
- `backend/app/config/settings.py`
- `backend/app/adapters/market_data_adapter.py`
- `backend/app/adapters/yfinance_adapter.py`
- `backend/app/services/market_service.py`
- `backend/app/adapters/llm/__init__.py`
- `backend/app/adapters/llm/composite_provider.py`
- `docs/market-data/providers.md`
