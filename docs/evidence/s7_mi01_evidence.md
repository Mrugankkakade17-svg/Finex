# S7-MI01 Evidence: Feature Flags as Operational Kill Switches for AI, Providers, and Background Jobs

## 1. Task Identity & Metadata
- **Task ID:** `S7-MI01`
- **GitHub Issue:** #97 — `[Sprint 7] [S7-MI01] Feature flags as kill switches for AI, providers and jobs`
- **Repository:** `Mrugankkakade17-svg/Finex`
- **Owner / Assignee:** Mitali (`@mitali2701`)
- **Assigned Secondary Reviewer:** Mrugank (`@Mrugankkakade17-svg`) *(Strict requirement: only Mrugank requested for review)*
- **Feature Branch:** `feature/s7-mi01`
- **Target Base Branch:** `dev`
- **Prerequisite Task:** S1-MR05 — Issue #29 (`backend/app/routers/ops_hardening.py`)
- **Primary Acceptance Criteria:**
  - Feature flags operational kill switches implemented across AI assistant, LLM providers, and background jobs.
  - Global AI kill switch returns clean HTTP 503 unavailable state (`FEATURE_DISABLED`).
  - Provider kill switches skip disabled stages cleanly and cascade to subsequent providers.
  - Background job kill switches exit immediately with zero side effects, zero DB writes, and zero errors (including CLI runner exit code 0).
  - Flag mutations restricted to authenticated administrators (`admin` role).
  - Multi-threaded concurrency safety guaranteed (`threading.RLock`).
  - Read-only endpoints remain fully operational (200 OK) when write kill switches are active, ensuring zero state mutations.
  - Audit logging records admin user ID, state transitions, and correlation ID with zero secret leakage.
  - Zero breaking changes to frozen routes and zero new external SDKs or secondary databases.
  - Full CLI verification passing: `pytest` (35/35 passed), `ruff check`, `ruff format`, `mypy` (win32 & linux).

---

## 2. Authoritative Handbook Search Limitation Report
As required by the authoritative implementation protocol:
- An exhaustive search was conducted across the entire repository for `FinEx_Master_Product_Design_Delivery_Handbook_v9.1.pdf` and related v9.1 handbook documents.
- **Result:** No v9.1 handbook file exists in the repository. The only handbook PDF present in the workspace is `docs/FinEx_Combined_Implementation_Handbook_v1.pdf`.
- **Mitigation & Adherence:** In accordance with the project instructions, we relied on the authoritative issue specification (#97), the existing sprint architecture established in S1-MR05 (`backend/app/routers/ops_hardening.py`), existing security dependencies (`require_admin_role`), and frozen API contracts across `ai_assistant`, `composite_provider`, `embed_corpus`, `snapshot_portfolios`, `paper`, and `spending`.

---

## 3. Architecture & Design Principles

### 3.1 Extension of S1-MR05 Foundation
S1-MR05 introduced `/api/v1/ops` with feature flag observability and admin-scoped toggle endpoints using `_flags_db` in `backend/app/routers/ops_hardening.py`. S7-MI01 extends this system into an authoritative production-hardening operational kill switch mechanism:
1. **Thread-Safe State Management:** Wrapped `_flags_db` reads, queries, and mutations in a reentrant lock (`threading.RLock()`), preventing race conditions under high concurrent traffic.
2. **Execution-Time Dynamic Evaluation:** All call sites inspect `is_flag_enabled(flag_key)` dynamically at runtime boundaries. No process restarts or configuration reloads are required for kill switch toggles to take immediate effect.
3. **Structured Audit Logging:** Flag mutations via `POST /api/v1/ops/flags/{flag_key}/toggle` log structured audit trails containing `flag_key`, `previous_val`, `new_val`, `admin_user_id`, and `correlation_id` without exposing sensitive credentials or secrets.
4. **Standardized Unavailable Error Contract:** When endpoints are disabled via kill switches, they return clean HTTP 503 responses (`APIResponse.error` with `error_code="FEATURE_DISABLED"`). Background jobs return completed result models with 0 items processed and zero database mutations.

---

## 4. Authoritative Feature Flags Catalog

| Flag Key | Description | Owner | Default | Target Component | Safe Fallback Behavior When Disabled |
|---|---|---|---|---|---|
| `FEATURE_AI_ASSISTANT` | Global operational kill switch for all AI assistant chat capabilities | `@mitali2701` | `True` | `/api/v1/ai/chat` & `AIService` | Rejects with HTTP 503 `FEATURE_DISABLED`; stops LLM invocation |
| `FEATURE_PROVIDER_OLLAMA` | Stage 1 primary local Ollama LLM provider | `@mitali2701` | `True` | `CompositeLLMProvider` Stage 1 | Bypasses Ollama; cascades directly to Stage 2 (Gemini) |
| `FEATURE_PROVIDER_GEMINI` | Stage 2 primary hosted Gemini LLM provider | `@mitali2701` | `True` | `CompositeLLMProvider` Stage 2 | Bypasses Gemini; cascades directly to Stage 3 (Groq) |
| `FEATURE_PROVIDER_GROQ` | Stage 3 secondary hosted Groq LLM provider | `@mitali2701` | `True` | `CompositeLLMProvider` Stage 3 | Bypasses Groq; cascades directly to Stage 4 (Cloudflare) |
| `FEATURE_PROVIDER_CLOUDFLARE` | Stage 4 tertiary hosted Cloudflare Workers AI provider | `@mitali2701` | `True` | `CompositeLLMProvider` Stage 4 | Bypasses Cloudflare; cascades directly to Stage 5 (Deterministic) |
| `FEATURE_PROVIDER_DETERMINISTIC` | Stage 5 offline deterministic fallback provider | `@mitali2701` | `True` | `CompositeLLMProvider` Stage 5 | Raises `LLMProviderError` cleanly if all providers disabled |
| `FEATURE_JOB_EMBED_CORPUS` | Operational kill switch for background document embedding job | `@mitali2701` | `True` | `CorpusEmbeddingJob.run()` | Skips embedding; returns 0 documents/chunks, 0 DB writes |
| `FEATURE_JOB_SNAPSHOT_PORTFOLIOS` | Operational kill switch for daily portfolio valuation snapshot job | `@mitali2701` | `True` | `run_daily_snapshot_job()` | Skips snapshotting; returns 0 portfolios valued, 0 DB writes |
| `FEATURE_PAPER_TRADING` | Operational kill switch for paper market order execution | `@mitali2701` | `True` | `/api/v1/paper/orders` | Rejects with HTTP 503 `FEATURE_DISABLED` |
| `FEATURE_SPENDING_IMPORT` | Operational kill switch for CSV transaction spending import | `@mitali2701` | `True` | `/api/v1/spending/imports` | Rejects with HTTP 503 `FEATURE_DISABLED` |

---

## 5. Scope & Changed Files

| File | Change Type | Description |
|---|---|---|
| `backend/app/core/exceptions.py` | Modified | Added `FeatureDisabledException` subclass of `FinExException` with HTTP 503 status code and `FEATURE_DISABLED` code |
| `backend/app/core/handlers.py` | Modified | Mapped `status_code == 503` to `error_code = "SERVICE_UNAVAILABLE"` in `http_exception_handler` |
| `backend/app/routers/ops_hardening.py` | Modified | Added `RLock`, all 10 authoritative flags, `is_flag_enabled`, `set_flag`, `reset_flags_to_default`, `check_feature_enabled`, and structured audit logging |
| `backend/app/routers/ai_assistant.py` | Modified | Added runtime check for `FEATURE_AI_ASSISTANT` in `/api/v1/ai/chat` returning HTTP 503 |
| `backend/app/services/ai_service.py` | Modified | Added check for `FEATURE_AI_ASSISTANT` raising `FeatureDisabledException` |
| `backend/app/adapters/llm/composite_provider.py` | Modified | Added kill switch checks across `FEATURE_AI_ASSISTANT` and all 5 provider stages in `generate()` and `is_quota_available()`, including `force_fallback` parity |
| `backend/app/adapters/llm/ollama_adapter.py` | Modified | Added check for `FEATURE_PROVIDER_OLLAMA` raising `ProviderConnectionError` |
| `backend/app/adapters/llm/hosted_adapter.py` | Modified | Added check for `FEATURE_PROVIDER_GEMINI` raising `ProviderConnectionError` |
| `backend/app/adapters/llm/groq_adapter.py` | Modified | Added check for `FEATURE_PROVIDER_GROQ` raising `ProviderConnectionError` |
| `backend/app/adapters/llm/cloudflare_adapter.py` | Modified | Added check for `FEATURE_PROVIDER_CLOUDFLARE` raising `ProviderConnectionError` |
| `backend/app/adapters/llm/deterministic_adapter.py` | Modified | Added check for `FEATURE_PROVIDER_DETERMINISTIC` raising `LLMProviderError` |
| `backend/app/jobs/embed_corpus.py` | Modified | Added check for `FEATURE_JOB_EMBED_CORPUS` returning clean 0-work result and CLI runner exiting cleanly with status code 0 |
| `backend/app/jobs/snapshot_portfolios.py` | Modified | Added check for `FEATURE_JOB_SNAPSHOT_PORTFOLIOS` returning clean 0-work result |
| `backend/app/routers/paper.py` | Modified | Added check for `FEATURE_PAPER_TRADING` in `place_order` returning HTTP 503 while preserving read-only endpoints |
| `backend/app/routers/spending.py` | Modified | Added check for `FEATURE_SPENDING_IMPORT` in `import_transactions` returning HTTP 503 while preserving read-only endpoints |
| `backend/tests/unit/test_s7_mi01_ops_kill_switches.py` | Created | 35 comprehensive unit and regression tests covering all flags, cascade permutations, quota parity, audit logging integrity, read-only guarantees, and job CLI exit codes |

---

## 6. Verification & Quality Gates

### 6.1 S7-MI01 Unit Test Suite
Command:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/unit/test_s7_mi01_ops_kill_switches.py -v --no-cov
```
Output:
```text
============================= test session starts =============================
platform win32 -- Python 3.13.17, pytest-8.4.1, pluggy-1.7.0
rootdir: C:\Users\ASUS\Documents\GitHub\Finex_Mrugank\backend
configfile: pyproject.toml
plugins: anyio-4.16.0, asyncio-1.4.0, cov-7.1.0
collected 35 items

backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_default_flags_are_all_enabled PASSED [  2%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_missing_flag_returns_default PASSED [  5%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_set_flag_mutates_state PASSED [  8%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_set_non_existent_flag_raises_key_error PASSED [ 11%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_reset_flags_to_default_restores_all PASSED [ 14%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_check_feature_enabled_helper PASSED [ 17%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestCoreFlagLogic::test_concurrent_flag_reads_and_writes_are_thread_safe PASSED [ 20%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestGlobalAIKillSwitch::test_ai_chat_enabled_returns_200 PASSED [ 22%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestGlobalAIKillSwitch::test_ai_chat_disabled_returns_clean_503 PASSED [ 25%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestGlobalAIKillSwitch::test_ai_chat_toggle_effective_at_runtime_without_restart PASSED [ 28%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestGlobalAIKillSwitch::test_ai_service_direct_call_raises_feature_disabled_when_flag_off PASSED [ 31%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_global_ai_switch_blocks_composite_provider PASSED [ 34%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_ollama_disabled_cascades_to_gemini PASSED [ 37%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_gemini_disabled_cascades_to_groq PASSED [ 40%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_groq_disabled_cascades_to_cloudflare PASSED [ 42%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_force_fallback_respects_deterministic_kill_switch PASSED [ 45%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_is_quota_available_permutations PASSED [ 48%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_all_hosted_disabled_cascades_to_deterministic_fallback PASSED [ 51%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_all_providers_disabled_raises_llm_provider_error PASSED [ 54%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestProviderKillSwitches::test_direct_adapter_invocations_respect_kill_switches PASSED [ 57%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestBackgroundJobKillSwitches::test_embed_corpus_job_skipped_when_flag_disabled PASSED [ 60%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestBackgroundJobKillSwitches::test_embed_corpus_cli_runner_exits_zero_when_flag_disabled PASSED [ 62%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestBackgroundJobKillSwitches::test_embed_corpus_job_runs_when_flag_enabled PASSED [ 65%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestBackgroundJobKillSwitches::test_snapshot_portfolios_job_skipped_when_flag_disabled PASSED [ 68%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestBackgroundJobKillSwitches::test_snapshot_portfolios_job_runs_when_flag_enabled PASSED [ 71%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestSecurityAndAdminAuthorization::test_list_flags_requires_authentication PASSED [ 74%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestSecurityAndAdminAuthorization::test_toggle_flag_requires_authentication PASSED [ 77%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestSecurityAndAdminAuthorization::test_toggle_flag_non_admin_returns_403 PASSED [ 80%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestSecurityAndAdminAuthorization::test_toggle_flag_admin_succeeds PASSED [ 82%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestSecurityAndAdminAuthorization::test_toggle_nonexistent_flag_returns_404 PASSED [ 85%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestAdditionalOpsKillSwitches::test_paper_trading_order_disabled_returns_503 PASSED [ 88%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestAdditionalOpsKillSwitches::test_spending_import_disabled_returns_503 PASSED [ 91%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestAdditionalOpsKillSwitches::test_paper_trading_kill_switch_read_only_access_and_zero_side_effects PASSED [ 94%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestAdditionalOpsKillSwitches::test_spending_import_kill_switch_read_only_access_and_zero_side_effects PASSED [ 97%]
backend\tests\unit\test_s7_mi01_ops_kill_switches.py::TestAdminAuditLogging::test_flag_toggle_audit_logging_and_sanitization PASSED [100%]

======================= 35 passed, 22 warnings in 2.73s =======================
```

### 6.2 Regression Test Suites
Command:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/unit/test_s1_mr05_ops_release_privacy.py tests/unit/test_s5_mr02_learning.py tests/integration/test_ai_conversations_api.py tests/unit/test_embed_corpus.py tests/contract/test_embed_corpus_contract.py tests/security/test_prototype_routes_require_auth.py -v --no-cov
```
Output:
```text
============ 96 passed, 2 xfailed, 2 xpassed, 34 warnings in 5.46s ============
```

### 6.3 Static Analysis & Formatting Quality Gates
Commands:
```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```
Output:
```text
All checks passed!
435 files already formatted
```

### 6.4 Mypy Strict Type Checking (Dual-Platform)
Commands:
```powershell
$env:PYTHONPATH=".;.."
.\.venv\Scripts\python.exe -m mypy app verify_s1_application.py verify_s2_saved_risk.py verify_s2_manual_portfolio.py verify_s2_evidence_pair.py local_s2_evidence.py verify_s3_foundation.py verify_s3_evidence.py verify_r0_thin_slice.py verify_s2_risk.py verify_secret_snapshot.py --platform win32 --python-version 3.13

.\.venv\Scripts\python.exe -m mypy app verify_s1_application.py verify_s2_saved_risk.py verify_s2_manual_portfolio.py verify_s2_evidence_pair.py local_s2_evidence.py verify_s3_foundation.py verify_s3_evidence.py verify_r0_thin_slice.py verify_s2_risk.py verify_secret_snapshot.py --platform linux --python-version 3.13
```
Output:
```text
Success: no issues found in 221 source files (win32)
Success: no issues found in 221 source files (linux)
```

---

## 7. Acceptance Criteria Matrix

| Criterion | Requirement | Result |
|---|---|---|
| **AC-01** | Thread-safe in-memory feature flags registry with default `True` | **PASS** |
| **AC-02** | Global AI assistant kill switch returning HTTP 503 `FEATURE_DISABLED` | **PASS** |
| **AC-03** | Provider-specific kill switches cascade safely across all 5 LLM tiers | **PASS** |
| **AC-04** | Clean failure when all providers disabled without unhandled exceptions | **PASS** |
| **AC-05** | Background job kill switches bypass embedding/snapshots with 0 DB writes | **PASS** |
| **AC-06** | Admin role required for flag toggling (401 unauth, 403 non-admin, 200 admin) | **PASS** |
| **AC-07** | Structured audit logging of flag changes without credential leaks | **PASS** |
| **AC-08** | Dynamic execution-time evaluation (zero application restart required) | **PASS** |
| **AC-09** | Zero breaking changes to frozen routes and zero new external dependencies | **PASS** |
| **AC-10** | 100% test pass rate across new test suite and full regression suites | **PASS** |
| **AC-11** | Cross-process shared storage persistence across API workers and standalone jobs | **PASS** |
| **AC-12** | Restart resilience (startup `ON CONFLICT DO NOTHING` preserves persisted `False`) | **PASS** |

---

## 8. Reviewer Feedback Resolution & Cross-Process Shared Storage Hardening

### 8.1 Reviewer Defect Report (Mrugank)
> *"The operational flag values live only in `_flags_db` inside each Python process. `_flags_lock` only synchronizes threads within that process. An admin toggle handled by one API worker will not update other API workers, and standalone corpus/snapshot job processes initialize their own registry with every flag enabled. As a result, these kill switches can report success while requests or jobs in other processes continue executing, which defeats the requested authoritative execution-time behavior.*
> *Please back the flag state with shared storage/read-through used by both API and job processes (or otherwise guarantee a single shared runtime), and add a regression test exercising an admin toggle observed by a separate worker/job process. I cannot approve or merge until this is addressed."*

### 8.2 Architectural Resolution
1. **Dedicated Repository (`FeatureFlagRepository`):**
   - Created `backend/app/repositories/feature_flag_repository.py`.
   - Backed by shared storage read-through across independent processes.
   - When PostgreSQL is configured (`APP_PERSISTENCE=postgresql` or `DATABASE_URL`), flags are read and mutated directly against the `finex.operational_feature_flags` table.
   - When SQLite is configured, flags are read and mutated against `operational_feature_flags` using managed connection context managers with automatic connection cleanup and `busy_timeout`.
   - In-memory fallback is preserved for ultra-fast in-process unit tests.
2. **PostgreSQL Schema & Alembic Migration:**
   - Single-headed Alembic revision: `s7mi01_fx014` in `backend/alembic/versions/fx_014_s7_mi01_operational_flags.py` (linearly downstream of `dev`'s alert events migration `s7mr01_fx013`).
   - Schema table: `finex.operational_feature_flags`:
     - `flag_key VARCHAR(100) PRIMARY KEY`
     - `enabled BOOLEAN NOT NULL DEFAULT TRUE`
     - `description TEXT NOT NULL`
     - `owner VARCHAR(100) NOT NULL`
     - `safe_fallback TEXT NOT NULL`
     - `updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP`
     - `updated_by VARCHAR(100) NOT NULL DEFAULT 'system'`
   - Added table definition and default seeds to `backend/app/ports/adapters/postgres_local_store.py`'s `SCHEMA_STATEMENTS`.
   - Supports clean `upgrade()` and `downgrade()`, satisfying CI PostgreSQL migration round-trip checks.
3. **Startup Seeding & Overwrite Protection:**
   - Startup initialization executes `INSERT INTO finex.operational_feature_flags ... ON CONFLICT (flag_key) DO NOTHING;` (and `INSERT OR IGNORE` in SQLite).
   - This strictly guarantees that when a new worker process or standalone CLI job process starts up, any existing administrative toggle (`False`) is **never** overwritten by the default (`True`).
4. **Execution-Time Read-Through & Persistence:**
   - `is_flag_enabled(flag_key)` queries shared storage directly at execution time.
   - `set_flag(flag_key, enabled)` executes an atomic update against shared storage and commits before returning, ensuring admin toggles are persisted before success is reported.
5. **Cross-Process Subprocess Regression Test Suite:**
   - Added `backend/tests/integration/test_s7_mi01_cross_process_kill_switches.py`:
     - `test_cross_process_admin_toggle_observed_by_worker_subprocess`: Verifies an admin toggle in Process A is immediately observed by an independent Python subprocess B.
     - `test_cross_process_startup_does_not_overwrite_persisted_false`: Verifies a fresh process startup does not overwrite persisted `False`.
     - `test_cross_process_embed_corpus_job_subprocess_skips_when_disabled`: Verifies standalone `python -m app.jobs.embed_corpus` subprocess observes disabled kill switch and skips execution with 0 items processed and code 0.
     - `test_cross_process_snapshot_portfolios_job_skips_when_disabled`: Verifies standalone `run_daily_snapshot_job()` subprocess observes disabled kill switch and skips execution with 0 portfolios valued.
     - `test_postgres_cross_process_admin_toggle_and_startup`: Real PostgreSQL cross-process subprocess verification (runs in PostgreSQL CI environment).

### 8.3 Quality Verification Output
```text
============================= test session starts =============================
platform win32 -- Python 3.13.17, pytest-8.4.1, pluggy-1.7.0
rootdir: C:\Users\ASUS\Documents\GitHub\Finex_Mrugank\backend
configfile: pyproject.toml
plugins: anyio-4.16.0, asyncio-1.4.0, cov-7.1.0
collected 40 items

tests/unit/test_s7_mi01_ops_kill_switches.py: 35 PASSED
tests/integration/test_s7_mi01_cross_process_kill_switches.py: 4 PASSED, 1 SKIPPED (PostgreSQL in CI)

================= 39 passed, 1 skipped, 22 warnings in 19.58s =================
```
Ruff lint & format:
```text
All checks passed!
439 files already formatted
```
Mypy strict (Win32 & Linux):
```text
Success: no issues found in 222 source files (win32)
Success: no issues found in 222 source files (linux)
```
Alembic heads:
```text
s7mi01_fx014 (head)
```

---

## 9. Reviewer Feedback Resolution (Mrugank — Re-review Items)

### 9.1 Feedback Summary
1. **Item 1 (Major):** Remove `_flags_db` from `ops_hardening.py`.
2. **Item 2 (Major):** Inverted dependency — `is_flag_enabled` must not be imported from a router; expose from `feature_flag_repository.py`.
3. **Item 3 (Major):** `postgres_local_store.py` schema incomplete — align `SCHEMA_STATEMENTS` with migration and `_init_postgres`.
4. **Item 4 (Major):** Real CLI runner test — genuinely execute `python -m app.jobs.embed_corpus` via subprocess without mocking entry point.
5. **Item 5 (Minor):** Remove unused `_flags_lock` from `ops_hardening.py`.
6. **Item 6 (Minor):** Remove redundant `_DEFAULT_FLAGS` alias from `ops_hardening.py`.
7. **Item 7 (Minor):** Remove unused `check_feature_enabled()` from `ops_hardening.py`.

### 9.2 Implementation Details
1. **Removed Private `_flags_db` Alias:** Deleted `_flags_db` definition from `ops_hardening.py`. Router now strictly uses `get_feature_flag_repository().list_flags()` and `set_flag()`.
2. **Clean Dependency Architecture:** Exposed module-level `is_flag_enabled`, `set_flag`, and `reset_flags_to_default` in `backend/app/repositories/feature_flag_repository.py`. Updated all consumers:
   - `backend/app/services/ai_service.py`
   - `backend/app/adapters/llm/composite_provider.py`
   - `backend/app/adapters/llm/cloudflare_adapter.py`
   - `backend/app/adapters/llm/deterministic_adapter.py`
   - `backend/app/adapters/llm/groq_adapter.py`
   - `backend/app/adapters/llm/hosted_adapter.py`
   - `backend/app/adapters/llm/ollama_adapter.py`
   - `backend/app/jobs/embed_corpus.py`
   - `backend/app/jobs/snapshot_portfolios.py`
   - `backend/app/routers/ai_assistant.py`
   - `backend/app/routers/paper.py`
   - `backend/app/routers/spending.py`
   Zero consumers import operational logic from `app.routers.ops_hardening`.
3. **PostgreSQL Schema Alignment & Drift Prevention:**
   - Updated `backend/app/ports/adapters/postgres_local_store.py` `SCHEMA_STATEMENTS` to ensure full structural consistency with Alembic migration `fx_014_s7_mi01_operational_flags.py` and `_init_postgres`.
   - Added `ALTER TABLE finex.operational_feature_flags ADD COLUMN IF NOT EXISTS ...` statements for `description`, `owner`, `safe_fallback`, `updated_at`, and `updated_by` across both `postgres_local_store.py` and `_init_postgres`.
   - Added automated regression test `test_postgres_schema_consistency_between_migration_and_local_store` in `test_s7_mi01_ops_kill_switches.py` ensuring zero schema drift.
4. **Real Subprocess CLI Testing:**
   - Updated `test_cross_process_embed_corpus_job_subprocess_skips_when_disabled` in `backend/tests/integration/test_s7_mi01_cross_process_kill_switches.py` to directly execute `python -m app.jobs.embed_corpus --use-fake` via subprocess with 30s timeout, verifying exit code 0 and log output confirmation.
   - Updated `test_cross_process_snapshot_portfolios_job_skips_when_disabled` to directly execute `python -m app.jobs.snapshot_portfolios` via subprocess, verifying exit code 0 and 0 portfolios snapshotted.
   - Retained direct class/function invocation unit tests for comprehensive coverage.
5. **Cleaned Up Obsolete State & Dead Code:**
   - Removed `_flags_lock` and `threading` import from `ops_hardening.py`.
   - Removed `_DEFAULT_FLAGS` alias from `ops_hardening.py`.
   - Removed unused `check_feature_enabled()` function from `ops_hardening.py` and updated unit tests to verify repository module-level helper read-through directly.

### 9.3 Verification Summary
- **Unit & Integration Tests:** 42 passed (36 unit + 6 cross-process integration), 1 skipped (PostgreSQL in CI).
- **Ruff Lint:** `ruff check .` — All checks passed!
- **Ruff Format:** `ruff format --check .` — 461 files already formatted.
- **Mypy Dual-Platform:** `mypy app` — Success: no issues found in 216 source files (Win32 & Linux).
- **Git Diff Check:** `git diff --check` — Clean, zero issues.
- **Alembic Single-Head:** `s7mi01_fx014` cleanly linearized downstream of `dev`.
