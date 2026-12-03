# S8-PA02 evidence

## Scope

This evidence record covers documentation for provider limits, data freshness,
known limitations, disclaimers, and operator runbooks for Sprint 8 task
`S8-PA02`.

## Deliverables

- `docs/market-data/provider-limits-and-freshness.md`
- `docs/runbooks/provider-and-data-freshness.md`
- `Sprint_Deliverables/Sprint-8_Final_Release_Handover/S8-PA02_Provider_Limits_Freshness_Runbooks/README.md`
- Sprint 8 index link in
  `Sprint_Deliverables/Sprint-8_Final_Release_Handover/README.md`

## Implementation review

Reviewed source and configuration surfaces:

- `backend/app/adapters/market_data_adapter.py`
- `backend/app/adapters/yfinance_adapter.py`
- `backend/app/services/market_service.py`
- `backend/app/ports/market_data_port.py`
- `backend/app/adapters/llm/__init__.py`
- `backend/app/adapters/llm/composite_provider.py`
- `backend/app/config/settings.py`
- `backend/.env.example`
- `docs/market-data/providers.md`
- `docs/runbooks/s8-mr02-backup-restore.md`

## Review follow-up

- Cloudflare Workers AI remains configured in code, but the configured
  `@cf/google/gemma-3-12b-it` model is explicitly documented as unverified
  against the current official catalog. No runtime provider model or flag was
  changed.
- The task README's three relative links were corrected and checked to resolve
  to the provider reference, runbook, and evidence file.
- Provider response/freshness documentation distinguishes the rich
  `MarketQuoteResponse` used by paper trading from compatibility `MarketQuote`,
  including the positive-fallback-on-`UNAVAILABLE` case.
- The runbook now gives authenticated, read-only feature-flag inspection,
  admin-only audited disable instructions, safe local/remote API-origin rules,
  local and deployment log locations, expected provider/fallback signals, and
  explicit observability limitations.

## Acceptance mapping

| Criterion | Evidence |
| --- | --- |
| Provider limits documented | Provider and limit table names upstream and repository-level limits. |
| Data freshness documented | Timestamp, stale flag, cache TTL, stale TTL, and source limitations are explicit. |
| Known limitations documented | Fixture-only market behavior, canonical contract gaps, and process-local limits are listed. |
| Disclaimers documented | Educational use, no financial advice, no brokerage, and no implied license are explicit. |
| Operator runbooks documented | LLM, market, quota, API-limit, escalation, and recovery procedures are included. |
| Application contracts unchanged | Documentation-only task; no route or migration changes. |

## Quality commands

Repository-standard command:

```powershell
cd backend
python -m ruff check .
python -m pytest -q
```

Execution recorded on 2026-12-02:

- `python -m ruff check .`: passed, `All checks passed!`.
- `git diff --check`: passed.
- Relative Markdown links in the changed README, provider reference, and
  runbook: all resolved.

### Full backend run

The documented full-suite command was run from `backend` on Windows with the
default PowerShell execution policy:

```powershell
python -m pytest -q --tb=short
```

Result: `47 failed, 4052 passed, 38 skipped, 2 xfailed, 2 xpassed`, 2509
warnings, 83.12% coverage, in `3954.01s`. This run was before the two stale
S8-MR02 expected-head assertions below were corrected.

Failure inventory:

- **45 PowerShell launcher tests** failed because child Windows PowerShell
  subprocesses failed before exercising their script scenarios under the
  effective `Restricted` policy. Representative full-run errors state
  `cannot be loaded because running scripts is disabled on this system`;
  dependent assertions then report missing launcher output/files.
  `Get-ExecutionPolicy` returned `Restricted`; every policy scope was
  `Undefined`.
  - `tests/test_local_launcher_boundary.py`:
    `test_local_launcher_rejects_nonloopback_before_starting_python[0.0.0.0]`,
    `[192.168.0.15]`, `[example.com]`, and
    `test_launcher_dry_run_disables_forwarded_peer_trust_and_access_logs`.
  - `tests/unit/test_owned_s2_acceptance_launcher.py`:
    `test_missing_python_fails_before_native_execution`,
    `test_explicit_node_is_not_silently_ignored_before_proof`, and
    `test_all_native_slices_run_serially_fail_closed_and_restore_process_options`
    for each `seeded` value `False` and `True` and each fault value
    `none`, `native_failure`, `failed_report`, `string_success`, `wrong_mode`,
    `dirty_checkout`, `failed_checks`, `unclean`, `missing_cleanup`,
    `wrong_sha`, `wrong_corpus_sha`, `wrong_tree`, `wrong_digest`,
    `missing_corpus`, `malformed_report`, and `passive_guard_failure`.
  - `tests/unit/test_s1_acceptance_launcher.py`:
    `test_absent_process_options_are_absent_after_success_or_failure[False]`,
    `test_present_process_options_keep_exact_values_after_success_or_failure[False]`,
    `test_node_override_alone_is_not_silently_ignored`,
    `test_preflight_error_is_an_unformatted_exception_message`,
    `test_missing_python_fails_before_git_or_native_proof`,
    `test_npm_override_requires_explicit_existing_node_before_proof`, and
    `test_component_typo_cannot_silently_skip_client_validation`.

- **2 stale Alembic-head assertions** expected `s7mr01_fx013`, while
  `python -m alembic heads` reports the single current head as
  `s7mi01_fx014`:
  `tests/integration/test_s8_mr02_rehearsal.py::test_rehearsal_restores_one_user_and_records_timings`
  and
  `tests/unit/test_s8_mr02_rehearsal.py::test_alembic_graph_has_the_locked_single_head`.
  Both test expectations are corrected to the actual single head; no migration
  or runtime behavior changed.

### Focused rerun

The former-failure test files were rerun with a process-only PowerShell bypass
and without the full-suite coverage threshold:

```powershell
$prior = $env:PSExecutionPolicyPreference
$env:PSExecutionPolicyPreference = 'Bypass'
Push-Location backend
try {
    python -m pytest -q --no-cov tests/test_local_launcher_boundary.py tests/unit/test_owned_s2_acceptance_launcher.py tests/unit/test_s1_acceptance_launcher.py tests/integration/test_s8_mr02_rehearsal.py tests/unit/test_s8_mr02_rehearsal.py
} finally {
    Pop-Location
    if ($null -eq $prior) {
        Remove-Item Env:\PSExecutionPolicyPreference -ErrorAction SilentlyContinue
    } else {
        $env:PSExecutionPolicyPreference = $prior
    }
}
```

Result: `56 passed, 5 failed, 3 skipped`. The five remaining failures timed out
waiting for PowerShell output pipes (15- or 30-second test timeout); in the
isolated `malformed_report` case, the PowerShell process had return code 0 but a
pipe reader was still open. Exact timed-out cases:

- `tests/unit/test_owned_s2_acceptance_launcher.py::test_all_native_slices_run_serially_fail_closed_and_restore_process_options[True-malformed_report]`
- `tests/unit/test_owned_s2_acceptance_launcher.py::test_all_native_slices_run_serially_fail_closed_and_restore_process_options[True-passive_guard_failure]`
- `tests/unit/test_s1_acceptance_launcher.py::test_absent_process_options_are_absent_after_success_or_failure[False]`
- `tests/unit/test_s1_acceptance_launcher.py::test_absent_process_options_are_absent_after_success_or_failure[True]`
- `tests/unit/test_s1_acceptance_launcher.py::test_present_process_options_keep_exact_values_after_success_or_failure[False]`

The focused command therefore does not establish a fully passing backend suite.
The two stale migration assertions are among the passing focused cases; the
remaining PowerShell timeouts are recorded as unresolved test-runner failures,
not marked as product defects or silently waived.
