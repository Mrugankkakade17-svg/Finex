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
