# S8-LI02: Privacy export and delete end-to-end

## Scope

The authenticated privacy flow is covered from explicit export confirmation
through bundle download and account-data deletion. The end-to-end regression
uses a temporary SQLite database with account, goal, and learning records for
two users. It checks that the bundle contains only the requesting user's data,
does not contain password verifier hashes, and cannot be downloaded by another
user. It then deletes the owner's rows and verifies the other user's records
remain. The existing PostgreSQL erasure-ordering test remains part of the
focused regression set.

The SQLite registry now uses the `PrivacyRegistry` instance's configured
database path for both export and deletion, matching its persistence settings.
Credential verifier columns (`password_hash`, `hashed_password`) are omitted
from portable exports.

## Verification

Run from `backend`:

```powershell
python -m ruff check .
python -m ruff format --check .
python -m pytest -q tests/integration/test_s8_li02_privacy_e2e.py tests/unit/test_s6_li01_privacy_registry.py tests/contract/test_s5_mr02_learning_api.py tests/db/test_s6_li01_privacy_delete.py --no-cov
```

Results on 2026-12-02 with Python 3.11.3:

- Ruff check: passed.
- Ruff format: passed (483 files).
- Focused privacy regression: 16 passed, 1 skipped in 15.45 seconds.
- The skipped test is the PostgreSQL-only erasure-ordering test because no
  `DATABASE_URL` was configured in this environment.

No database migration was needed. The focused test data and database live in
pytest's temporary directory; no production or shared database was modified.
