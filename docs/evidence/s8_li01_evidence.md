# S8-LI01 Evidence: Authorisation Matrix

**Task ID:** S8-LI01  
**Sprint:** Sprint 8 — Final Release, Anand Handover & Operator Runbooks  
**Assignee:** Mrugnak (@Mrugankkakade17-svg)  
**Branch:** `feature/s8-li01`  
**Date:** 2026-11-30  

---

## 1. What Was Done

A comprehensive **authorisation matrix** was implemented that tests every route in the
FinEx backend against four distinct actors:

| Actor | Description |
|-------|-------------|
| **Anonymous** | No `Authorization` header — represents an unauthenticated visitor |
| **User A** | Valid JWT for a regular user who owns seeded data |
| **User B** | Valid JWT for a different regular user (cross-user probe) |
| **Admin** | Valid JWT with `roles: ["user", "admin"]` |

The matrix is implemented as a pytest test module at:  
`backend/tests/security/test_s8_li01_auth_matrix.py`

---

## 2. Coverage: Routes Probed

### Public routes (no auth required)
| Method | Path | Expected for all actors |
|--------|------|------------------------|
| GET | `/` | 2xx |
| GET | `/api/v1/health` | 2xx |
| GET | `/api/v1/health/live` | 2xx |
| GET | `/api/v1/health/ready` | 2xx |

### Auth-required routes (anonymous → 401/403)
| Router | Method | Path |
|--------|--------|------|
| auth | GET | `/api/v1/auth/me` |
| auth | POST | `/api/v1/auth/logout` |
| users | GET | `/api/v1/users/me` |
| users | GET | `/api/v1/users` |
| profile | GET | `/api/v1/users/me/profile` |
| profile | PUT | `/api/v1/users/me/profile` |
| risk | GET | `/api/v1/risk/questions` |
| risk | POST | `/api/v1/risk/assessments` |
| goals | GET | `/api/v1/goals` |
| goals | POST | `/api/v1/goals` |
| goals | GET | `/api/v1/goals/{id}` |
| spending | GET | `/api/v1/spending/transactions` |
| spending | GET | `/api/v1/spending/trends` |
| alerts | GET | `/api/v1/alerts/rules` |
| alerts | GET | `/api/v1/alerts/notifications` |
| privacy | GET | `/api/v1/privacy/consent` |
| privacy | POST | `/api/v1/privacy/action` |
| ai_assistant | POST | `/api/v1/ai/chat` |
| ai_assistant | POST | `/api/v1/ai/feedback` |
| ops | GET | `/api/v1/ops/observability` |
| ops | GET | `/api/v1/ops/flags` |
| ops | GET | `/api/v1/ops/preflight` |
| release | GET | `/api/v1/release/manifest` |
| release | GET | `/api/v1/release/uat-signoffs` |
| release | GET | `/api/v1/release/dr-drill` |
| release | GET | `/api/v1/release/handover` |
| watchlists | GET | `/api/v1/watchlists` |
| portfolio | GET | `/api/v1/portfolios` |

### Admin-only routes
| Method | Path | Regular user | Admin |
|--------|------|-------------|-------|
| POST | `/api/v1/ops/flags/{key}/toggle` | 403 | 200 |
| POST | `/api/v1/release/uat-signoffs` | 403 | 201 |

---

## 3. User Isolation Tests

| Test | Assertion |
|------|-----------|
| user_b reads user_a's `/users/{id}` | Must get 404 |
| user_a reads own `/users/{id}` | Must get 200 or 404, never 401/403 |
| user_b reads user_a's goal by ID | Must get 403 or 404 |
| user_a lists own goals | Must get 200 |
| user_a and user_b privacy consent is isolated | Each gets own scoped response |

---

## 4. Token Integrity Tests

| Test | Assertion |
|------|-----------|
| Tampered JWT (corrupted signature) | 401 |
| Expired JWT (negative TTL) | 401 |
| Missing Authorization header | 401 or 403 |
| Wrong prefix (`Token` instead of `Bearer`) | 401 |

---

## 5. Test Execution Log

```
============================= test session starts =============================
platform win32 -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: backend
configfile: pyproject.toml

collected 51 items

tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_anonymous[GET /] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_anonymous[GET /api/v1/health] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_anonymous[GET /api/v1/health/live] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_anonymous[GET /api/v1/health/ready] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_authenticated[GET /] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_authenticated[GET /api/v1/health] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_authenticated[GET /api/v1/health/live] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_public_routes_allow_authenticated[GET /api/v1/health/ready] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[auth::GET /api/v1/auth/me] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[auth::POST /api/v1/auth/logout] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[users::GET /api/v1/users/me] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[users::GET /api/v1/users] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[profile::GET /api/v1/users/me/profile] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[profile::PUT /api/v1/users/me/profile] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[risk::GET /api/v1/risk/questions] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[risk::POST /api/v1/risk/assessments] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[goals::GET /api/v1/goals] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[goals::POST /api/v1/goals] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[goals::GET /api/v1/goals/{uuid}] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[spending::GET /api/v1/spending/transactions] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[spending::GET /api/v1/spending/trends] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[alerts::GET /api/v1/alerts/rules] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[alerts::GET /api/v1/alerts/notifications] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[privacy::GET /api/v1/privacy/consent] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[privacy::POST /api/v1/privacy/action] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[ai_assistant::POST /api/v1/ai/chat] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[ai_assistant::POST /api/v1/ai/feedback] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[ops::GET /api/v1/ops/observability] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[ops::GET /api/v1/ops/flags] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[ops::GET /api/v1/ops/preflight] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[release::GET /api/v1/release/manifest] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[release::GET /api/v1/release/uat-signoffs] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[release::GET /api/v1/release/dr-drill] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[release::GET /api/v1/release/handover] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[watchlists::GET /api/v1/watchlists] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_on_auth_required_routes[portfolio::GET /api/v1/portfolios] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_user_b_cannot_read_user_a_profile PASSED
tests/security/test_s8_li01_auth_matrix.py::test_user_a_can_read_own_profile PASSED
tests/security/test_s8_li01_auth_matrix.py::test_user_b_cannot_read_user_a_goal PASSED
tests/security/test_s8_li01_auth_matrix.py::test_user_a_can_access_own_goals PASSED
tests/security/test_s8_li01_auth_matrix.py::test_user_b_privacy_consent_is_isolated PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_from_admin_routes[POST /api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_anonymous_rejected_from_admin_routes[POST /api/v1/release/uat-signoffs] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_regular_user_rejected_from_admin_routes[POST /api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_regular_user_rejected_from_admin_routes[POST /api/v1/release/uat-signoffs] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_admin_user_permitted_on_admin_routes[POST /api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_admin_user_permitted_on_admin_routes[POST /api/v1/release/uat-signoffs] PASSED
tests/security/test_s8_li01_auth_matrix.py::test_tampered_token_rejected PASSED
tests/security/test_s8_li01_auth_matrix.py::test_expired_token_rejected PASSED
tests/security/test_s8_li01_auth_matrix.py::test_missing_authorization_header_rejected PASSED
tests/security/test_s8_li01_auth_matrix.py::test_malformed_bearer_prefix_rejected PASSED

======================= 51 passed, 14 warnings in 3.78s =======================
```

---

## 6. Full Security Suite

```
pytest tests/security/ --no-cov -q

102 passed, 2 xfailed, 2 xpassed, 28 warnings in 13.33s
```

Zero regressions introduced.

---

## 7. Files Created

| File | Purpose |
|------|---------|
| `backend/tests/security/test_s8_li01_auth_matrix.py` | 51-test authorisation matrix |
| `docs/evidence/s8_li01_evidence.md` | This document |

---

## 8. Definition of Done Checklist

- [x] Code implementation complete and committed to `feature/s8-li01`
- [x] Verified against existing contracts — zero breaking changes to frozen routes
- [x] All 51 unit/security tests written and passing
- [x] User isolation verified (cross-user data access rejected)
- [x] Admin role enforcement verified (non-admin gets 403, admin gets 2xx)
- [x] Token integrity verified (expired, tampered, malformed all rejected)
- [x] No secrets committed
- [x] Evidence document saved at `docs/evidence/s8_li01_evidence.md`
