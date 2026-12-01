# S5-NI02 Chat Page Verification Evidence

**Task:** S5-NI02 - Chat page: citations panel, history, disclaimer, error and fallback state
**Sprint:** Sprint 5: Privacy Resilience & Spending Analytics
**Issue:** [#82](https://github.com/Mrugankkakade17-svg/Finex/issues/82)
**Owner:** Nilisha (@NilishaBhole)
**Secondary reviewer:** Mitali (@mitali2701)
**Base branch:** `dev`
**Feature branch:** `feature/s5-ni02`

## Implementation

- Added persisted-conversation history loading and conversation switching through
  `GET /api/v1/ai/conversations`.
- Added a citations panel that shows the latest answer's source title, section,
  and excerpt.
- Preserved the existing grounded answer, refusal, and disclaimer behavior.
- Added an explicit `Fallback answer used` status for both API responses with
  `safe_fallback_used: true` and client-side network/HTTP failures.
- Added a visible error banner for chat and history failures.
- Added loading and empty states for conversation history.
- Kept chat requests on the existing `finexApiClient` and versioned
  `/api/v1/ai/chat` route.
- Attached the active platform bearer token to chat, conversation-history,
  and conversation-detail requests.
- Refreshes the conversation history after a successful chat response.

## Verification

### Targeted ChatPage tests

Command:

```powershell
cd frontend-react
npm.cmd test -- --watchAll=false --runInBand src/pages/ChatPage.test.tsx
```

Result:

```text
Test Suites: 1 passed, 1 total
Tests:       3 passed, 3 total
Snapshots:   0 total
```

### Full React test suite

Command:

```powershell
cd frontend-react
npm.cmd test -- --watchAll=false --runInBand
```

Result:

```text
Test Suites: 45 passed, 45 total
Tests:       928 passed, 928 total
Snapshots:   0 total
```

### React production build

Command:

```powershell
cd frontend-react
npm.cmd run build
```

Result: **Compiled successfully**.

### Authenticated chat and history verification

Command:

```powershell
cd frontend-react
npm.cmd test -- --watchAll=false --runInBand src/pages/ChatPage.test.tsx
```

Result: **4 tests passed**, including bearer-authenticated chat/history
requests, server fallback state, network fallback state, and conversation
detail loading.

## Acceptance Criteria

- **Shows when a fallback answer was used:** PASS
