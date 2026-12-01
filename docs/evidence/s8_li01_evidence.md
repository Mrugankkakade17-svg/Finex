# S8-LI01 Evidence: Authorization Matrix

**Branch:** `feature/s8-li01`
**Issue:** #104
**Pull request:** #200

## Review feedback addressed

- Every registered method/path is explicitly classified as public, user-authenticated, or
  admin-only. The inventory test compares that classification with FastAPI's registered routes
  and OpenAPI operations so a route addition or removal fails the test until reviewed.
- The matrix probes every classified route as anonymous, User A, User B, and admin. It checks
  expected authorization denials and documented success status codes rather than treating any
  response other than 401/403 as success.
- Per-actor local sessions and owned resources are prepared for local portfolio/watchlist and
  paper-ledger operations. The authenticated paper and digital-twin routes use the existing
  in-memory paper repository test helper; market history and production watchlist checks use
  isolated test fixtures.
- Isolation tests prove ownership through returned data and mutation effects: User A's goal and
  profile are not readable or mutable by User B; User A and B have distinct consent histories;
  User B's consent revocation leaves User A's consent active; spending corrections, alerts,
  watchlists, and portfolios remain owner-scoped.
- Goal setup now fails the test on creation/schema errors. It verifies User A reads the seeded
  goal and User B receives 404; it does not skip.
- Admin checks assert exact 200/201 responses and verify feature-flag/signoff effects.

## Route inventory

| Policy | Operations |
|---|---:|
| Public | 33 |
| User-authenticated | 124 |
| Admin-only | 2 |
| **Total classified and exercised** | **159** |

All four actors are exercised against each of the 159 method/path pairs. The route-inventory
assertion requires exact equality between the registered/OpenAPI route set and the policy map.

## Validation

Commands run from `backend`:

```text
python -m pytest tests/security/test_s8_li01_auth_matrix.py -k every_route -q --no-cov
159 passed, 54 deselected

python -m pytest tests/security/ --no-cov -q
264 passed, 2 xfailed, 2 xpassed

python -m ruff check tests/security/test_s8_li01_auth_matrix.py
All checks passed!
```

The xfailed/xpassed cases are pre-existing security-suite expectations; no test failures remain.
