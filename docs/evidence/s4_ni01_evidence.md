# S4-NI01 Verification Evidence

- **Task ID:** `S4-NI01`
- **Sprint:** Sprint 4: Predictive risk, retirement, digital twin / Simulated Orders, Cash Ledger & Goals (Milestone #5)
- **Assignee:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Mitali (`@mitali2701`)
- **Base Branch:** `dev` (`fc7f8cc`)
- **Feature Branch:** `feature/s4-ni01`
- **Pull Request:** [#178](https://github.com/Mrugankkakade17-svg/Finex/pull/178) (`Closes #69`)
- **Pre-requisites:** `S4-PA01` (#64 / PR #175 merged at `5995b78`)

---

## 1. Implementation Summary

1. **[frontend-react/src/pages/SimulationsPage.tsx](../../frontend-react/src/pages/SimulationsPage.tsx)**
   - Implemented `SimulationsPage` aligned directly with `S4-PA01` (`backend/app/routers/simulations.py`, `backend/app/schemas/simulation.py`) and `S4-MI01` (`ai/simulation/monte_carlo.py`).
   - **Always-Visible Assumptions Panel (`data-testid="assumptions-panel"`):** Unconditionally rendered across initial loading, error, warning, empty, validation-error, chart, and table states. Displays active model (`Seeded GBM` with `continuous` or `annual_discrete` compounding), deterministic seed / `actual_seed`, path count, steps per year, drift/volatility, capital/step flow, nominal/frictionless scope flags, zero-volatility closed-form oracle formula, `assumptions`, `limitations`, and `disclaimer`.
   - **Recharts Percentile Fan Chart & Accessible Table Alternative:** Renders `p10–p90` outer range band (`outerBand`), `p25–p75` interquartile band (`innerBand`), `p50` median curve, and zero-volatility closed-form oracle curve (`theoretical`) via Recharts `ComposedChart`, paired with a `Chart View` / `Table View` toggle (`data-testid="toggle-fan-view"`) rendering a semantic percentile table (`data-testid="simulation-percentile-table"`).
   - **Verified `S4-PA01` API Client (`createSimulationsApi`):** Uses `finexApiClient` and `getActivePlatformBearerToken` with `AbortController` timeout/cancellation handling across:
     - `GET /api/v1/capabilities`
     - `GET /api/v1/simulations?limit=20`
     - `POST /api/v1/simulations` (`SimulationRunRequest` with exact `extra="forbid"` fields)
     - `GET /api/v1/simulations/{run_id}`
     - `DELETE /api/v1/simulations/{run_id}`
   - **Stale-Response Protection & Delete Fallback Handling (PR #178 Review Fixes):**
     - Added monotonic request sequencing (`activeRunRequestSeqRef`) across `loadInitialData`, `handleRunSimulation`, `handleLoadRun`, and `handleDeleteRun` fallback loads so an out-of-order/stale historical `getRun` response cannot overwrite a more recently selected run or clear its loading indicator.
     - Updated `handleDeleteRun` to separate deletion failure handling from fallback-loading failure handling: once `deleteRun` succeeds, the deleted run is removed from `savedRuns` and `activeRun` is cleared immediately (`setActiveRun(null)`); if fetching the next saved run fails, a dedicated warning banner (`data-testid="simulations-warning"`) is shown instead of misreporting a deletion error or leaving deleted data visible.
   - **Shared UI States & Analytical Guardrails:** Reuses `CapabilityBanner` (`ANALYTICAL`), `LoadingState`, `EmptyState`, and `ErrorState`, plus strict client-side validation matching `MonteCarloConfig` bounds (including the `10,000,000` matrix-element workload guard) and scenario presets.
   - Modified **zero** existing files (`Verified Existing (V): None`).

2. **[frontend-react/src/pages/SimulationsPage.test.tsx](../../frontend-react/src/pages/SimulationsPage.test.tsx)**
   - Added 10 unit, component, and HTTP-contract tests covering:
     - Exact fraction conversion to `SimulationRunRequest`
     - Boundary validation & `10,000,000` matrix-element limit enforcement
     - Zero-volatility closed-form oracle math (`continuous` & `annual_discrete`) and fan-chart band construction
     - Always-visible assumptions panel across loading, 503 error, retry, and empty states
     - Saved run detail loading, Recharts `ComposedChart` rendering, and accessible table toggle
     - Submitting a new simulation, validation error preservation, preset selection, and saved run deletion
     - `createSimulationsApi` Bearer token forwarding to `POST /api/v1/simulations` and 404 cross-user isolation error handling
     - Loading an alternate saved run into form/assumptions and handling 401 authentication errors
     - **Regression test:** Ignoring stale slow `getRun` response when a newer historical run is loaded rapidly (`handleLoadRun` race condition)
     - **Regression test:** Immediately clearing deleted active run state and displaying `simulations-warning` (not `simulations-error`) when fallback run loading fails after successful deletion (`handleDeleteRun`)

---

## 2. Verification Commands & Observed Results

Executed in `C:\Users\Nilisha\Downloads\FinEx-s4-ni01\frontend-react`:

```powershell
$env:CI = "true"
npx.cmd tsc --noEmit
npm.cmd test -- --watchAll=false
npm.cmd run build
```

- **TypeScript type check (`npx.cmd tsc --noEmit`):**
  - Exited with code `0` (zero errors).
- **Full Jest test suite (`npm.cmd test -- --watchAll=false`):**
  - `Test Suites: 42 passed, 42 total`
  - `Tests: 894 passed, 894 total`
  - `Snapshots: 0 total`
  - `Time: 49.874 s`
- **CI Production build (`CI=true npm.cmd run build`):**
  - `Compiled successfully.`
  - `259.63 kB  build\static\js\main.61a22bb4.js`
  - `7.19 kB    build\static\css\main.d3edfb0d.css`
