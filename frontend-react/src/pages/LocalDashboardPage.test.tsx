import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import {
  computeGoalProgressPct,
  createDefaultDashboardApi,
  DashboardAlertsSummary,
  DashboardApiError,
  DashboardSummaryApi,
  DashboardTwinSnapshot,
  formatMoneyWithCurrency,
  formatSourceLabel,
  LocalDashboardPage,
} from './LocalDashboardPage';
import { createApiClient } from '../services/apiClient';
import { LearningProgress } from '../services/learningApi';
import { GoalRecord, setActiveLocalSessionToken } from '../services/platformApi';

const mockUseLocalSession = jest.fn();
const mockUseAuth = jest.fn();

jest.mock('../context/LocalSessionContext', () => ({
  useLocalSession: () => mockUseLocalSession(),
}));

jest.mock('../context/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}));

function makeTwinSnapshot(
  overrides: Partial<DashboardTwinSnapshot> = {}
): DashboardTwinSnapshot {
  return {
    as_of_date: '2026-12-01',
    figures: [
      {
        label: 'manual investment assets',
        source: 'manual_portfolios',
        currency: 'USD',
        amount: '25000.00',
        kind: 'assets',
      },
      {
        label: 'manual investment assets',
        source: 'manual_portfolios',
        currency: 'INR',
        amount: '150000.00',
        kind: 'assets',
      },
      {
        label: 'paper account equity (cash plus paper positions)',
        source: 'paper_account',
        currency: 'USD',
        amount: '10450.00',
        kind: 'simulated_assets',
      },
    ],
    combined_net_worth: null,
    combined_net_worth_note:
      'Not calculated: source figures are separate, currencies may differ, and liabilities are not recorded.',
    runway: {
      cash_amount: '6200.00',
      cash_label: 'persistent paper account cash',
      monthly_expenses_estimate: '1240.00',
      monthly_expenses_period_days: 90,
      estimated_months: '5.0',
      as_of_date: '2026-12-01',
      status: 'ESTIMATE',
    },
    liabilities: {
      reported_amount: null,
      currency: null,
      complete: false,
      note: 'Liability records are not available in the current data model.',
    },
    data_status: 'CACHED',
    ...overrides,
  };
}

function makeGoals(): GoalRecord[] {
  return [
    {
      goal_id: 'goal-1',
      title: 'Emergency Cushion',
      target_amount: '10000.00',
      current_amount: '6500.00',
      horizon_years: 2,
      monthly_contribution: '300.00',
      expected_annual_return_pct: '4.5',
      projected_final_amount: '10400.00',
      shortfall_or_surplus: '400.00',
      is_on_track: true,
      assumptions_statement: 'Deterministic monthly compounding.',
      projections: [],
    },
    {
      goal_id: 'goal-2',
      title: 'Home Down Payment',
      target_amount: '40000.00',
      current_amount: '8000.00',
      horizon_years: 4,
      monthly_contribution: '400.00',
      expected_annual_return_pct: '6.0',
      projected_final_amount: '32000.00',
      shortfall_or_surplus: '-8000.00',
      is_on_track: false,
      assumptions_statement: 'Deterministic monthly compounding.',
      projections: [],
    },
  ];
}

function makeAlertsSummary(
  overrides: Partial<DashboardAlertsSummary> = {}
): DashboardAlertsSummary {
  return {
    unread_count: 1,
    notifications: [
      {
        notification_id: 'notif-1',
        rule_id: 'rule-1',
        title: 'AAPL Price Alert',
        body: 'AAPL crossed above 225.00 USD',
        severity: 'WARNING',
        created_at: '2026-12-01T10:00:00Z',
        is_read: false,
      },
    ],
    rules: [
      {
        rule_id: 'rule-1',
        rule_name: 'AAPL Upper Bound',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'AAPL',
        comparison_operator: 'GT',
        threshold_value: 225,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-12-01T08:00:00Z',
      },
      {
        rule_id: 'rule-2',
        rule_name: 'Drift Watch',
        condition_type: 'CONCENTRATION_LIMIT',
        target_symbol_or_goal: 'TECH',
        comparison_operator: 'GT',
        threshold_value: 5,
        cooldown_minutes: 120,
        is_active: false,
        created_at: '2026-12-01T08:30:00Z',
      },
    ],
    events: [
      {
        event_id: 'evt-1',
        rule_id: 'rule-1',
        dedupe_key: 'rule-1:2026-12-01',
        event_type: 'price',
        payload: { symbol: 'AAPL', price: 226.4 },
        created_at: '2026-12-01T10:00:00Z',
      },
    ],
    events_supported: true,
    ...overrides,
  };
}

function makeLearningProgress(
  overrides: Partial<LearningProgress> = {}
): LearningProgress {
  return {
    user_id: 'local-learner-a',
    completed_lessons: 3,
    total_lessons: 6,
    progress_percent: 50,
    passed_quizzes: 2,
    attempt_count: 3,
    ...overrides,
  };
}

function makeMockApi(overrides: Partial<DashboardSummaryApi> = {}): DashboardSummaryApi {
  return {
    getTwinSnapshot: jest.fn(async () => makeTwinSnapshot()),
    listGoals: jest.fn(async () => makeGoals()),
    getAlertsSummary: jest.fn(async () => makeAlertsSummary()),
    getLearningProgress: jest.fn(async () => makeLearningProgress()),
    ...overrides,
  };
}

function makeEnvelopeResponse(data: unknown, status = 200, meta: Record<string, unknown> = {}): Response {
  return new Response(
    JSON.stringify({
      success: status >= 200 && status < 300,
      message: status >= 200 && status < 300 ? 'OK' : 'Error',
      data,
      meta: { dataStatus: 'CACHED', ...meta },
      ...(status >= 400
        ? { error_code: status === 401 ? 'UNAUTHORIZED' : 'ERROR', error: { code: 'ERROR', message: `HTTP ${status}` } }
        : {}),
    }),
    {
      status,
      headers: { 'Content-Type': 'application/json' },
    }
  );
}

function makeDefaultDashboardHttpApi(
  overrides: Partial<
    Record<'twin' | 'goals' | 'notifications' | 'rules' | 'events' | 'learning', { data?: unknown; status?: number }>
  > = {}
) {
  const fetchMock = jest.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith('/api/v1/twin')) {
      const result = overrides.twin ?? { data: makeTwinSnapshot() };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    if (url.endsWith('/api/v1/goals')) {
      const result = overrides.goals ?? { data: makeGoals() };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    if (url.endsWith('/api/v1/alerts/notifications')) {
      const defaultAlerts = makeAlertsSummary();
      const result = overrides.notifications ?? {
        data: { unread_count: defaultAlerts.unread_count, notifications: defaultAlerts.notifications },
      };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    if (url.endsWith('/api/v1/alerts/rules')) {
      const result = overrides.rules ?? { data: makeAlertsSummary().rules };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    if (url.includes('/api/v1/alerts/events')) {
      const result = overrides.events ?? { data: makeAlertsSummary().events };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    if (url.endsWith('/api/v1/learning/progress')) {
      const result = overrides.learning ?? { data: makeLearningProgress() };
      return makeEnvelopeResponse(result.data, result.status ?? 200);
    }
    return makeEnvelopeResponse(null, 404);
  });
  return createDefaultDashboardApi({
    apiClient: createApiClient({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl: fetchMock as unknown as typeof fetch,
    }),
  });
}

beforeEach(() => {
  sessionStorage.clear();
  setActiveLocalSessionToken(null);
  mockUseLocalSession.mockReturnValue({
    user: { id: 'local-learner-a', alias: 'learner-a' },
    onboarding: {
      scope: 'local_educational_application',
      contract_version: 'local.v1',
      profile_schema_version: 'profile.v1',
      consent_version: 'consent.v1',
      consent: { accepted: true, version: 'consent.v1', recorded_at: '2026-12-01T09:00:00Z' },
      draft: { display_name: 'Nilisha', experience_level: 'intermediate', updated_at: '2026-12-01T09:00:00Z' },
      onboarding_completed: true,
      completed_at: '2026-12-01T09:05:00Z',
    },
    sessionEpoch: 1,
  });
  mockUseAuth.mockReturnValue({
    user: null,
    isAuthenticated: false,
  });
});

afterEach(() => {
  jest.clearAllMocks();
  setActiveLocalSessionToken(null);
});

describe('LocalDashboardPage helper contracts', () => {
  test('formats currencies, progress percentages, and source labels deterministically', () => {
    expect(formatMoneyWithCurrency('25000.00', 'USD')).toBe('$25,000.00 USD');
    expect(formatMoneyWithCurrency('150000.00', 'INR')).toBe('₹150,000.00 INR');
    expect(formatMoneyWithCurrency(-42.5, 'EUR')).toBe('-€42.50 EUR');
    expect(formatMoneyWithCurrency('1000', null)).toBe('1,000.00');

    expect(computeGoalProgressPct('6500.00', '10000.00')).toBe(65);
    expect(computeGoalProgressPct('15000.00', '10000.00')).toBe(100);
    expect(computeGoalProgressPct('100', '0')).toBe(0);

    expect(formatSourceLabel('manual_portfolios')).toBe('Manual Portfolios (manual_portfolios)');
    expect(formatSourceLabel('paper_account')).toBe('Paper Trading — Simulated (paper_account)');
    expect(formatSourceLabel('goals_service')).toBe('Goals Service (goals_service)');
    expect(formatSourceLabel('learning_progress')).toBe('Learning Centre (learning_progress)');
  });
});

describe('createDefaultDashboardApi HTTP contracts', () => {
  test('sends Authorization Bearer token to twin, goals, alerts, and learning endpoints', async () => {
    setActiveLocalSessionToken('tok-dashboard-123');
    const fetchMock = jest.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/twin')) {
        return makeEnvelopeResponse(makeTwinSnapshot());
      }
      if (url.endsWith('/api/v1/goals')) {
        return makeEnvelopeResponse(makeGoals());
      }
      if (url.endsWith('/api/v1/alerts/notifications')) {
        const notif = makeAlertsSummary();
        return makeEnvelopeResponse({ unread_count: notif.unread_count, notifications: notif.notifications });
      }
      if (url.endsWith('/api/v1/alerts/rules')) {
        return makeEnvelopeResponse(makeAlertsSummary().rules);
      }
      if (url.includes('/api/v1/alerts/events')) {
        return makeEnvelopeResponse(makeAlertsSummary().events);
      }
      if (url.endsWith('/api/v1/learning/progress')) {
        return makeEnvelopeResponse(makeLearningProgress());
      }
      return makeEnvelopeResponse(null, 404);
    });

    const api = createDefaultDashboardApi({
      apiClient: createApiClient({ baseUrl: 'http://127.0.0.1:8000', fetchImpl: fetchMock as unknown as typeof fetch }),
    });

    const [twin, goals, alerts, learning] = await Promise.all([
      api.getTwinSnapshot(),
      api.listGoals(),
      api.getAlertsSummary(),
      api.getLearningProgress(),
    ]);

    expect(twin.figures).toHaveLength(3);
    expect(twin.combined_net_worth).toBeNull();
    expect(goals).toHaveLength(2);
    expect(alerts.unread_count).toBe(1);
    expect(alerts.rules).toHaveLength(2);
    expect(alerts.events).toHaveLength(1);
    expect(alerts.events_supported).toBe(true);
    expect(learning.completed_lessons).toBe(3);

    fetchMock.mock.calls.forEach(([, init]) => {
      const headers = (init?.headers ?? {}) as Record<string, string>;
      expect(headers.Authorization).toBe('Bearer tok-dashboard-123');
    });
  });

  test('handles 404 on /api/v1/alerts/events gracefully while still rejecting 401/403', async () => {
    setActiveLocalSessionToken('tok-dashboard-456');
    const fetchMock = jest.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/alerts/notifications')) {
        return makeEnvelopeResponse({ unread_count: 0, notifications: [] });
      }
      if (url.endsWith('/api/v1/alerts/rules')) {
        return makeEnvelopeResponse([]);
      }
      if (url.includes('/api/v1/alerts/events')) {
        return makeEnvelopeResponse(null, 404);
      }
      if (url.endsWith('/api/v1/twin')) {
        return makeEnvelopeResponse(null, 403);
      }
      return makeEnvelopeResponse(null, 500);
    });

    const api = createDefaultDashboardApi({
      apiClient: createApiClient({ baseUrl: 'http://127.0.0.1:8000', fetchImpl: fetchMock as unknown as typeof fetch }),
    });

    const alerts = await api.getAlertsSummary();
    expect(alerts.events_supported).toBe(false);
    expect(alerts.events).toEqual([]);

    await expect(api.getTwinSnapshot()).rejects.toMatchObject({
      name: 'DashboardApiError',
      status: 403,
    });
  });

  test('shows twin section error for malformed financial figures and retries corrected data', async () => {
    const valid = makeTwinSnapshot();
    const cases: Array<[string, (figure: Record<string, unknown>) => void]> = [
      ['missing amount', (f) => delete f.amount],
      ['null amount', (f) => { f.amount = null; }],
      ['empty amount', (f) => { f.amount = ''; }],
      ['nonnumeric amount', (f) => { f.amount = 'not-money'; }],
      ['string NaN', (f) => { f.amount = 'NaN'; }],
      ['positive infinity', (f) => { f.amount = 'Infinity'; }],
      ['negative infinity', (f) => { f.amount = '-Infinity'; }],
      ['missing currency', (f) => delete f.currency],
      ['empty currency', (f) => { f.currency = ''; }],
      ['invalid currency', (f) => { f.currency = 'US dollars'; }],
      ['missing source', (f) => delete f.source],
      ['invalid source', (f) => { f.source = 'unknown source'; }],
      ['unknown source sentinel', (f) => { f.source = 'unknown_source'; }],
    ];

    for (const [label, mutate] of cases) {
      const malformed = makeTwinSnapshot();
      const figure = { ...malformed.figures[0] } as unknown as Record<string, unknown>;
      mutate(figure);
      malformed.figures[0] = figure as unknown as DashboardTwinSnapshot['figures'][number];
      const api = makeDefaultDashboardHttpApi({ twin: { data: malformed } });
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      const error = await screen.findByTestId('dashboard-twin-error');
      expect(error).toHaveTextContent('malformed digital twin snapshot');
      expect(screen.queryByText(/unknown_source|labelled balance|\$0\.00 USD/)).not.toBeInTheDocument();
      unmount();
    }

    let twinCalls = 0;
    const retryApi = createDefaultDashboardApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: (async (input: RequestInfo | URL) => {
          if (String(input).endsWith('/api/v1/twin')) {
            twinCalls += 1;
            if (twinCalls === 1) {
              const bad = makeTwinSnapshot();
              (bad.figures[0] as unknown as Record<string, unknown>).amount = null;
              return makeEnvelopeResponse(bad);
            }
            return makeEnvelopeResponse(makeTwinSnapshot({ figures: [{
              label: 'manual investment assets', source: 'manual_portfolios', currency: 'USD', amount: 0 as unknown as string, kind: 'assets',
            }] }));
          }
          if (String(input).endsWith('/api/v1/goals')) return makeEnvelopeResponse(makeGoals());
          if (String(input).endsWith('/api/v1/alerts/notifications')) return makeEnvelopeResponse({ unread_count: 0, notifications: [] });
          if (String(input).endsWith('/api/v1/alerts/rules')) return makeEnvelopeResponse([]);
          if (String(input).includes('/api/v1/alerts/events')) return makeEnvelopeResponse([], 404);
          return makeEnvelopeResponse(makeLearningProgress());
        }) as typeof fetch,
      }),
    });
    const { unmount } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={retryApi} />
      </MemoryRouter>
    );
    const twinError = await screen.findByTestId('dashboard-twin-error');
    fireEvent.click(within(twinError).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('dashboard-twin-figure-manual_portfolios-USD')).toHaveTextContent('$0.00 USD');
    unmount();
  });

  test('shows alerts section error for malformed envelopes, while preserving valid zero and empty arrays', async () => {
    const malformedCases = [
      { kind: 'missing unread count', notifications: { notifications: [] } },
      { kind: 'null unread count', notifications: { unread_count: null, notifications: [] } },
      { kind: 'nonnumeric unread count', notifications: { unread_count: 'zero', notifications: [] } },
      { kind: 'negative unread count', notifications: { unread_count: -1, notifications: [] } },
      { kind: 'fractional unread count', notifications: { unread_count: 0.5, notifications: [] } },
      { kind: 'NaN unread count', notifications: { unread_count: 'NaN', notifications: [] } },
      { kind: 'infinite unread count', notifications: { unread_count: 'Infinity', notifications: [] } },
      { kind: 'missing notifications', notifications: { unread_count: 0 } },
      { kind: 'wrong notifications type', notifications: { unread_count: 0, notifications: {} } },
      { kind: 'malformed notification item', notifications: { unread_count: 0, notifications: [{}] } },
      { kind: 'missing rules', rules: undefined, omitRules: true },
      { kind: 'wrong rules type', rules: {} },
      { kind: 'malformed rule item', rules: [{}] },
      { kind: 'malformed events payload', events: { event_id: 'evt' } },
      { kind: 'malformed event item', events: [{ event_id: 'evt' }] },
    ];

    for (const testCase of malformedCases) {
      const overrides: Parameters<typeof makeDefaultDashboardHttpApi>[0] = {};
      if ('notifications' in testCase) overrides.notifications = { data: testCase.notifications };
      if (testCase.omitRules) overrides.rules = { data: undefined };
      else if ('rules' in testCase) overrides.rules = { data: testCase.rules };
      if ('events' in testCase) overrides.events = { data: testCase.events };
      const api = makeDefaultDashboardHttpApi(overrides);
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      expect(await screen.findByTestId('dashboard-alerts-error')).toHaveTextContent(/unavailable/i);
      unmount();
    }

    const api = makeDefaultDashboardHttpApi({
      notifications: { data: { unread_count: 0, notifications: [] } },
      rules: { data: [] },
      events: { data: [], status: 405 },
    });
    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );
    expect(await screen.findByTestId('dashboard-alerts-empty')).toBeInTheDocument();
    expect(screen.getByTestId('dashboard-alerts-card')).toHaveTextContent('No alerts or rules configured');
  });

  test('alerts section Retry recovers after a malformed response is corrected', async () => {
    let notificationCalls = 0;
    const api = createDefaultDashboardApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: (async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.endsWith('/api/v1/twin')) return makeEnvelopeResponse(makeTwinSnapshot());
          if (url.endsWith('/api/v1/goals')) return makeEnvelopeResponse(makeGoals());
          if (url.endsWith('/api/v1/alerts/notifications')) {
            notificationCalls += 1;
            return makeEnvelopeResponse(notificationCalls === 1
              ? { notifications: [] }
              : { unread_count: 0, notifications: [] });
          }
          if (url.endsWith('/api/v1/alerts/rules')) return makeEnvelopeResponse([]);
          if (url.includes('/api/v1/alerts/events')) return makeEnvelopeResponse([], 404);
          return makeEnvelopeResponse(makeLearningProgress());
        }) as typeof fetch,
      }),
    });
    const { unmount } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );
    const alertError = await screen.findByTestId('dashboard-alerts-error');
    fireEvent.click(within(alertError).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('dashboard-alerts-empty')).toHaveTextContent('No alerts or rules configured');
    unmount();
  });

  test.each([401, 403, 500])('does not treat events HTTP %s as a compatibility fallback', async (status) => {
    const api = makeDefaultDashboardHttpApi({ events: { data: null, status } });
    await expect(api.getAlertsSummary()).rejects.toMatchObject({ status });
  });

  test('shows goals section error for malformed envelopes/items, while preserving valid zero amounts and empty arrays', async () => {
    const mutateFirstGoal = (mutator: (goal: Record<string, unknown>) => void) => {
      const base = makeGoals();
      const first = { ...base[0] } as unknown as Record<string, unknown>;
      mutator(first);
      return [first, base[1]];
    };

    const malformedPayloads: Array<[string, unknown]> = [
      ['null goals envelope', null],
      ['undefined goals envelope', undefined],
      ['object goals envelope', { goal_id: 'goal-1' }],
      ['string goals envelope', 'goals'],
      ['number goals envelope', 123],
      ['null goal element', [null]],
      ['empty goal object', [{}]],
      ['missing goal_id', mutateFirstGoal((g) => delete g.goal_id)],
      ['blank title', mutateFirstGoal((g) => { g.title = '   '; })],
      ['missing target_amount', mutateFirstGoal((g) => delete g.target_amount)],
      ['zero target_amount', mutateFirstGoal((g) => { g.target_amount = 0; })],
      ['negative target_amount', mutateFirstGoal((g) => { g.target_amount = '-100'; })],
      ['NaN target_amount', mutateFirstGoal((g) => { g.target_amount = 'NaN'; })],
      ['Infinity current_amount', mutateFirstGoal((g) => { g.current_amount = 'Infinity'; })],
      ['negative current_amount', mutateFirstGoal((g) => { g.current_amount = '-5.00'; })],
      ['nonnumeric monthly_contribution', mutateFirstGoal((g) => { g.monthly_contribution = 'monthly'; })],
      ['fractional horizon_years', mutateFirstGoal((g) => { g.horizon_years = 2.5; })],
      ['zero horizon_years', mutateFirstGoal((g) => { g.horizon_years = 0; })],
      ['out-of-range horizon_years', mutateFirstGoal((g) => { g.horizon_years = 51; })],
      ['negative expected_annual_return_pct', mutateFirstGoal((g) => { g.expected_annual_return_pct = -1; })],
      ['NaN projected_final_amount', mutateFirstGoal((g) => { g.projected_final_amount = 'NaN'; })],
      ['nonnumeric shortfall_or_surplus', mutateFirstGoal((g) => { g.shortfall_or_surplus = 'unknown'; })],
      ['string is_on_track', mutateFirstGoal((g) => { g.is_on_track = 'true'; })],
      ['malformed second item in mixed list', [
        makeGoals()[0],
        { ...(makeGoals()[1] as unknown as Record<string, unknown>), current_amount: 'NaN' },
      ]],
      ['malformed projections array', mutateFirstGoal((g) => { g.projections = {}; })],
      ['malformed projection row', mutateFirstGoal((g) => { g.projections = [{ year: 0, projected_balance: '10', contributions_total: '10', growth_total: '0' }]; })],
    ];

    for (const [, payload] of malformedPayloads) {
      const api = makeDefaultDashboardHttpApi({ goals: { data: payload } });
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      const goalsError = await screen.findByTestId('dashboard-goals-error');
      expect(goalsError).toHaveTextContent(/malformed goals|unexpected response format/i);
      expect(goalsError).toHaveTextContent('RESPONSE_INVALID');
      expect(screen.queryByTestId('dashboard-goals-empty')).not.toBeInTheDocument();
      expect(screen.queryByText('Emergency Cushion')).not.toBeInTheDocument();
      expect(screen.queryByText('Home Down Payment')).not.toBeInTheDocument();
      unmount();
    }

    // Valid empty goals list shows explicit empty state
    const emptyApi = makeDefaultDashboardHttpApi({ goals: { data: [] } });
    const emptyView = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={emptyApi} />
      </MemoryRouter>
    );
    expect(await screen.findByTestId('dashboard-goals-empty')).toBeInTheDocument();
    emptyView.unmount();

    // Valid zero amounts render cleanly without error
    const zeroGoal = {
      ...makeGoals()[0],
      goal_id: 'goal-zero',
      title: 'Zero Start Goal',
      current_amount: 0,
      monthly_contribution: 0,
      expected_annual_return_pct: 0,
      projected_final_amount: 0,
      shortfall_or_surplus: '-10000.00',
      is_on_track: false,
    };
    const zeroApi = makeDefaultDashboardHttpApi({ goals: { data: [zeroGoal] } });
    const zeroView = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={zeroApi} />
      </MemoryRouter>
    );
    const goalItem = await screen.findByTestId('dashboard-goal-item-goal-zero');
    expect(goalItem).toHaveTextContent('Zero Start Goal');
    expect(goalItem).toHaveTextContent('Saved 0.00 of 10,000.00 (0%)');
    expect(goalItem).toHaveTextContent('Monthly 0.00');
    zeroView.unmount();
  });

  test('goals section isolates HTTP failures and recovers cleanly on Retry', async () => {
    for (const status of [401, 403, 500]) {
      const api = makeDefaultDashboardHttpApi({ goals: { data: null, status } });
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      expect(await screen.findByTestId('dashboard-goals-error')).toBeInTheDocument();
      expect(await screen.findByTestId('dashboard-twin-figure-manual_portfolios-USD')).toBeInTheDocument();
      unmount();
    }

    let goalCalls = 0;
    const retryApi = createDefaultDashboardApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: (async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.endsWith('/api/v1/twin')) return makeEnvelopeResponse(makeTwinSnapshot());
          if (url.endsWith('/api/v1/goals')) {
            goalCalls += 1;
            return makeEnvelopeResponse(goalCalls === 1 ? { invalid: true } : makeGoals());
          }
          if (url.endsWith('/api/v1/alerts/notifications')) return makeEnvelopeResponse({ unread_count: 0, notifications: [] });
          if (url.endsWith('/api/v1/alerts/rules')) return makeEnvelopeResponse([]);
          if (url.includes('/api/v1/alerts/events')) return makeEnvelopeResponse([], 404);
          return makeEnvelopeResponse(makeLearningProgress());
        }) as typeof fetch,
      }),
    });

    const { unmount } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={retryApi} />
      </MemoryRouter>
    );
    const goalsError = await screen.findByTestId('dashboard-goals-error');
    fireEvent.click(within(goalsError).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('dashboard-goal-item-goal-1')).toHaveTextContent('Emergency Cushion');
    unmount();
  });

  test('shows learning section error for malformed/inconsistent payloads, while preserving valid zero progress', async () => {
    const mutateLearning = (mutator: (lp: Record<string, unknown>) => void) => {
      const copy = { ...makeLearningProgress() } as unknown as Record<string, unknown>;
      mutator(copy);
      return copy;
    };

    const malformedPayloads: unknown[] = [
      null,
      undefined,
      [],
      '50%',
      42,
      mutateLearning((lp) => delete lp.user_id),
      mutateLearning((lp) => { lp.user_id = '   '; }),
      mutateLearning((lp) => { lp.completed_lessons = -1; }),
      mutateLearning((lp) => { lp.completed_lessons = 1.5; }),
      mutateLearning((lp) => { lp.completed_lessons = 'NaN'; }),
      mutateLearning((lp) => { lp.total_lessons = -1; }),
      mutateLearning((lp) => { lp.total_lessons = 'Infinity'; }),
      mutateLearning((lp) => { lp.passed_quizzes = -1; }),
      mutateLearning((lp) => { lp.attempt_count = 0.5; }),
      mutateLearning((lp) => { lp.progress_percent = -1; }),
      mutateLearning((lp) => { lp.progress_percent = 101; }),
      mutateLearning((lp) => { lp.progress_percent = 'NaN'; }),
      mutateLearning((lp) => { lp.progress_percent = 'Infinity'; }),
      mutateLearning((lp) => { lp.progress_percent = null; }),
      mutateLearning((lp) => { lp.progress_percent = true; }),
      mutateLearning((lp) => { lp.completed_lessons = 7; lp.total_lessons = 6; }),
      mutateLearning((lp) => { lp.passed_quizzes = 4; lp.attempt_count = 3; }),
      mutateLearning((lp) => { lp.completed_lessons = 0; lp.total_lessons = 0; lp.progress_percent = 50; }),
    ];

    for (const payload of malformedPayloads) {
      const api = makeDefaultDashboardHttpApi({ learning: { data: payload } });
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      const learningError = await screen.findByTestId('dashboard-learning-error');
      expect(learningError).toHaveTextContent(/malformed learning progress|unexpected response format/i);
      expect(learningError).toHaveTextContent('RESPONSE_INVALID');
      expect(screen.queryByTestId('dashboard-learning-empty')).not.toBeInTheDocument();
      expect(screen.queryByTestId('dashboard-learning-progress-bar')).not.toBeInTheDocument();
      unmount();
    }

    // Valid zero lessons with zero completed and zero progress renders explicit empty state
    const zeroTotalApi = makeDefaultDashboardHttpApi({
      learning: {
        data: makeLearningProgress({
          completed_lessons: 0,
          total_lessons: 0,
          progress_percent: 0,
          passed_quizzes: 0,
          attempt_count: 0,
        }),
      },
    });
    const zeroTotalView = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={zeroTotalApi} />
      </MemoryRouter>
    );
    expect(await screen.findByTestId('dashboard-learning-empty')).toBeInTheDocument();
    zeroTotalView.unmount();

    // Valid active curriculum with 0 completed renders 0% cleanly
    const zeroProgressApi = makeDefaultDashboardHttpApi({
      learning: {
        data: makeLearningProgress({
          completed_lessons: 0,
          total_lessons: 6,
          progress_percent: 0,
          passed_quizzes: 0,
          attempt_count: 0,
        }),
      },
    });
    const zeroProgressView = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={zeroProgressApi} />
      </MemoryRouter>
    );
    const learningCard = await screen.findByTestId('dashboard-learning-card');
    expect(await within(learningCard).findByText('0%')).toBeInTheDocument();
    expect(within(learningCard).getByText('0/6')).toBeInTheDocument();
    expect(within(learningCard).getByTestId('dashboard-learning-progress-bar')).toHaveAttribute('aria-valuenow', '0');
    zeroProgressView.unmount();
  });

  test('learning section isolates HTTP failures and recovers cleanly on Retry', async () => {
    for (const status of [401, 403, 500]) {
      const api = makeDefaultDashboardHttpApi({ learning: { data: null, status } });
      const { unmount } = render(
        <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <LocalDashboardPage api={api} />
        </MemoryRouter>
      );
      expect(await screen.findByTestId('dashboard-learning-error')).toBeInTheDocument();
      expect(await screen.findByTestId('dashboard-twin-figure-manual_portfolios-USD')).toBeInTheDocument();
      unmount();
    }

    let learningCalls = 0;
    const retryApi = createDefaultDashboardApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: (async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.endsWith('/api/v1/twin')) return makeEnvelopeResponse(makeTwinSnapshot());
          if (url.endsWith('/api/v1/goals')) return makeEnvelopeResponse(makeGoals());
          if (url.endsWith('/api/v1/alerts/notifications')) return makeEnvelopeResponse({ unread_count: 0, notifications: [] });
          if (url.endsWith('/api/v1/alerts/rules')) return makeEnvelopeResponse([]);
          if (url.includes('/api/v1/alerts/events')) return makeEnvelopeResponse([], 404);
          learningCalls += 1;
          return makeEnvelopeResponse(
            learningCalls === 1
              ? { user_id: 'local-learner-a', completed_lessons: -1 }
              : makeLearningProgress()
          );
        }) as typeof fetch,
      }),
    });

    const { unmount } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={retryApi} />
      </MemoryRouter>
    );
    const learningError = await screen.findByTestId('dashboard-learning-error');
    fireEvent.click(within(learningError).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('dashboard-learning-progress-bar')).toHaveAttribute('aria-valuenow', '50');
    unmount();
  });
});

describe('LocalDashboardPage component integration', () => {
  test('renders loading states then source-labelled figures without summing manual and simulated totals', async () => {
    let resolveTwin!: (v: DashboardTwinSnapshot) => void;
    const api = makeMockApi({
      getTwinSnapshot: jest.fn(
        () =>
          new Promise<DashboardTwinSnapshot>((resolve) => {
            resolveTwin = resolve;
          })
      ),
    });

    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { name: 'Your learning space' })).toBeInTheDocument();
    expect(screen.getByTestId('dashboard-twin-loading')).toBeInTheDocument();

    resolveTwin(makeTwinSnapshot());

    const netWorthCard = await screen.findByTestId('dashboard-net-worth-card');
    expect(await within(netWorthCard).findByTestId('dashboard-twin-figure-manual_portfolios-USD')).toHaveTextContent(
      '$25,000.00 USD'
    );
    expect(within(netWorthCard).getByTestId('dashboard-twin-figure-manual_portfolios-USD')).toHaveTextContent(
      'Source: Manual Portfolios (manual_portfolios)'
    );
    expect(within(netWorthCard).getByTestId('dashboard-twin-figure-manual_portfolios-INR')).toHaveTextContent(
      '₹150,000.00 INR'
    );
    expect(within(netWorthCard).getByTestId('dashboard-twin-figure-paper_account-USD')).toHaveTextContent(
      '$10,450.00 USD'
    );
    expect(within(netWorthCard).getByTestId('dashboard-twin-figure-paper_account-USD')).toHaveTextContent(
      'Source: Paper Trading — Simulated (paper_account)'
    );

    // Ensure separate sources are NEVER added into a single unlabelled $35,450.00 figure
    expect(screen.queryByText(/35,450/)).not.toBeInTheDocument();
    expect(within(netWorthCard).getByTestId('dashboard-combined-net-worth-note')).toHaveTextContent(
      'Combined net worth: Not calculated'
    );
    expect(within(netWorthCard).getByTestId('dashboard-runway-summary')).toHaveTextContent('5.0 months');
    expect(within(netWorthCard).getByTestId('dashboard-liabilities-summary')).toHaveTextContent('Not recorded');

    const goalsCard = screen.getByTestId('dashboard-goals-card');
    expect(within(goalsCard).getByText('Emergency Cushion')).toBeInTheDocument();
    expect(within(goalsCard).getByText('Home Down Payment')).toBeInTheDocument();
    expect(within(goalsCard).getAllByText(/Source: goals_service/i).length).toBeGreaterThan(0);

    const alertsCard = screen.getByTestId('dashboard-alerts-card');
    expect(within(alertsCard).getByText('AAPL Price Alert')).toBeInTheDocument();
    expect(within(alertsCard).getByText('1/2')).toBeInTheDocument();
    expect(within(alertsCard).getByTestId('dashboard-alerts-events-list')).toHaveTextContent('Event: price');
    expect(within(alertsCard).getAllByText(/Source: alerts_/i).length).toBeGreaterThan(0);

    const learningCard = screen.getByTestId('dashboard-learning-card');
    expect(within(learningCard).getByText('50%')).toBeInTheDocument();
    expect(within(learningCard).getByText('3/6')).toBeInTheDocument();
    expect(within(learningCard).getByTestId('dashboard-learning-progress-bar')).toHaveAttribute(
      'aria-valuenow',
      '50'
    );
    expect(within(learningCard).getAllByText(/learning_progress/i).length).toBeGreaterThan(0);
  });

  test('renders explicit empty states when each source has no items', async () => {
    const api = makeMockApi({
      getTwinSnapshot: jest.fn(async () => makeTwinSnapshot({ figures: [] })),
      listGoals: jest.fn(async () => []),
      getAlertsSummary: jest.fn(async () =>
        makeAlertsSummary({ unread_count: 0, notifications: [], rules: [], events: [] })
      ),
      getLearningProgress: jest.fn(async () =>
        makeLearningProgress({
          completed_lessons: 0,
          total_lessons: 0,
          progress_percent: 0,
          passed_quizzes: 0,
          attempt_count: 0,
        })
      ),
    });

    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );

    expect(await screen.findByTestId('dashboard-twin-empty')).toBeInTheDocument();
    expect(screen.getByTestId('dashboard-goals-empty')).toBeInTheDocument();
    expect(screen.getByTestId('dashboard-alerts-empty')).toBeInTheDocument();
    expect(screen.getByTestId('dashboard-learning-empty')).toBeInTheDocument();
  });

  test('isolates section failures and recovers cleanly on Retry and Refresh', async () => {
    const getTwinSnapshot = jest
      .fn()
      .mockRejectedValueOnce(new DashboardApiError('Twin service forbidden', 'FORBIDDEN', 403))
      .mockResolvedValue(makeTwinSnapshot());
    const api = makeMockApi({ getTwinSnapshot });

    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );

    const twinError = await screen.findByTestId('dashboard-twin-error');
    expect(twinError).toHaveTextContent('Twin service forbidden');
    expect(twinError).toHaveTextContent('FORBIDDEN');
    // Other sections still render independently
    expect(await screen.findByText('Emergency Cushion')).toBeInTheDocument();
    expect(screen.getByText('AAPL Price Alert')).toBeInTheDocument();
    expect(screen.getByText('50%')).toBeInTheDocument();

    fireEvent.click(within(twinError).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('dashboard-twin-figure-manual_portfolios-USD')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('dashboard-refresh-btn'));
    await waitFor(() => {
      expect(api.listGoals).toHaveBeenCalledTimes(2);
      expect(api.getAlertsSummary).toHaveBeenCalledTimes(2);
      expect(api.getLearningProgress).toHaveBeenCalledTimes(2);
    });
  });

  test('reloads summary when active user session changes and ignores stale previous-user responses', async () => {
    let resolveUserAGoals!: (goals: GoalRecord[]) => void;
    const listGoals = jest
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise<GoalRecord[]>((resolve) => {
            resolveUserAGoals = resolve;
          })
      )
      .mockResolvedValueOnce([
        {
          ...makeGoals()[0],
          goal_id: 'goal-b',
          title: 'Learner B Retirement Fund',
        },
      ]);
    const api = makeMockApi({ listGoals });

    const { rerender } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );

    mockUseLocalSession.mockReturnValue({
      user: { id: 'local-learner-b', alias: 'learner-b' },
      onboarding: {
        scope: 'local_educational_application',
        contract_version: 'local.v1',
        profile_schema_version: 'profile.v1',
        consent_version: 'consent.v1',
        consent: { accepted: true, version: 'consent.v1', recorded_at: '2026-12-01T09:00:00Z' },
        draft: { display_name: 'Learner B', experience_level: 'beginner', updated_at: '2026-12-01T09:00:00Z' },
        onboarding_completed: true,
        completed_at: '2026-12-01T09:05:00Z',
      },
      sessionEpoch: 2,
    });

    rerender(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LocalDashboardPage api={api} />
      </MemoryRouter>
    );

    expect(await screen.findByText('Learner B Retirement Fund')).toBeInTheDocument();

    // Resolve stale user-a promise after switch; must not overwrite learner-b's goals
    resolveUserAGoals(makeGoals());
    await waitFor(() => {
      expect(screen.getByText('Learner B Retirement Fund')).toBeInTheDocument();
    });
    expect(screen.queryByText('Emergency Cushion')).not.toBeInTheDocument();
  });
});
