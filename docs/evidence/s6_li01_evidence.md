# S6-LI01 Privacy Registry Evidence

## Task

- **Task:** S6-LI01
- **Issue:** #91
- **Feature branch:** `feature/s6-li01`
- **Target branch:** `dev`
- **Reviewer:** @Mrugankkakade17-svg

## Implementation

- Added the authoritative user-table registry in
  `backend/app/services/privacy_registry.py`.
- Updated `backend/app/routers/privacy.py` to export and hard-delete registered
  principal-owned SQLite and PostgreSQL data.
- Preserved existing privacy endpoint response shapes and explicit confirmation
  requirements.

## Verification

Commands run from `backend/`:

- `python -m ruff check app/services/privacy_registry.py app/routers/privacy.py tests/unit/test_s6_li01_privacy_registry.py --fix`
  - Passed after import ordering was corrected.
- `python -m pytest -q --no-cov tests/unit/test_s6_li01_privacy_registry.py tests/unit/test_s1_mr05_ops_release_privacy.py`
  - 35 passed.
- `python -m pytest -q --no-cov tests/unit/test_s6_li01_privacy_registry.py tests/unit/test_s1_mr05_ops_release_privacy.py tests/contract/test_s5_mr02_learning_api.py`
  - 46 passed.
- `python -m ruff check .`
  - Passed.
- `python -m pytest -q`
  - 3,591 passed, 31 skipped, 49 failed.
  - The 49 failures were outside the privacy implementation:
    - PowerShell execution-policy/launcher boundary tests on Windows.
    - Existing native acceptance launcher and local-schema harness failures.
  - Coverage: 82.92%, above the 70% threshold.

## Acceptance verification

- Migration source inspection found 30 direct `user_id` migration tables in the
  merged Sprint 7 graph, including `alert_events`.
- Every discovered migration table is present in `USER_TABLES`.
- A synthetic unregistered migration-table test raises `RuntimeError`.
- SQLite export/delete tests confirm user isolation and no remaining rows for the deleted principal.

## Reviewer-requested PostgreSQL deletion fix

- Moved `paper_accounts` ahead of `paper_positions`, `paper_orders`, and
  `paper_ledger` in the registry. Since PostgreSQL deletion traverses the
  registry in reverse, restrictive-FK child rows are deleted before their
  parent account.
- Added
  `backend/tests/db/test_s6_li01_privacy_delete.py`, which creates dependent
  account, position, order, and ledger rows, verifies deletion removes them and
  the target user, and confirms a second user's rows remain.
- `python -m ruff check app\services\privacy_registry.py tests\db\test_s6_li01_privacy_delete.py`
  - Passed.
- `python -m ruff format --check app\services\privacy_registry.py tests\db\test_s6_li01_privacy_delete.py`
  - Passed; both files already formatted.
- `python -m pytest -q --no-cov tests\db\test_s6_li01_privacy_delete.py tests\unit\test_s6_li01_privacy_registry.py`
  - 4 passed, 1 skipped. The PostgreSQL regression was skipped locally because
    no `DATABASE_URL` is configured; the PostgreSQL CI test passed on commit
    `4982fda`.
- `python -m pytest -q tests\db\test_s6_li01_privacy_delete.py tests\unit\test_s6_li01_privacy_registry.py`
  - Tests passed with the same 1 PostgreSQL skip, but the targeted run exited
    nonzero because repository coverage settings enforce a 70% threshold on
    this small subset. The `--no-cov` rerun passed.
