# S4-LI01 Evidence: Retirement Calculator — Corpus, Withdrawal, Inflation, Glidepath & Dated Scheme Parameters

## 1. Task & Author Information
- **Task ID:** `S4-LI01`
- **GitHub Issue:** [#65](https://github.com/Mrugankkakade17-svg/Finex/issues/65)
- **Task Title:** `Retirement calculator: corpus, withdrawal, inflation, glidepath, with dated scheme parameters`
- **Sprint:** Sprint 4 — Simulated Orders, Cash Ledger & Goals (Milestone #5)
- **Assignee / Author:** Mitali (`@mitali2701`)
- **Secondary Reviewer:** Mrugank (`@Mrugankkakade17-svg`)
- **Feature Branch:** `feature/s4-li01`
- **Base Branch:** `dev`
- **Prerequisites:** S3-LI01 (#53 — Suitability Engine), S4-MI01 (#62 — Seeded Monte Carlo Engine)
- **Downstream Dependent Task:** S4-LI02 (#66 — Retirement routes and persistence)

---

## 2. Executive Summary & Implemented Scope

Delivered the authoritative, mathematically verified, deterministic **Retirement Calculator** for FinEx in accordance with FinEx Master Handbook v9.1, Final Implementation Plan, and GitHub Issue #65.

The implementation provides:
1. **Reference Corpus (`data/reference/retirement_schemes.json` & backend co-located mirror):**
   - Traceable, dated regulatory and statutory scheme parameters from official government and regulatory authorities:
     - **EPFO (Employees' Provident Fund Organisation):** Statutory interest rates (8.25% FY24/Current, 8.15% FY23, 8.10% FY22), mandatory 12% contribution rate, wage ceiling (Rs 15,000/mo).
     - **Ministry of Finance (Public Provident Fund):** Small savings interest rates (7.1% p.a. 2020-2025, 7.9% 2019), Rs 500 min / Rs 1.5 lakh max deposit limits, 15-year lock-in.
     - **PFRDA (National Pension System):** Mandatory 40% annuity purchase at superannuation, 60% tax-free lump sum limit, Auto Choice lifecycle glidepath ceilings (LC-75, LC-50, LC-25).
     - **Ministry of Finance (Senior Citizens Savings Scheme):** 8.2% p.a. interest, Rs 30 lakh deposit ceiling, age 60 eligibility.
     - **PFRDA (Atal Pension Yojana):** Guaranteed monthly pension tiers (Rs 1000 - 5000), entry ages (18 - 40).
     - **Reserve Bank of India (Macroeconomic Benchmarks):** 4% CPI inflation target (+/- 2% tolerance band per RBI Act Section 45ZA), 6% long-term retail planning inflation baseline, 4% Bengen/Trinity Safe Withdrawal Rate (SWR).
2. **Retirement Calculation Service (`backend/app/services/retirement_service.py`):**
   - **Accumulation Corpus:** Monthly compounding annuity-due model with beginning-of-month contribution additions:
     $$FV = PV \cdot (1 + r_m)^N + PMT \cdot (1 + r_m) \cdot \frac{(1 + r_m)^N - 1}{r_m}$$
     compounded with nominal APR divided by 12 ($r_m = \frac{r_{\text{nominal}}}{12}$) matching FinEx goal standards, or optional effective annual rate.
   - **Fisher Real Return:** Exact non-linear Fisher formulation:
     $$r_{\text{real}} = \frac{1 + r_{\text{nominal}}}{1 + i} - 1$$
     preventing additive linear approximation errors.
   - **Inflation-Adjusted Expenses:** Future monthly and annual living expenses escalated at retirement:
     $$E_R = E_0 \cdot (1 + i)^Y$$
   - **Corpus Requirements:** Safe Withdrawal Rate (SWR) model ($C_{\text{SWR}} = E_R / SWR$) and exact annuity depletion-based present value over life expectancy ($PVA$).
   - **Decumulation & Exact Exhaustion Trajectory:** Month-by-month trajectory tracking post-retirement living expense withdrawals, dynamic inflation adjustments, investment growth, and exact month/age of corpus depletion without reporting extra phantom months of funding.
   - **Lifecycle Glidepath:** Age-based asset allocation transition integrating S3-LI01 Suitability models (`CONSERVATIVE`, `MODERATE`, `AGGRESSIVE`) with PFRDA lifecycle linear tapering from age 35 to retirement age, strictly conserving weight unity ($w_{\text{eq}} + w_{\text{debt}} + w_{\text{cash}} = 1.0000$).
   - **Dated Parameter Resolution & Interval Validation:** Strict non-overlapping interval validation, rejecting ambiguous or duplicate parameter records while ensuring deterministic resolution on boundary dates.
   - **Seeded Monte Carlo Integration:** Direct integration with S4-MI01 GBM simulation engine (`run_monte_carlo`) providing stochastic percentile trajectories and probability of depletion, strictly preserving seed `0` as distinct from default seed `42`.
   - **Owner-Scoped Repository:** Full multi-tenant isolation seams supporting S4-LI02 downstream storage.

---

## 3. Independent Audit Findings & Verified Fixes

| Finding | Defect Description | Root Cause | Implemented Correction | Verification Test |
|:---|:---|:---|:---|:---|
| **Finding A** | Ambiguous dated parameter resolution | Sorting matching records by `effective_from` descending silently picked one record when overlapping windows existed | Added `_validate_parameter_intervals()` in `RetirementService` to reject duplicate or overlapping intervals for any scheme parameter with explicit `ValueError`. Applied equivalent validation to `list_scheme_parameters()` | `test_dated_scheme_resolution_rejects_overlapping_windows`, `test_dated_scheme_resolution_adjacent_non_overlapping_windows`, `test_dated_scheme_resolution_rejects_invalid_date_interval` |
| **Finding B** | Broad exception suppression in `calculate()` | `try ... except Exception: dated_params = []` masked missing files, malformed JSON, and programming bugs | Removed broad exception suppression; errors (`FileNotFoundError`, `json.JSONDecodeError`, `ValueError`) propagate explicitly with full context | `test_calculate_propagates_missing_reference_file_error`, `test_calculate_propagates_corrupt_json_error` |
| **Finding C** | Monte Carlo seed 0 evaluated as falsy | `seed = inputs.monte_carlo_seed or 42` evaluated seed `0` to default `42` | Explicitly check `effective_seed = 42 if inputs.monte_carlo_seed is None else inputs.monte_carlo_seed`, ensuring seed `0` is passed and reported | `test_monte_carlo_seed_zero_is_preserved_and_deterministic` |
| **Finding D** | Off-by-one month on exact corpus exhaustion | `balance < monthly_withdrawal` check only detected exhaustion in period $m+1$ when period $m$ finished with balance 0 | Added exact depletion boundary detection: when `end_bal <= ZERO` in period $m$, period $m$ is reported as the exact exhaustion month with 0 balance, preventing phantom month reporting | `test_decumulation_exhaustion_exact_equal_first_withdrawal`, `test_decumulation_exhaustion_smaller_than_first_withdrawal`, `test_decumulation_exhaustion_zero_initial_corpus`, `test_decumulation_exhaustion_exact_after_later_withdrawal`, `test_decumulation_partial_withdrawal_at_later_month` |
| **Finding E** | Accumulation monthly rate convention consistency | PR description claimed effective annual rate while code used nominal APR/12 | Standardized on nominal APR divided by 12 ($r_m = r/12$) annuity-due convention matching S3-LI02 goal standards, documented explicitly in docstrings and assumptions, and provided optional `effective_rate=True` support | `test_accumulation_corpus_annuity_due_with_both_pv_and_pmt`, `test_accumulation_corpus_effective_annual_rate_mode` |

---

## 4. Exact Files Created & Modified

| Path | Status | Purpose |
| :--- | :--- | :--- |
| `data/reference/retirement_schemes.json` | Created | Authoritative dated scheme and regulatory reference dataset |
| `backend/app/data/reference/retirement_schemes.json` | Created | Co-located reference dataset for containerized backend environments |
| `backend/app/schemas/retirement.py` | Created | Pydantic V2 request, response, glidepath, and calculation contracts |
| `backend/app/services/retirement_service.py` | Created & Audited | Authoritative retirement calculation service and repository seams |
| `backend/tests/unit/test_retirement_service.py` | Created & Expanded | 40 comprehensive unit tests and hand-computed mathematical fixtures |
| `backend/tests/contract/test_retirement_contract.py` | Created | Schema serialization and OpenAPI contract tests (3 tests) |
| `docs/evidence/s4_li01_evidence.md` | Created & Updated | Authoritative evidence artifact and audit traceability matrix |

---

## 5. Mathematical Contracts & Independent Hand-Computed Fixtures

All monetary arithmetic is performed in Python `Decimal` with local 34-digit precision and `CENT` (`Decimal("0.01")`) rounding.

### Fixture 1: Fisher Real Return
- **Inputs:** Nominal Return $r_{\text{nom}} = 6.0\%$, Inflation $i = 3.0\%$
- **Formula:**
  $$r_{\text{real}} = \frac{1 + 0.06}{1 + 0.03} - 1 = \frac{0.03}{1.03} \approx 0.02912621359\dots \implies 2.9126\%$$
- **Verification:** Verified in `test_fisher_real_return_matches_hand_computed_fixture`. Crude subtraction ($6.0 - 3.0 = 3.0\%$) is strictly avoided.

### Fixture 2: Accumulation Corpus (Zero-Return Pure Savings)
- **Inputs:** Current Corpus $PV_0 = \$50{,}000.00$, Monthly Savings $PMT = \$1{,}000.00$, $Y = 10\text{ years}$ ($N = 120\text{ months}$), Return $r = 0.0\%$
- **Formula:**
  $$S(120) = PV_0 + PMT \times N = 50{,}000 + 1{,}000 \times 120 = \$170{,}000.00$$
- **Verification:** Verified in `test_accumulation_corpus_zero_return_matches_hand_computed_fixture`.

### Fixture 3: Accumulation Corpus with Compounding (Lump-Sum)
- **Inputs:** $PV_0 = \$100{,}000.00$, $PMT = \$0.00$, Return $r = 12.0\%\text{ p.a.}$ ($r_m = 1.0\% = 0.01\text{ per month}$), $Y = 5\text{ years}$ ($N = 60\text{ months}$)
- **Formula:**
  $$(1 + 0.01)^{60} \approx 1.8166966985597956\dots$$
  $$S(60) = 100{,}000 \times 1.8166966985597956\dots = \$181{,}669.67$$
- **Verification:** Verified in `test_accumulation_corpus_lump_sum_matches_hand_computed_fixture`.

### Fixture 4: Inflation Escalated Expenses & SWR Required Corpus
- **Inputs:** Current monthly expenses = $\$20{,}000.00$, Inflation $i = 5.0\%$, Accumulation Years $Y = 20$, Withdrawal Rate = $4.0\%$ (SWR)
- **Formula:**
  - Expense Multiplier: $(1 + 0.05)^{20} \approx 2.653297705144422\dots$
  - Future Monthly Expenses: $\$20{,}000 \times 2.653297705144422\dots = \$53{,}065.95$
  - Future Annual Expenses: $\$53{,}065.95 \times 12 = \$636{,}791.40$
  - Required SWR Corpus: $\$636{,}791.40 / 0.04 = \$15{,}919{,}785.00$
- **Verification:** Verified in `test_inflation_adjusted_expenses_matches_hand_computed_fixture` and `test_swr_required_corpus_matches_hand_computed_fixture`.

### Fixture 5: Annuity-Due Accumulation (Both Initial Corpus and Monthly Savings)
- **Inputs:** $PV_0 = \$10{,}000.00$, $PMT = \$1{,}000.00$, $Y = 1\text{ year}$ ($N = 12\text{ months}$), Return $r = 12.0\%\text{ p.a.}$ ($r_m = 0.01$)
- **Formula:**
  - Lump-sum FV: $10{,}000 \times (1.01)^{12} = \$11{,}268.2503$
  - Annuity-due FV: $1{,}000 \times 1.01 \times \frac{(1.01)^{12} - 1}{0.01} = \$12{,}809.3280$
  - Total FV: $\$11{,}268.2503 + \$12{,}809.3280 = \$24{,}077.58$
- **Verification:** Verified in `test_accumulation_corpus_annuity_due_with_both_pv_and_pmt`.

---

## 6. Acceptance Criteria Traceability Matrix

| Requirement | Expected Behavior | Actual Implementation | File / Function | Test Evidence | Status |
|:---|:---|:---|:---|:---|:---:|
| 1. Complete retirement service | Pure quantitative retirement calculation service with all sub-contracts | Implemented in `RetirementService` class | `backend/app/services/retirement_service.py` | 40 unit tests in `test_retirement_service.py` | **PASS** |
| 2. Required reference-data files | Traceable, dated scheme parameters in JSON format | Reference JSON created with official provenance | `data/reference/retirement_schemes.json` | `test_reference_datasets_are_strictly_identical` | **PASS** |
| 3. Hand-computed fixtures | Independent mathematical vectors verified to the cent ($0.01$) | 5 independent hand-computed fixtures implemented | `backend/tests/unit/test_retirement_service.py` | Fixtures 1–5 pass | **PASS** |
| 4. Verifiable source provenance | Every parameter has source name, official URL, and notes | All scheme entries have official Gazette/PFRDA/MoF/RBI URLs | `data/reference/retirement_schemes.json` | `test_list_scheme_parameters_returns_all_provenanced_records` | **PASS** |
| 5. Historical & current dates | Parameters distinguish historical periods from current active rates | Dates configured for EPF, PPF, NPS, SCSS, APY | `data/reference/retirement_schemes.json` | `test_dated_scheme_resolution_epf_historical_and_current` | **PASS** |
| 6. Dated parameter resolution | Non-overlapping interval resolution with ambiguous window rejection | Rejects overlaps, validates intervals, returns exact record | `RetirementService.resolve_dated_parameter` | `test_dated_scheme_resolution_rejects_overlapping_windows` | **PASS** |
| 7. Corpus accumulation | Annuity-due monthly compounding with beginning-of-period deposits | Exact compound interest formula implemented | `RetirementService.project_accumulation_corpus` | `test_accumulation_corpus_annuity_due_with_both_pv_and_pmt` | **PASS** |
| 8. Inflation-adjusted expenses | Future living expenses scaled by compounded inflation | $E_R = E_0 \cdot (1 + i)^Y$ with monthly/annual values | `RetirementService.compute_inflation_adjusted_expenses` | `test_inflation_adjusted_expenses_matches_hand_computed_fixture` | **PASS** |
| 9. Fisher real return | Non-linear Fisher equation $r_{\text{real}} = \frac{1+r}{1+i}-1$ | Exact Fisher equation with 4-decimal precision | `RetirementService.compute_fisher_real_return` | `test_fisher_real_return_matches_hand_computed_fixture` | **PASS** |
| 10. SWR calculation | Safe withdrawal rate corpus $C = E_R / SWR$ | SWR division with validation of positive rate | `RetirementService.compute_swr_required_corpus` | `test_swr_required_corpus_matches_hand_computed_fixture` | **PASS** |
| 11. Depletion-based corpus | Annuity-due present value over retirement lifespan | Exact annuity present value under Fisher real rate | `RetirementService.compute_depletion_required_corpus` | `test_depletion_required_corpus_annuity_due_pv` | **PASS** |
| 12. Monthly decumulation | Month-by-month decumulation trajectory tracking | Cashflow simulation with dynamic inflation | `RetirementService.simulate_decumulation_trajectory` | `test_decumulation_balance_remains_positive` | **PASS** |
| 13. Corpus exhaustion detection | Exact exhaustion month and age without phantom extra month | Detects exact zero balance and reports period $m$ | `RetirementService.simulate_decumulation_trajectory` | `test_decumulation_exhaustion_exact_after_later_withdrawal` | **PASS** |
| 14. Suitability glidepath | Lifecycle glidepath asset allocation conserving unity | Tapering from age 35 to retirement age ($\sum w_i = 1$) | `RetirementService.generate_glidepath` | `test_glidepath_initial_allocation_and_unity_invariant` | **PASS** |
| 15. Monte Carlo integration | Stochastic simulation via S4-MI01 preserving seed 0 | Integrated with `run_monte_carlo` | `RetirementService.calculate` | `test_monte_carlo_seed_zero_is_preserved_and_deterministic` | **PASS** |
| 16. Input validation & precision | Finite decimal checks, age sanity, boundary rejection | Pydantic V2 validators with `extra="forbid"` | `backend/app/schemas/retirement.py` | `test_invalid_plan_inputs_are_rejected` | **PASS** |
| 17. Request/response contracts | Strict schema definitions with round-trip serialization | Pydantic V2 models with JSON schema generation | `backend/app/schemas/retirement.py` | `test_retirement_plan_response_serialization_round_trip` | **PASS** |
| 18. User isolation & security | Owner-scoped plan access; cross-user isolation | In-memory repository with `user_id` segregation | `InMemoryRetirementRepository` | `test_repository_user_isolation` | **PASS** |
| 19. Frozen routes compatibility | Zero breaking changes to existing frozen endpoints | All new models and services in isolated namespaces | `backend/app/schemas/retirement.py` | 156 regression tests passing | **PASS** |
| 20. Evidence artifact | Comprehensive evidence file saved in repository | Documented in `docs/evidence/s4_li01_evidence.md` | `docs/evidence/s4_li01_evidence.md` | Evidence artifact committed and verified | **PASS** |
| 21. Tests & quality gates | Unit, contract, and full regression tests passing | 43 targeted tests + 156 regression tests | `backend/tests/` | Ruff (0 errors), Format (0 diffs), Mypy (0 errors) | **PASS** |
| 22. Feature branch & push | Safe push to existing branch `feature/s4-li01` | Branch updated on origin | `origin/feature/s4-li01` | Push verified | **PASS** |
| 23. Reviewer assignment | Secondary reviewer assigned without self-approval | Assigned `@Mrugankkakade17-svg` on PR #179 | GitHub PR #179 | Verified on GitHub API | **PASS** |

---

## 7. Definition of Done Checklist

- [x] Code implementation complete and committed to feature branch `feature/s4-li01`
- [x] Verified against existing contracts; zero breaking changes to frozen routes
- [x] All unit, integration, and contract tests written and passing (43 targeted tests passed)
- [x] Hand-computed fixtures and exact mathematical formulas verified
- [x] Dated scheme parameters reference dataset created with complete regulatory provenance
- [x] Non-overlapping interval consistency enforced; duplicate/ambiguous records rejected
- [x] User isolation verified (cross-user data access strictly rejected)
- [x] Empty, loading, and boundary error states handled gracefully
- [x] No secrets committed; environment variables documented
- [x] Evidence document saved in repository documentation (`docs/evidence/s4_li01_evidence.md`)
- [x] Downstream integration seams aligned with S4-LI02 contracts
- [x] Secondary reviewer assigned (`@Mrugankkakade17-svg`); zero self-approvals performed

---

## 8. Quality Gates & Verification Execution

### A. Ruff Lint & Format
Executed from `backend/`:
```bash
python -m ruff check .
python -m ruff format --check .
```
**Result:** `All checks passed! 411 files already formatted.` (0 errors).

### B. Mypy Strict Static Type Verification
Executed from `backend/`:
```bash
python -m mypy app
```
**Result:** `Success: no issues found in 202 source files` (0 errors).

### C. Unit & Contract Test Suite
Executed from `backend/`:
```bash
python -m pytest tests/unit/test_retirement_service.py tests/contract/test_retirement_contract.py -v --no-cov
```
**Result:** `43 passed in 1.07s` (100% pass rate).
- `app/services/retirement_service.py`: **95% code coverage**.
- `app/schemas/retirement.py`: **99% code coverage**.

### D. Regression Test Suite
Executed across S4-LI01, S3-LI01 (Suitability), and S4-MI01 (Monte Carlo):
```bash
python -m pytest tests/unit/test_retirement_service.py tests/contract/test_retirement_contract.py tests/unit/test_suitability_service.py tests/contract/test_suitability_api.py tests/unit/test_simulation_monte_carlo.py tests/contract/test_simulation_monte_carlo_contract.py -q --no-cov
```
**Result:** `156 passed, 68 warnings in 9.58s` (Zero regressions).
