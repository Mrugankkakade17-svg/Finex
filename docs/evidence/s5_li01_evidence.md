# S5-LI01 — Read-Only AI Context Service (Portfolio, Goals, Risk Summary)

## Executive Summary

- **Task / Issue:** S5-LI01 — GitHub Issue #77: `[Sprint 5] [S5-LI01] Read-only AI context service (portfolio, goals, risk summary)`
- **Assignee:** `mitali2701`
- **Secondary Reviewer:** `NilishaBhole`
- **Branch:** `feature/s5-li01` (branched cleanly from `origin/dev`)
- **Key Modules Created / Updated:**
  - `backend/app/services/ai_context_service.py` (authoritative read-only context aggregation service)
  - `backend/app/repositories/risk_repository.py` (owner-scoped latest-assessment read API)
  - `backend/tests/unit/test_ai_context_service.py` (unit, multi-tenant isolation, and read-only verification suite)
  - `backend/app/services/goal_service.py` (enhanced date-independent determinism for recorded contribution progress)
  - `docs/evidence/s5_li01_evidence.md` (this delivery evidence report)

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

The test suite contains 42 dedicated unit and security tests organized across 6 test classes:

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

---

## 3. Verification Commands & Observed Results

Run from `backend/`:

### 3.1. Ruff Linting & Formatting Check
```powershell
.\.venv\Scripts\python.exe -m ruff check . ..\scripts\serve-s1-web-probe.py
.\.venv\Scripts\python.exe -m ruff format --check . ..\scripts\serve-s1-web-probe.py
```
**Output:**
```
All checks passed!
415 files already formatted
```
The first Ruff check identified an import-order issue in the changed service file; Ruff fixed it, and the final full checks above passed.

### 3.2. Mypy Type Check
```powershell
.\.venv\Scripts\python.exe -m mypy app tests\unit\test_ai_context_service.py tests\unit\test_goal_service_s3_li02.py --platform win32 --python-version 3.13
```
**Output:**
```
Success: no issues found in 204 source files
```

### 3.3. Original Unit Test Baseline (Superseded)
```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/unit/test_ai_context_service.py -o addopts=""
```
**Output:**
```
============================= test session starts =============================
platform win32 -- Python 3.13.17, pytest-8.4.1, pluggy-1.7.0 -- C:\Users\ASUS\Documents\GitHub\Finex_Mrugank\backend\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\ASUS\Documents\GitHub\Finex_Mrugank\backend
configfile: pyproject.toml
plugins: anyio-4.16.0, asyncio-1.4.0, cov-7.1.0
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collecting ... collected 30 items

tests/unit/test_ai_context_service.py::TestAIContextServiceMultiTenantIsolation::test_user_isolation_between_distinct_principals PASSED [  3%]
tests/unit/test_ai_context_service.py::TestAIContextServiceMultiTenantIsolation::test_rejection_of_unauthenticated_or_invalid_principal PASSED [  6%]
tests/unit/test_ai_context_service.py::TestAIContextServiceReadOnlyInvariant::test_no_write_or_mutation_methods_on_service PASSED [ 10%]
tests/unit/test_ai_context_service.py::TestAIContextServiceReadOnlyInvariant::test_zero_underlying_mutations_during_context_assembly PASSED [ 13%]
tests/unit/test_ai_context_service.py::TestAIContextServiceReadOnlyInvariant::test_deterministic_idempotency_without_side_effects PASSED [ 16%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_single_portfolio_with_holdings_and_analytics PASSED [ 20%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_multi_portfolio_aggregation PASSED [ 23%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_empty_portfolio_state PASSED [ 26%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_portfolio_service_unavailable_error_handling PASSED [ 30%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_portfolio_holdings_exception_fallback PASSED [ 33%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_portfolio_summary_exception_fallback PASSED [ 36%]
tests/unit/test_ai_context_service.py::TestAIContextPortfolioAssembly::test_portfolio_zero_cost_and_negative_gain PASSED [ 40%]
tests/unit/test_ai_context_service.py::TestAIContextGoalAssembly::test_goals_with_contributions_and_annuity_parity PASSED [ 43%]
tests/unit/test_ai_context_service.py::TestAIContextGoalAssembly::test_empty_goals_state PASSED [ 46%]
tests/unit/test_ai_context_service.py::TestAIContextGoalAssembly::test_goal_service_error_handling PASSED [ 50%]
tests/unit/test_ai_context_service.py::TestAIContextGoalAssembly::test_goal_completed_count_and_zero_target PASSED [ 53%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_complete_risk_assessment_record PASSED [ 56%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_custom_risk_provider_injection PASSED [ 60%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_fallback_to_user_model_profile_when_no_assessment PASSED [ 63%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_unassessed_user_state PASSED [ 66%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_risk_custom_provider_exception PASSED [ 70%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_risk_repository_exception_fallback PASSED [ 73%]
tests/unit/test_ai_context_service.py::TestAIContextRiskAssembly::test_risk_user_repository_exception_fallback PASSED [ 76%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_complete_context_status PASSED [ 80%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_empty_context_status PASSED [ 83%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_partial_context_status PASSED [ 86%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_factory_and_singleton PASSED [ 90%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_ai_context_concurrent_safe PASSED [ 93%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_default_helpers PASSED [ 96%]
tests/unit/test_ai_context_service.py::TestAIContextOverallAssembly::test_strict_read_only_invariant_reflection PASSED [100%]

============================= 30 passed in 0.51s ==============================
```

### 3.4. Original Code Coverage Baseline (Superseded)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_ai_context_service.py -o addopts="" --cov=app.services.ai_context_service --cov-report=term-missing
```
**Output:**
```
Name                                         Stmts   Miss  Cover   Missing
--------------------------------------------------------------------------
backend\app\services\ai_context_service.py     272      0   100%
--------------------------------------------------------------------------
TOTAL                                          272      0   100%
============================= 30 passed in 1.29s ==============================
```
The 100%/272-statement result above predates the defensive validation and failure-path additions below; it is not the current coverage result.

### 3.5. Goal Service Modification & Regression Check
In `backend/app/services/goal_service.py`, `record_contribution` was updated:
```python
effective_as_of = (
    as_of_date if as_of_date is not None else contribution_in.contribution_date
)
progress = self.calculate_goal_progress(
    updated_goal, contributions, as_of_date=effective_as_of
)
```
- **Rationale:** When a dated/historical contribution is recorded without an explicit `as_of_date` query override, progress must be evaluated as of the contribution date rather than volatile wall-clock time (`datetime.now()`). This prevents calendar drift from breaking tests or miscalculating progress metrics on historical contribution events.
- **Dedicated Regression Test:** Added `test_record_contribution_effective_as_of_date_default` in `backend/tests/unit/test_goal_service_s3_li02.py` verifying both unset default and explicit `as_of_date` override behaviors.

### 3.6. Original Related Domain Services Baseline (Superseded)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_ai_context_service.py tests/unit/test_goal_service_s3_li02.py tests/integration/test_s3_li02_goals_api.py tests/unit/test_portfolio_analytics_service.py tests/unit/test_portfolio_service.py tests/unit/test_local_risk_service.py -o addopts=""
```
**Output:**
```
====================== 193 passed, 17 warnings in 4.84s =======================
```
All 193 domain and integration tests passed cleanly with zero regressions.

### 3.7. Final Verification After Corrections

Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -o addopts="" tests\unit\test_ai_context_service.py tests\unit\test_goal_service_s3_li02.py tests\integration\test_s3_li02_goals_api.py tests\unit\test_portfolio_analytics_service.py tests\unit\test_portfolio_service.py tests\unit\test_local_risk_service.py
```

Result: **205 passed, 17 warnings in 6.58s**. No tests were skipped.

The final AI-context-only coverage run collected and passed **41 tests**:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\unit\test_ai_context_service.py -o addopts="" --cov=app.services.ai_context_service --cov-report=term-missing
```

Result: `ai_context_service.py` **370 statements, 29 missed, 92% coverage** (42 passed in 1.37s). The available issue acceptance criteria do not specify a 100% coverage threshold.

Final static checks:

```powershell
.\.venv\Scripts\python.exe -m ruff check . ..\scripts\serve-s1-web-probe.py
.\.venv\Scripts\python.exe -m ruff format --check . ..\scripts\serve-s1-web-probe.py
.\.venv\Scripts\python.exe -m mypy app tests\unit\test_ai_context_service.py tests\unit\test_goal_service_s3_li02.py --platform win32 --python-version 3.13
```

Results: Ruff passed; 415 files were already formatted; Mypy reported no issues in 204 source files. `git diff --check` also passed. The S5-LI01 GitHub Actions run for the eventual commit has not yet been verified.

---

## 4. Acceptance Criteria Verification Matrix

| Acceptance Criteria | Status | Verification Evidence |
| :--- | :---: | :--- |
| **Strict Read-Only Enforcement** | **PASS** | Reflection audit and runtime spy tests confirm zero mutating methods or dependency mutations. |
| **Multi-Tenant User Isolation** | **PASS** | Tests prove User A and User B contexts are mutually exclusive; blank/invalid principals are rejected. |
| **Portfolio Aggregation & S3-PA01 Integration** | **PASS** | Multi-portfolio aggregation, holdings breakdown, allocation items, and deterministic analytics verified. |
| **Goal Parity & Annuity Math Preservation** | **PASS** | Leverages `goal_service.calculate_goal_progress`; preserves documented formula and assumptions. |
| **Risk Context Scoring & Fallback** | **PASS** | Verified questionnaire assessment, pluggable provider, user model fallback, and unassessed defaults. |
| **Graceful Degradation** | **PASS** | Sub-service failures return typed contexts with `status="UNAVAILABLE"` and explanatory notes. |
| **Educational Disclaimer** | **PASS** | Attached to root context and verified across all test scenarios. |
| **Statement Coverage** | **MEASURED** | `ai_context_service.py` is at 92% (370 statements, 29 missed); no 100% acceptance threshold is stated in the available Issue #77 criteria. |
| **Linter & Type Gates** | **PASS** | Final Ruff check/format and Mypy passed; Mypy reported no issues in 204 source files. |
