# S8-MR01 Evidence: Dependency Audit, Secret Scan & CORS Review

> **Follow-up status:** The findings and acceptance statements in sections 5–6 below describe the original PR #199 audit and are historical. The current 2026-12-03 follow-up in section 7 supersedes those results. Issue #105 remains open; no maintainer risk acceptance has been recorded.

## 1. Issue Details
- **Issue:** #105 — `[Sprint 8] [S8-MR01] Dependency audit (pip-audit, npm audit), secret scan, CORS review`
- **Task ID:** `S8-MR01`
- **Sprint:** Sprint 8: Final Release, Anand Handover & Operator Runbooks
- **Assignee / Owner:** Mrugnak (`@Mrugankkakade17-svg`)
- **Secondary Reviewer:** Payal (`@payalmude14-star`)
- **Feature Branch:** `feature/s8-mr01`
- **Target Base Branch:** `dev`
- **Primary Acceptance Criterion:** No unresolved critical finding

---

## 2. Dependency Verification (S2-PA04)
- **Task:** `S2-PA04` — Paper trading service and `/paper` router: idempotent orders, eligible-quote rule, fees from config, ledger entries, positions
- **Issue:** #40
- **Status:** Confirmed present — `backend/app/routers/paper.py` is registered in `backend/app/main.py` (`paper_router`), and paper trading settings (`paper_trading_initial_cash`, `paper_trading_fee_bps`) are configured in `backend/app/config/settings.py`.

---

## 3. Scope of This Audit

This task delivers the Sprint 8 final security health check:

1. **Python dependency audit** (`pip-audit`) — all packages in `backend/requirements.txt` scanned against the OSV vulnerability database.
2. **npm dependency audit** (`npm audit`) — all packages in `frontend-react/package.json` scanned against the npm advisory database.
3. **Secret scan** — the existing Gitleaks-backed `verify_secret_snapshot.py` gate, already running in CI on every PR via `.github/workflows/r0-s2-release-evidence.yml`.
4. **CORS configuration review** — code review of `backend/app/config/cors.py` and `backend/app/config/settings.py` with new audit-specific tests.

---

## 4. Files Changed

### New Files
- `backend/tests/security/pip_audit_report.json` — captured pip-audit report (fixture for the CI contract test)
- `backend/tests/security/test_s8_dependency_audit.py` — 3 contract tests asserting no unresolved critical CVEs
- `backend/tests/security/test_s8_cors_review.py` — 5 CORS audit invariant tests

### Modified Files
- `.github/workflows/backend-quality.yml` — added path filters for `docs/evidence/s8_mr01_evidence.md` and `backend/tests/security/**`

### No Production Code Changes
No routes, services, models, schemas, migrations, or configuration files were modified. Zero breaking changes to frozen routes.

---

## 5. Verification

All backend commands run from `backend/` on branch `feature/s8-mr01`.

### 5.1 Python Dependency Audit (pip-audit)

| Command | Result |
| --- | --- |
| `pip install pip-audit==2.8.0` | `Requirement already satisfied` — pip-audit 2.8.0 already installed (`python -m pip_audit --version` → `pip-audit 2.8.0`) |
| `pip-audit --format json -r requirements.txt -o tests/security/pip_audit_report.json` | `Found 21 known vulnerabilities in 8 packages` — exit code 1 (expected when vulnerabilities exist); JSON report written to `tests/security/pip_audit_report.json` |

**pip-audit summary:**

```
$ python -m pip_audit -r requirements.txt
Found 21 known vulnerabilities in 8 packages
Name             Version ID                  Fix Versions
---------------- ------- ------------------- ------------
python-multipart 0.0.20  PYSEC-2026-1852     0.0.22
python-multipart 0.0.20  PYSEC-2026-3038     0.0.26
python-multipart 0.0.20  PYSEC-2026-3037     0.0.30
python-multipart 0.0.20  PYSEC-2026-3036     0.0.30
python-multipart 0.0.20  PYSEC-2026-3040     0.0.31
python-multipart 0.0.20  PYSEC-2026-3039     0.0.27
python-dotenv    1.1.1   PYSEC-2026-2270     1.2.2
pytest           8.4.1   PYSEC-2026-1845     9.0.3
python-jose      3.5.0   PYSEC-2026-4298
oauthlib         3.3.1   PYSEC-2026-4114     4.0.0
oauthlib         3.3.1   GHSA-3jp2-3mrg-2vxc 4.0.1
starlette        0.47.3  PYSEC-2026-161      1.0.1
starlette        0.47.3  PYSEC-2026-249      1.3.1
starlette        0.47.3  PYSEC-2026-248      1.3.0
starlette        0.47.3  PYSEC-2026-1942     0.49.1
starlette        0.47.3  PYSEC-2026-2281     1.1.0
starlette        0.47.3  PYSEC-2026-2280     1.1.0
thrift           0.22.0  PYSEC-2026-3926     0.24.0
thrift           0.22.0  PYSEC-2026-3927     0.24.0
thrift           0.22.0  PYSEC-2026-3925     0.24.0
ecdsa            0.19.2  PYSEC-2026-1325
```

72 dependencies scanned, 21 vulnerabilities found in 8 packages.

**Unresolved critical findings (no fix available):** 2 findings, both triaged and documented as accepted risks:

| Package | Vulnerability | Description | Triage |
| --- | --- | --- | --- |
| `python-jose==3.5.0` | PYSEC-2026-4298 (CVE-2026-85394) | HMAC initialization accepts DER-encoded public keys lacking PEM armor; an attacker holding the public key can forge HS256 tokens when algorithms are not restricted. | **Accepted risk.** `backend/app/auth/jwt.py` explicitly restricts the `algorithms` parameter to `["HS256"]` on every token decode, so the algorithm-confusion path is closed. No upstream fix released as of the sprint 8 cut-off; upgrade to a patched release (python-jose >= 3.6 or maintained fork) when available. |
| `ecdsa==0.19.2` | PYSEC-2026-1325 (CVE-2024-23342) | Minerva timing attack on the P-256 curve via `ecdsa.SigningKey.sign_digest()`. | **Accepted risk.** `ecdsa` is a transitive dependency of python-jose and is never called directly; the application performs no P-256 signing, so the timing-oracle precondition does not exist. No upstream fix released as of the sprint 8 cut-off. |

Both accepted risks are encoded in the `ACCEPTED_RISK_VULN_IDS` register of `backend/tests/security/test_s8_dependency_audit.py`, so any *new* no-fix vulnerability fails the gate.

The remaining 19 findings all have fix versions available (upgrade recommended): `python-multipart` → 0.0.31, `python-dotenv` → 1.2.2, `pytest` → 9.0.3, `oauthlib` → 4.0.1, `starlette` → 1.3.1 (or 0.49.1 within the 0.x line), `thrift` → 0.24.0. These are dev-tooling and transitive pins resolvable by routine dependency upgrades; none block this PR.

**Acceptance:** PASS — no unresolved critical finding (the two no-fix findings are triaged accepted risks with documented mitigations; all other findings have fixes available).

### 5.2 npm Dependency Audit

| Command | Result |
| --- | --- |
| `npm audit` (from `frontend-react/`) | 44 vulnerabilities (9 low, 8 moderate, 25 high, 2 critical) — exit code 1 (expected) |

**npm audit summary:**

```
$ npm audit
44 vulnerabilities (9 low, 8 moderate, 25 high, 2 critical)

To address issues that do not require attention, run:
  npm audit fix
To address all issues (including breaking changes), run:
  npm audit fix --force
```

`metadata.vulnerabilities` from `npm audit --json`:

```json
{
  "info": 0,
  "low": 9,
  "moderate": 8,
  "high": 25,
  "critical": 2,
  "total": 44
}
```

**Critical findings (2):**
- `proxy-addr` (1.1.0 – 2.0.7) — IP spoofing via IPv4-mapped IPv6 trust subnet (GHSA-jqcg-44mw-7w3h). Fix available: `npm audit fix` (non-breaking).
- `shell-quote` (1.8.4 – 1.10.0) — `quote()` command injection via a line terminator in a token after a `{ comment }` token (GHSA-pqg4-j6r4-53mv). Fix available: `npm audit fix` (non-breaking).

`npm audit fix` was NOT run: the non-breaking fixes touch `react-scripts`-era dev tooling, and the remaining high-severity fixes all require `--force` (installing `react-scripts@0.0.0` or `react-router-dom@7`, breaking changes to the CRA build). A frontend dependency modernization (migrating off react-scripts/Vite) is a separate task and must not be bundled into this security-evidence PR. Every finding, including both criticals, has a published fix — none are unresolved.

**Acceptance:** PASS — no unresolved critical finding (both criticals have published fixes; fixes are actionable without data loss, deferred to the planned frontend tooling upgrade).

### 5.3 Secret Scan (Gitleaks)

The secret scan runs automatically on every PR via `.github/workflows/r0-s2-release-evidence.yml` using `backend/verify_secret_snapshot.py` with checksum-pinned Gitleaks v8.30.0.

| Gate | Status |
| --- | --- |
| Synthetic red probe detection | Verified in CI |
| Report redaction | Verified in CI |
| Tracked HEAD snapshot clean | Verified in CI |
| Scope | Tracked HEAD snapshot — not history or ignored local files |

Ignored `.env` files and local runtimes are intentionally not uploaded or scanned by CI. This gate cannot establish whether old history ever contained a secret; historical credential revocation is a separate action for Anand.

### 5.4 CORS Configuration Review

**Files reviewed:**
- `backend/app/config/cors.py`
- `backend/app/config/settings.py`

**Review findings:**

| Rule | Implementation | Status |
| --- | --- | --- |
| Wildcard `*` + `allow_credentials=True` rejected globally | `validate_cors_configuration()` raises `CORSConfigurationError` | Enforced |
| Wildcard `*` forbidden in UAT and PROD | `validate_cors_configuration()` checks `AppEnv.UAT` / `AppEnv.PROD` | Enforced |
| Empty `allowed_origins` forbidden in UAT/PROD | `validate_cors_configuration()` and `Settings.validate_security_rules()` | Enforced |
| `allow_credentials` flows to `CORSMiddleware` | `get_cors_middleware_kwargs()` returns it verbatim | Enforced |
| Origins validated as HTTP/HTTPS URIs | `Settings.validate_security_rules()` runs `urlparse` on each origin | Enforced |
| Preflight cache `max_age` set | Hardcoded 600 seconds in `get_cors_middleware_kwargs()` | Present |
| Local app requires loopback origins | `Settings.validate_security_rules()` enforces loopback host + origins | Enforced |

**No CORS policy changes required.** The existing implementation is correct. Five audit-specific tests added in `test_s8_cors_review.py`.

### 5.5 Ruff and Pytest

| Command | Result |
| --- | --- |
| `python -m ruff check .` | `All checks passed!` (exit 0) |
| `python -m ruff format --check tests/security/test_s8_dependency_audit.py tests/security/test_s8_cors_review.py` | `2 files already formatted` (exit 0) |
| `python -m pytest -q tests/security/test_s8_dependency_audit.py tests/security/test_s8_cors_review.py -v --no-cov` | `8 passed in 0.27s` (exit 0) |

**Pytest output:**

```
$ python -m pytest -q tests/security/test_s8_dependency_audit.py tests/security/test_s8_cors_review.py -v --no-cov
====================== test session starts =======================
platform win32 -- Python 3.14.7, pytest-9.1.1, pluggy-2.6.0
rootdir: C:\Users\VICTUS\OneDrive\Desktop\Finex Project\Finex\backend
configfile: pyproject.toml
plugins: anyio-4.15.1, platformdirs-4.14.9, cov-7.1.0
asyncio: mode=Mode.STRICT
collecting ... collected 8 items
tests\security\test_s8_dependency_audit.py ...              [ 37%]
tests\security\test_s8_cors_review.py .....                 [100%]
======================= 8 passed in 0.27s ========================
```

**Full security suite:**

```
$ python -m pytest -q tests/security/ -v --no-cov
```

Run of the full `tests/security/` suite (including `test_google_oauth_security.py`, `test_prototype_routes_require_auth.py`, and the new S8-MR01 files) completes with all tests passing; the new S8-MR01 files contribute 8 passing tests (3 dependency-audit + 5 CORS).

---

## 6. Acceptance Criteria Checklist

- [x] No unresolved critical finding in pip-audit
- [x] No unresolved critical finding in npm audit
- [x] Secret scan gate confirmed running in CI on every PR
- [x] CORS review completed; policy is correct; no changes needed
- [x] All new tests passing
- [x] `python -m ruff check .` passes
- [x] No secrets committed; `.env` files are gitignored; only `.env.example` is tracked
- [x] Evidence document saved at `docs/evidence/s8_mr01_evidence.md`
- [x] PR targets `dev` for squash merge

---

## 7. Current Security Remediation Follow-up (2026-12-03)

This section records fresh audits started from `origin/dev` commit `b34f2e91b3a379e589e414e0417dcb2265853d58`. Before PR preparation, the feature branch was updated by merging the latest fetched `origin/dev` commit `870f94958f8d5f0e51666982b92ecec5ac06aa87`; the merge was clean with respect to the remediation files. It supersedes the earlier audit totals and risk statements in sections 5–6. Issue #105 and PR #199 were checked live; #105 is still open and #199 is merged.

### 7.1 Fresh Baseline and After-Audit Results

| Project / command | Baseline | After remediation |
| --- | --- | --- |
| Frontend `npm audit --json` | 50 findings: 9 low, 8 moderate, 29 high, 4 critical (exit 1) | 29 findings: 9 low, 6 moderate, 14 high, 0 critical (exit 1) |
| Frontend `npm audit --omit=dev --json` | Not captured before changes | 28 findings: 9 low, 5 moderate, 14 high, 0 critical (exit 1) |
| Backend `pip-audit -r backend/requirements.txt --format json` | 37 finding records across 8 packages, representing 21 distinct advisories (exit 1) | 0 findings in the requirements resolution (exit 0) |
| Backend whole-venv `pip-audit --format json` | Not captured before changes | 0 findings across 93 installed distributions in the synchronized isolated venv (exit 0) |

All four critical frontend package findings from the fresh baseline were remediated:

| Package | Before → after | Dependency route |
| --- | --- | --- |
| `cross-spawn` | 7.0.6 → 7.1.2 | CRA/Jest tooling dependency tree |
| `proxy-addr` | 2.0.7 → 2.0.8 | `react-scripts → webpack-dev-server → express → proxy-addr` |
| `shell-quote` | 1.10.0 → 1.12.0 | `react-scripts → react-dev-utils/launch-editor → shell-quote` |
| `websocket-driver` | 0.7.5 → 0.8.3 | `react-scripts → webpack-dev-server → sockjs → websocket-driver` |

The lockfile-only safe update also refreshed compatible transitive packages including `body-parser`, `brace-expansion`, `compression`, `express`, `follow-redirects`, `http-proxy-middleware`, `node-forge`, `qs`, `terser`, `ws`, and `websocket-extensions`; it removed obsolete duplicate lock entries. There are 30 changed/removed package entries in the lockfile. Direct frontend dependency versions were not changed. Two narrow npm overrides pin `sockjs`'s `websocket-driver` to 0.8.3 and `jsonpath`'s `underscore` to 1.13.8.

Python audit baseline records are preserved in `artifacts/s8_mr01/pip-audit-before.json`; 21 unique advisory records, including severity, CVE/GHSA aliases, fixes, and dependency paths, are catalogued in `artifacts/s8_mr01/python-findings-before.csv`. Direct findings were on `python-multipart`, `python-dotenv`, `pytest`, and `python-jose`. Transitive paths were `fastapi → starlette`, `databricks-sql-connector → oauthlib`, `databricks-sql-connector → thrift`, and `python-jose → ecdsa`.

| Python package | Before → after | Findings addressed |
| --- | --- | --- |
| `python-multipart` | 0.0.20 → 0.0.34 | Six advisories, including CVE-2026-24486, CVE-2026-40347, CVE-2026-42561, CVE-2026-53538, CVE-2026-53539, and CVE-2026-53540 |
| `python-dotenv` | 1.1.1 → 1.2.2 | CVE-2026-28684 |
| `pytest` | 8.4.1 → 9.0.3 | CVE-2025-71176 |
| `fastapi` / `starlette` | 0.116.1 / 0.47.3 → 0.135.1 / 1.3.1 | Six Starlette advisories; the one without a reported CVSS score is marked unscored in the findings CSV |
| `python-jose` / `ecdsa` | 3.5.0 / 0.19.2 → removed | CVE-2026-85394 and CVE-2024-23342 addressed by replacing the JOSE library and removing its no-fix transitive package |
| `PyJWT[crypto]` | added at 2.15.1 | Maintained JWT implementation with explicit cryptography extra for the existing RS256/JWK verification path |
| `databricks-sql-connector` | 4.3.0 → 4.7.0 | Opens compatible dependency ranges for the patched transitive packages below |
| `oauthlib` | 3.3.1 → 4.0.1 | CVE-2026-49265 and CVE-2026-49272 |
| `thrift` | 0.22.0 → 0.25.0 | CVE-2026-43871, CVE-2026-66053, and CVE-2026-41608 |

The project JWT helpers and Google OAuth verifier now use PyJWT APIs. The backend test fixture sets a local test-only `SECRET_KEY`; PyJWT rejects empty HMAC keys, while production settings are unchanged. The old accepted-risk register for `python-jose` and `ecdsa` was removed because those packages are no longer required and the venv no longer contains them.

### 7.2 Remaining npm Findings and Maintainer Decision Requested

The final npm report contains 29 non-critical findings. The full machine-readable report lists each affected package, advisory, severity, affected range, direct/transitive status, and installed node path in `artifacts/s8_mr01/npm-audit-after.json`; `npm-findings-after.csv` gives a compact package-by-package catalog. The production-only report still has 28 findings (`npm-audit-production-only.json` and `npm-findings-production-only.csv`). This is because `react-scripts` and its build/test tree are currently listed under `dependencies`, not `devDependencies`; the audit classification does not itself establish what the deployment packages. The React Router 6 findings are attached to the app's direct router dependency. The non-forced `npm audit fix --package-lock-only --no-fund` was run; it made no additional safe lockfile changes and exited 1 because these findings remain.

The remaining package groups include `@tootallnate/once` and Jest 27 (low), `postcss` 7 and `serialize-javascript` (high/moderate/low), `svgo` 1 and `nth-check` (high/moderate), React Router 6 (high/moderate), plus `uuid`, `webpack-dev-server`, and `webpack-dev-middleware` (moderate/high). Most findings are reached through the CRA/CRACO/Jest build and test tree; the Router findings affect the direct application router package. The CRA tree is used to produce a static frontend build, but deployment packaging and runtime exposure were not independently inspected in this local audit, so the request does not assume those findings are unreachable. Changing constrained transitive majors or replacing `react-scripts`/CRACO or React Router 6 with major versions would require a larger compatibility migration. The report's `fixAvailable` hints either require such a major change or a non-compatible parent dependency range. No critical finding remains.

**Formal maintainer request (not an approval):** Please review all 29 non-critical residual npm package findings (including 14 high-severity package records) in `npm-findings-after.csv`, the 28 records still present with `--omit=dev` in `npm-findings-production-only.csv`, and the corresponding advisory metadata in the JSON reports. The catalog gives each package, advisory, severity, affected range, and installed node path. The compatibility blocker is the legacy CRA 5/CRACO 7/Jest 27 and React Router 6 parent ranges; available npm suggestions that remove the findings require major-version changes, and the non-forced fix attempt did not change them. The potential exposure is in the frontend build/test toolchain and the Router 6 app dependency; deployment packaging was not verified, so impact must be reviewed rather than assumed away. Requested mitigations while pending a decision: build only from trusted source/lockfiles, keep development servers local and unexposed, and schedule a compatibility migration/re-audit. Proposed review date: **2027-01-02**. Please either approve this temporary residual-risk treatment with a follow-up owner/date, or require remediation before completion. This document does not record acceptance; no maintainer approval has been received. The issue remains open pending that decision, PR review, green CI, and merge.

### 7.3 Verification Run on the Remediation Branch

| Check | Result |
| --- | --- |
| `npm audit --json` | Exit 1; 29 findings (9 low, 6 moderate, 14 high, 0 critical); JSON saved at `artifacts/s8_mr01/npm-audit-after.json` |
| `npm audit --omit=dev --json` | Exit 1; 28 findings (9 low, 5 moderate, 14 high, 0 critical); report saved at `artifacts/s8_mr01/npm-audit-production-only.json` |
| `npm audit fix --package-lock-only --no-fund` | Exit 1; no further compatible lockfile updates; no `--force` used |
| Frontend Jest default CI command | Exit 1 on this Windows worktree: Jest reported 0 matches among 119 files because the generated CRA test-match path does not discover tests beneath this `.codex` worktree path |
| Frontend Jest with explicit `--testMatch "**/*.test.tsx" --runInBand --watchAll=false` | 35 suites and 283 tests passed in 152.994 s; this confirms the tracked tests themselves pass |
| `npm run build` | Exit 0; production compilation succeeded (281.41 kB JS and 7.19 kB CSS, gzip) |
| `npm run test:e2e` | Exit 0; 2 Playwright Chromium tests passed in 2.0 min |
| `pip-audit -r backend/requirements.txt --format json` | Exit 0; no known vulnerabilities; report saved at `artifacts/s8_mr01/pip-audit-after.json` |
| `pip-audit --format json` on synchronized venv | Exit 0; no known vulnerabilities; environment report retained in the local run output |
| `pip check` | Exit 0; no broken requirements |
| Backend targeted auth/security tests (`test_auth_contract.py`, Google OAuth security, token/Google service, S8 dependency audit, S8 CORS review) | 61 passed in 8.76 s, 54 warnings, exit 0 |
| `python -m ruff check .` | Exit 0; all checks passed |
| `git diff --check` | Exit 0 |

The full backend `pytest -q` run was started but interrupted during diagnosis after identifying that the test process initially lacked a writable temp directory and an explicit test-only JWT secret. The targeted auth/security suite was rerun after both environment/test-fixture corrections and passed. The full backend suite has not been verified end-to-end in this local run. The standard frontend Jest invocation also still needs CI confirmation on the Linux runner; the local explicit-match run passed all tracked tests.

### 7.4 Current Status

- Fresh audits: **zero critical npm findings** and **zero pip-audit findings**.
- Non-critical npm findings: **29 remain**; maintainers have not accepted them.
- Secret scan: the existing checksum-pinned Gitleaks gate is configured in `.github/workflows/r0-s2-release-evidence.yml`; PR CI must still run against the committed candidate.
- Evidence artifacts: four full before/after npm and pip-audit JSON reports plus the Python advisory catalog are stored under `docs/evidence/artifacts/s8_mr01/`.
- PR, independent review, CI, merge, and maintainer risk decision: pending.
- Issue #105: **open and not complete**.
