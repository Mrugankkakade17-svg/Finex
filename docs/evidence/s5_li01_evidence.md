# S5-LI01 — Read-Only AI Context Service (Portfolio, Goals, Risk Summary)

## Executive Summary

- **Task / Issue:** S5-LI01 — GitHub Issue #77: `[Sprint 5] [S5-LI01] Read-only AI context service (portfolio, goals, risk summary)`
- **Assignee:** `mitali2701`
- **Secondary Reviewer:** `NilishaBhole`
- **Branch:** `feature/s5-li01` (branched cleanly from `origin/dev`)
- **Key Modules Created / Updated:**
  - `backend/app/services/ai_context_service.py` (authoritative read-only context aggregation service)
  - `backend/app/repositories/risk_repository.py` (owner-scoped latest-assessment read API)
  - `backend/tests/unit/test_ai_context_service.py` (unit, multi-tenant isolation, regression, and read-only verification suite — 62 tests)
  - `docs/evidence/s5_li01_evidence.md` (this delivery evidence report)
  - *(Note: Out-of-scope changes to `backend/app/services/goal_service.py` and `backend/tests/unit/test_goal_service_s3_li02.py` were cleanly reverted to `origin/dev` per reviewer instructions).*

---

## 1. Implementation Architecture

The read-only AI context service (`AIContextService`) aggregates authoritative user context across portfolio analytics (S3-PA01), goals and contributions (S3-LI02), and risk profiles to serve as the unified system-prompt context layer for the AI reasoning pipeline.

### Architectural Guarantees & Constraints:

1. **Strict Read-Only Invariant:**
   - Exposes **zero** write methods (no `create_*`, `update_*`, `delete_*`, `save_*`, `insert_*`, or mutation paths).
   - Under no circumstances does the service mutate database tables, holding records, goals, or user risk profiles.
   - Provably validated via runtime method reflection tests and dependency spy assertions.

2. **Strict Multi-Tenant Isolation:**
   - All queries and sub-service delegations are strictly scoped to the authenticated user ID (`Principal.user_id` or sanitized string).
   - `normalize_user_id` strictly validates input, rejecting unauthenticated, blank, empty, or whitespace-only identifiers with explicit `ValueError`.
   - Never trusts or extracts client-supplied IDs from unauthenticated prompt text.
   - Comprehensive cross-user isolation tests verify that distinct principals never observe or leak data from another tenant.

3. **Portfolio Context Assembly (`assemble_portfolio_context`):**
   - Integrates with `PortfolioService` to list user-owned portfolios and holdings.
   - Calculates aggregated financial metrics: `total_portfolio_value`, `total_cost`, `total_gain_loss`, `total_gain_loss_pct` rounded to two decimal places.
   - Extracts top holdings formatted as `PortfolioHoldingContext` with symbol, name, quantity, current value, weight percentage, asset class, and sector.
   - Assembles asset allocation and sector allocation breakdowns (`AllocationBreakdown`).
   - Reuses S3-PA01 deterministic `calculate_portfolio_analytics` to provide HHI concentration, value at risk (VaR), Sharpe ratio, and beta, gracefully flagging `INSUFFICIENT_DATA` with limitations when historical close prices are absent.
   - Returns `status="EMPTY"` when no portfolios exist and degrades gracefully to `status="UNAVAILABLE"` with explanatory notes on service failures.

4. **Goal Context Assembly (`assemble_goal_context`):**
   - Integrates with `GoalService` to list user-owned goals and owner-scoped contributions.
   - Calls `GoalService.calculate_goal_progress` to preserve exact S3-LI02 annuity-due beginning-of-month compounding math:
     $$r = \frac{\text{expected\_annual\_return\_pct}}{100 \times 12}$$
     $$\text{Positive-return: } M = \frac{(T - P_0 (1 + r)^N) \cdot r}{(1 + r)((1 + r)^N - 1)}$$
     $$\text{Zero-return: } M = \frac{T - P_0}{N}$$
   - Populates goal items with target amounts, current amounts, progress percentage, remaining amounts, surplus amounts, target dates, months remaining, overdue status, completion status, track status, required monthly contribution, and contribution gap.
   - Aggregates overall goal summary metrics: `total_target_amount`, `total_current_amount`, `overall_progress_pct`, `completed_goals_count`, `on_track_goals_count`.
   - Preserves authoritative `assumptions_statement` and `formula_summary` without re-inventing financial math.
   - Returns `status="EMPTY"` when no goals exist and degrades gracefully to `status="UNAVAILABLE"` on service errors.

5. **Risk Context Assembly (`assemble_risk_context`):**
   - Queries `RiskRepository` for the user's latest questionnaire assessment record.
   - Supports pluggable custom risk evaluation provider (`risk_provider`) for downstream AI scoring pipelines.
   - Falls back to `UserModel.risk_profile` if no active assessment is found (`status="ASSESSED"`).
   - Defaults safely to `has_assessment=False`, `risk_category=None`, `risk_score=None`, `status="NOT_ASSESSED"` when the user has not completed a risk assessment.
   - Enforces educational guardrails: never estimates or hallucinates missing risk scores.

6. **Root Context Aggregation (`assemble_ai_context`):**
   - Coordinates portfolio, goal, and risk assembly asynchronously.
   - Computes deterministic `overall_status`:
     - `"COMPLETE"` if the user has portfolios, goals, and an assessed risk profile.
     - `"EMPTY"` if the user has no financial records.
     - `"PARTIAL"` if some categories are present while others are missing.
   - Attaches UTC ISO timestamp (`as_of`) and standardized educational boundary disclaimer:
     > *"FinEx AI provides educational analysis and financial information based on deterministic portfolio analytics, annuity-due goal projections, and user risk profiling. Calculations and summaries do not constitute personalized investment advice, endorsements, or financial guarantees."*

---

## 2. Test Suite & Quality Gates

### Unit and Isolation Suite (`tests/unit/test_ai_context_service.py`):

The test suite contains 62 dedicated unit, security, and regression tests organized across 11 test classes:

1. `TestAIContextServiceMultiTenantIsolation`:
   - `test_user_isolation_between_distinct_principals`: Verifies that User A and User B receive strictly disjoint contexts with zero data leakage across JSON representations.
   - `test_rejection_of_unauthenticated_or_invalid_principal`: Verifies rejection of empty strings, whitespace, and non-Principal types.
2. `TestAIContextServiceReadOnlyInvariant`:
   - `test_no_write_or_mutation_methods_on_service`: Inspects all service methods and asserts no disallowed mutation prefixes exist.
   - `test_zero_underlying_mutations_during_context_assembly`: Spies on dependencies and asserts `create_*`, `update_*`, `delete_*`, `save_*` are never invoked.
   - `test_deterministic_idempotency_without_side_effects`: Asserts multiple consecutive reads with identical underlying state yield identical outputs.
3. `TestAIContextPortfolioAssembly`:
   - `test_single_portfolio_with_holdings_and_analytics`: Tests single-portfolio context assembly, holdings extraction, allocation breakdowns, and S3-PA01 analytics integration.
   - `test_multi_portfolio_aggregation`: Tests multi-portfolio summation and weighted return calculation.
   - `test_empty_portfolio_state`: Tests empty state defaults and notes.
   - `test_portfolio_service_unavailable_error_handling`: Tests graceful degradation on repository exception.
   - `test_portfolio_holdings_exception_fallback`: Gracefully handles `list_holdings` exception with empty holdings and `INSUFFICIENT_DATA`.
   - `test_portfolio_summary_exception_fallback`: Gracefully falls back to portfolio model fields when `get_portfolio_summary` fails.
   - `test_portfolio_zero_cost_and_negative_gain`: Zero cost portfolio avoids `ZeroDivisionError` and retains negative gain/loss.
4. `TestAIContextGoalAssembly`:
   - `test_goals_with_contributions_and_annuity_parity`: Tests goal context assembly with annuity-due calculations, milestones, track counts, and formula summaries.
   - `test_empty_goals_state`: Tests empty goals state.
   - `test_goal_service_error_handling`: Tests graceful error handling on service exception.
   - `test_goal_completed_count_and_zero_target`: Verifies `completed_goals_count` increment on completed goals and safe handling of zero target amounts.
5. `TestAIContextRiskAssembly`:
   - `test_complete_risk_assessment_record`: Tests complete assessment record assembly.
   - `test_custom_risk_provider_injection`: Tests pluggable risk provider integration.
   - `test_fallback_to_user_model_profile_when_no_assessment`: Tests fallback to `UserModel.risk_profile`.
   - `test_unassessed_user_state`: Tests unassessed user defaults and educational notes.
   - Provider and repository failures, malformed scores, and malformed assessments are reported as `UNAVAILABLE`; private exception details are not returned.
   - `RiskRepository.get_latest_assessment` is tested for owner filtering and selecting the latest record.
6. `TestAIContextOverallAssembly`:
   - `test_complete_context_status`: Tests overall status `"COMPLETE"` when all domains are populated.
   - `test_empty_context_status`: Tests overall status `"EMPTY"` when no domains are populated.
   - `test_partial_context_status`: Tests overall status `"PARTIAL"` for partial domain coverage.
   - Unavailable sections remain `"PARTIAL"` rather than being misreported as empty; invalid root dates fail before assembly.
   - A barrier-based regression verifies synchronous goal and risk work runs concurrently.
   - `test_factory_and_singleton`: Tests singleton factory `get_ai_context_service()`.
   - `test_ai_context_concurrent_safe`: 10 concurrent requests via `asyncio.gather` execute independently without state contamination.
   - `test_default_helpers`: Tests `_default_returns` and `_default_var` schema structures.
   - `test_strict_read_only_invariant_reflection`: Reflection audit asserting zero write/mutating methods on `AIContextService`.
7. `TestAIContextPartialPortfolioFailureRegression`:
   - `test_empty_holdings_vs_failed_holdings_distinction`: Proves empty holdings list results in `status="AVAILABLE"`, whereas failed holdings (`holdings is None`) results in `status="PARTIAL"` and `data_status="UNAVAILABLE"`.
   - `test_portfolio_summary_failure_marks_partial`: Verifies that failures during portfolio summary mark portfolio status as `PARTIAL`.
   - `test_root_ai_context_never_complete_when_portfolio_partial`: Asserts `overall_status` is `"PARTIAL"`, never `"COMPLETE"`, when portfolio holdings lookup fails.
   - `test_multi_portfolio_partial_failure`: Confirms multi-portfolio setups properly flag partial failure if any portfolio fails holdings lookup.
8. `TestAIContextMarketFreshnessMetadataRegression`:
   - `test_quote_source_timestamp_and_status_propagation`: Verifies `quote_source`, `quote_timestamp`, and `data_status` propagate accurately from holdings to root context.
   - `test_missing_quote_metadata_handled_safely_without_fabrication`: Confirms safe defaults when holdings lack explicit quote metadata; asserts missing metadata never produces `LIVE` and reports `data_status="UNAVAILABLE"`.
   - `test_missing_quote_source_never_reports_live`: When authoritative timestamp exists but quote source is missing, valuation is marked `UNAVAILABLE` (never `LIVE`).
   - `test_missing_authoritative_timestamp_never_reports_live`: When quote source exists but authoritative quote timestamp is missing, valuation is marked `UNAVAILABLE` (never `LIVE`).
   - `test_both_metadata_missing_never_reports_live`: When both quote source and quote timestamp are missing, valuation is marked `UNAVAILABLE` (never `LIVE`).
   - `test_stale_quote_downgrades_to_delayed`: Checks that quotes older than 15 minutes are downgraded from `LIVE` to `DELAYED`.
   - `test_yfinance_source_never_live`: Asserts quotes sourced from `yfinance` are strictly capped at `DELAYED` and never labeled `LIVE`.
   - `test_unrefreshable_valuation_marked_unavailable`: Ensures portfolios whose valuation cannot be refreshed are marked `data_status="UNAVAILABLE"`.
9. `TestAIContextDecimalMonetaryValuesRegression`:
   - `test_monetary_values_are_decimal_types`: Verifies all monetary values (`total_value`, `total_cost`, `total_gain_loss`, `current_value`, `value`) are instances of `Decimal`.
   - `test_decimal_quantization_two_places`: Confirms values are quantized to 2 decimal places with half-up rounding.
   - `test_decimal_serialization_json`: Tests JSON serialization of Decimal contexts via Pydantic model serialization.
10. `TestAIContextGoalScopeContract`:
    - `test_goal_service_read_only_delegation`: Confirms `AIContextService` delegates to `GoalService` in a strictly read-only fashion without modifying goal state or dates.
11. `TestAIContextEdgeCoverage`:
    - `test_invalid_principal_types`: Verifies strict rejection of unauthorized or invalid principal types.
    - `test_negative_portfolio_values`: Asserts correct Decimal handling for negative valuations and deep drawdowns.
    - `test_empty_holdings_quantize`: Confirms edge cases for zero quantities and values are properly quantized.
    - `test_risk_profile_edge_categories`: Verifies comprehensive handling across all defined risk categories.

---

## 3. Verification Commands & Observed Results

Run from `backend/`:

### 3.1. Ruff Linting & Formatting Check
```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```
**Output:**
```
All checks passed!
414 files already formatted
```

### 3.2. Mypy Type Check
```powershell
.\.venv\Scripts\python.exe -m mypy app\services\ai_context_service.py tests\unit\test_ai_context_service.py app\services\goal_service.py tests\unit\test_goal_service_s3_li02.py --platform win32 --python-version 3.13
```
**Output:**
```
Success: no issues found in 4 source files
```

### 3.3. Review Feedback Resolution (Nilisha Bhole Review)

All four review findings requested by Nilisha Bhole have been thoroughly addressed and regression-tested:

1. **Partial Portfolio Failure:**
   - *Problem:* In `ai_context_service.py`, holdings lookup failure previously caught exceptions and defaulted to `[]` with status `AVAILABLE`, allowing root context to falsely report `COMPLETE`.
   - *Fix:* Distinguished empty holdings (`holdings == []`) from failed lookup (`holdings is None`). When holdings lookup or summary fails, status is marked `PARTIAL` (or `UNAVAILABLE` if all failed), `data_status="UNAVAILABLE"`, and root context requires `portfolio_ctx.status == "AVAILABLE"` for `has_all` to report `COMPLETE`. Root context now correctly reports `PARTIAL`.
   - *Tests:* Added `TestAIContextPartialPortfolioFailureRegression` (4 tests).

2. **Market Data Freshness Metadata:**
   - *Problem:* AI context omitted `quote_source`, `quote_timestamp`, and `data_status`, confounding context assembly time (`as_of`) with quote timestamp; additionally, missing quote source or missing authoritative timestamp could fall back to `LIVE`.
   - *Fix:* Added `quote_source: Optional[str]`, `quote_timestamp: Optional[datetime]`, and `data_status: Optional[str]` to `PortfolioHoldingContext`, `PortfolioContextItem`, `PortfolioSummaryContext`, and `UserAIContext`. Preserves quote source and timestamp from underlying holdings. Enforces across holdings, portfolio items, summary aggregation, and root `UserAIContext` that missing `quote_source` or missing `quote_timestamp` never produces `LIVE` (reports `UNAVAILABLE`). Explicitly downgrades `yfinance` sources and stale quotes from `LIVE` to `DELAYED`. Portfolios with unrefreshable valuations are marked `data_status="UNAVAILABLE"`.
   - *Tests:* `TestAIContextMarketFreshnessMetadataRegression` (8 tests, including explicit non-`LIVE` regression coverage for missing quote source, missing authoritative timestamp, and both missing).

3. **Decimal For Monetary Values:**
   - *Problem:* Portfolio monetary context fields and summations used `float`, exposing calculations to binary floating-point representation drift.
   - *Fix:* Converted all monetary fields (`total_portfolio_value`, `total_cost`, `total_gain_loss`, `current_value`, `value`) to Python `Decimal` quantized to 2 decimal places with `ROUND_HALF_UP`. Quantities use 4 decimal places. Analytics ratios (`weight_pct`, `percentage`, `hhi`, `total_gain_loss_pct`) remain `float`.
   - *Tests:* Added `TestAIContextDecimalMonetaryValuesRegression` (3 tests).

4. **Goal Service Scope Clean-Up:**
   - *Problem:* Previous commit modified date evaluation behavior in `backend/app/services/goal_service.py` and added a test in `backend/tests/unit/test_goal_service_s3_li02.py`.
   - *Fix:* Cleanly reverted both files to match `origin/dev` exactly. Verified read-only delegation contract with dedicated test `test_goal_service_read_only_delegation` in `test_ai_context_service.py`.

### 3.4. AI Context Unit & Regression Test Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\unit\test_ai_context_service.py -o addopts="" --cov=app.services.ai_context_service --cov-report=term-missing
```
**Output:**
```
..............................................................           [100%]
=============================== tests coverage ================================
______________ coverage: platform win32, python 3.13.17-final-0 _______________

Name                                 Stmts   Miss  Cover   Missing
------------------------------------------------------------------
app\services\ai_context_service.py     481     33    93%   84, 97, 330, 337-339, 628, 634, 636, 684, 697, 701, 715, 723, 752, 905, 925, 928, 996-1001, 1016, 1018-1021, 1036, 1038-1041, 1073
------------------------------------------------------------------
TOTAL                                  481     33    93%
62 passed in 1.79s
```
**Result:** 62 passed in 1.79s, 93% statement coverage across 481 statements (33 missed).

### 3.5. Domain Services Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -q -o addopts="" tests\unit\test_ai_context_service.py tests\unit\test_goal_service_s3_li02.py tests\integration\test_s3_li02_goals_api.py tests\unit\test_portfolio_analytics_service.py tests\unit\test_portfolio_service.py tests\unit\test_local_risk_service.py
```
**Result:** **224 passed, 17 warnings in 6.85s**. Zero failures or regressions.

### 3.6. Full Backend Test Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
**Result:** **3,475 passed, 27 skipped, 2 xfailed, 2 xpassed, 2822 warnings in 912.64s (0:15:12)**. Total backend coverage: **83.20%** (exceeds 70% threshold). *(Previous baseline prior to missing-quote-metadata fix: 3,472 passed, 27 skipped, 2 xfailed, 2 xpassed, 83.21% coverage).*

---

## 4. Acceptance Criteria Verification Matrix

| Acceptance Criteria | Status | Verification Evidence |
| :--- | :---: | :--- |
| **Strict Read-Only Enforcement** | **PASS** | Reflection audit and runtime spy tests confirm zero mutating methods or dependency mutations. |
| **Multi-Tenant User Isolation** | **PASS** | Tests prove User A and User B contexts are mutually exclusive; blank/invalid principals are rejected. |
| **Portfolio Aggregation & S3-PA01 Integration** | **PASS** | Multi-portfolio aggregation, holdings breakdown, allocation items, and deterministic analytics verified. |
| **Partial Failure & Status Integrity** | **PASS** | Partial portfolio failures marked `PARTIAL`; root context never reports `COMPLETE` when sections fail. |
| **Market Data Freshness Metadata** | **PASS** | Propagates `quote_source`, `quote_timestamp`, `data_status`; missing source/timestamp never returns `LIVE` (`UNAVAILABLE`); `yfinance`/stale capped at `DELAYED`. |
| **Monetary Precision (Decimal)** | **PASS** | All currency totals and holding values use 2-place quantized `Decimal`; ratios remain `float`. |
| **Goal Parity & Annuity Math Preservation** | **PASS** | Leverages `goal_service.calculate_goal_progress`; preserves documented formula and assumptions. |
| **Goal Service Scope Clean-Up** | **PASS** | Reverted `goal_service.py` and `test_goal_service_s3_li02.py` cleanly to `origin/dev`. |
| **Risk Context Scoring & Fallback** | **PASS** | Verified questionnaire assessment, pluggable provider, user model fallback, and unassessed defaults. |
| **Graceful Degradation** | **PASS** | Sub-service failures return typed contexts with `status="UNAVAILABLE"` and explanatory notes. |
| **Educational Disclaimer** | **PASS** | Attached to root context and verified across all test scenarios. |
| **Statement Coverage** | **PASS** | `ai_context_service.py` achieved 93% coverage (481 statements, 33 missed). |
| **Linter & Type Gates** | **PASS** | Ruff check/format clean; Mypy clean with 0 issues; `git diff --check` clean. |
| **Full Backend Regression Suite** | **PASS** | 3,475 passed, 27 skipped, 2 xfailed, 2 xpassed; 83.20% backend coverage across test suite. |
