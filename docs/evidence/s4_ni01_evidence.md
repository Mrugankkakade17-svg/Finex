# S4-NI01 Verification Evidence

- **Task ID:** `S4-NI01`
- **Sprint:** Sprint 4: Predictive risk, retirement, digital twin / Simulated Orders, Cash Ledger & Goals (Milestone #5)
- **Assignee:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Mitali (`@mitali2701`)
- **Pre-requisites:** `S4-PA01` (#64) (Backend simulation routes `/api/v1/simulations/*` and saved runs)

## 1. Summary of Changes

1. **[frontend-react/src/pages/SimulationsPage.tsx](../../frontend-react/src/pages/SimulationsPage.tsx)**
   - Created `SimulationsPage` with `ANALYTICAL` capability badge (`data-testid="simulations-capability-badge"`), analytical disclaimer banner (`data-testid="simulations-disclaimer"`), and footer (`data-testid="simulations-footer"`).
   - Implemented an **always-visible Assumptions Panel** (`data-testid="assumptions-panel"`) that remains mounted and visible across loading, error, empty, validation-error, chart, and table states, displaying model name, seed, path count, return/volatility assumptions, capital/contribution parameters, nominal/fee/tax scope flags, closed-form note, and limitations.
   - Implemented an interactive SVG **Percentile Fan Chart** (`data-testid="simulation-fan-chart"`) rendering `p10–p90` outer band, `p25–p75` interquartile band, `p50` median trajectory, closed-form baseline line, interactive horizon-year scrubber (`#fan-year-scrubber`), and an accessible **Percentile Table** toggle (`data-testid="toggle-percentile-table"` / `data-testid="percentile-table"`).
   - Implemented deterministic seeded Monte Carlo simulation engine (`runDeterministicMonteCarlo`, `computeClosedFormSeries`, `validateSimulationInput`) where identical seeds produce identical results and `volatilityPct === 0` equals exact closed-form monthly compounding.
   - Added **Stress & Drawdown Scenarios** (`data-testid="stress-scenarios"`) and **Saved Simulation Runs** (`data-testid="saved-runs-panel"`) with loading, empty (`data-testid="saved-runs-empty"` / `data-testid="simulations-empty"`), error/retry (`data-testid="simulations-error"`), and API integration mode (`GET /api/v1/simulations`, `POST /api/v1/simulations/run`, `GET /api/v1/simulations/{runId}`) with Bearer token authorization and user-scoped 401/403/404 handling.
   - Modified **zero** existing files (`Verified Existing (V): None`).

2. **[frontend-react/src/pages/SimulationsPage.test.tsx](../../frontend-react/src/pages/SimulationsPage.test.tsx)**
   - Added 8 unit, component, and API-contract tests covering:
     - Seed reproducibility (identical seeds produce identical outputs)
     - Zero-volatility closed-form parity (`p10 === p25 === p50 === p75 === p90 === deterministic`)
     - Input boundary validation
     - Always-visible assumptions panel during loading, error, empty, validation-error, and table-toggle states
     - Fan chart rendering (`p10-p90`, `p25-p75`, `p50`) and stress scenarios
     - Saved runs persistence in fixture mode
     - Live API integration with `/api/v1/simulations/run`, Bearer header forwarding, empty state, and 404 cross-user isolation error handling.

## 2. Verification Commands & Results

Executed from `frontend-react/`:

```powershell
npm.cmd test -- --watchAll=false src/pages/SimulationsPage.test.tsx
npx.cmd tsc --noEmit
npm.cmd test -- --watchAll=false
npm.cmd run build
```

### Observed Output

- **Targeted `SimulationsPage` suite (`npm.cmd test -- --watchAll=false src/pages/SimulationsPage.test.tsx`):**
  - `Test Suites: 1 passed, 1 total`
  - `Tests: 8 passed, 8 total`
  - `Time: 5.523 s`
- **TypeScript type check (`npx.cmd tsc --noEmit`):**
  - Exited with code `0` (no errors).
- **Full Jest test suite (`npm.cmd test -- --watchAll=false`):**
  - `Test Suites: 26 passed, 26 total`
  - `Tests: 781 passed, 781 total`
  - `Snapshots: 0 total`
  - `Time: 35.14 s`
- **Production build (`npm.cmd run build`):**
  - `Compiled successfully.`
  - `build/static/js/main.f0f6a6f3.js` (`101.81 kB` gzip)
  - `build/static/css/main.fc059074.css` (`3.79 kB` gzip)

## 3. Workspace, Git & Prerequisite Notes

- Verified in extracted workspace `Finex-main (4)/Finex-main` (no `.git` directory, no remote configured, and `gh` CLI not installed in this environment).
- Backend `S4-PA01` (#64) routes (`backend/app/routers/simulations.py`) and `recharts` are not present in this extracted archive; `SimulationsPage.tsx` uses a zero-dependency accessible SVG fan chart and includes both `/api/v1/simulations/*` API mode and deterministic seeded fixture mode.
- Before opening the PR targeting `dev` on `https://github.com/Mrugankkakade17-svg/Finex.git`, copy/commit the new files onto branch `feature/s4-ni01` branched from `dev`, verify against the live `S4-PA01` backend endpoints, and assign Mitali (`@mitali2701`) as reviewer.
