import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { setActiveLocalSessionToken } from '../services/platformApi';
import {
  DEFAULT_TWIN_SNAPSHOT,
  DEFAULT_WHAT_IF_INPUT,
  DigitalTwinClient,
  DigitalTwinPage,
  calculateRunwayEstimate,
  computeClosedFormGbmSeries,
  computePresentValueAdjustment,
  configureDigitalTwinService,
  resetDigitalTwinServiceConfig,
  resetFixtureDigitalTwinSnapshot,
  runDeterministicWhatIf,
  validateWhatIfInput,
} from './DigitalTwinPage';

describe('Deterministic Digital Twin & What-If math, runway & validation', () => {
  test('produces identical what-if output for identical seeds', () => {
    const runA = runDeterministicWhatIf(DEFAULT_WHAT_IF_INPUT);
    const runB = runDeterministicWhatIf(DEFAULT_WHAT_IF_INPUT);

    expect(runA).toEqual(runB);
    expect(runA.status).toBe('SIMULATED');
    expect(runA.seed).toBe(DEFAULT_WHAT_IF_INPUT.seed);
  });

  test('zero-volatility case equals closed-form continuous GBM and exact life-event PV delta', () => {
    const result = runDeterministicWhatIf({
      initialValue: 1000,
      expectedReturnPct: 0,
      volatilityPct: 0,
      horizonMonths: 12,
      numPaths: 8,
      seed: 42,
      currency: 'usd',
      events: [{ id: 'e1', label: 'Moving costs', month: 6, amount: -100 }],
    });

    expect(result.currency).toBe('USD');
    expect(result.baseline.meanFinalValue).toBe(1000);
    expect(result.scenario.meanFinalValue).toBe(900);
    expect(result.scenarioMinusBaselineMean).toBe(-100);
    expect(result.events[0].presentValueAdjustment).toBe(-100);

    const closedForm = computeClosedFormGbmSeries(900, 0, 12);
    expect(result.scenario.percentileTrajectories.p10).toEqual(closedForm);
    expect(result.scenario.percentileTrajectories.p50).toEqual(closedForm);
    expect(result.scenario.percentileTrajectories.p90).toEqual(closedForm);
  });

  test('computes continuous present-value discounting for positive drift', () => {
    const pv = computePresentValueAdjustment(-1200, 0.08, 6);
    expect(pv).toBeCloseTo(-1200 * Math.exp(-0.08 * 0.5), 10);
  });

  test('computes runway estimates and handles missing spending history honestly', () => {
    const estimated = calculateRunwayEstimate(3000, 206.3, 90, '2026-11-28');
    expect(estimated.status).toBe('ESTIMATE');
    expect(estimated.estimatedMonths).toBe('14.5');
    expect(estimated.cashLabel).toBe('persistent paper account cash');

    const insufficient = calculateRunwayEstimate(500, 0, 90, '2026-11-28');
    expect(insufficient.status).toBe('INSUFFICIENT_SPENDING_HISTORY');
    expect(insufficient.estimatedMonths).toBeNull();

    expect(() => calculateRunwayEstimate(-10, 100)).toThrow('Cash balance must be non-negative.');
  });

  test('validates bounds, event horizon limits, and exhaustion of starting value', () => {
    expect(validateWhatIfInput(DEFAULT_WHAT_IF_INPUT)).toEqual([]);

    expect(
      validateWhatIfInput({
        ...DEFAULT_WHAT_IF_INPUT,
        horizonMonths: 6,
        events: [{ id: 'e1', label: 'Tuition', month: 8, amount: -50 }],
      })
    ).toContain('Life event "Tuition" month must be between 1 and horizon (6 months).');

    expect(
      validateWhatIfInput({
        ...DEFAULT_WHAT_IF_INPUT,
        initialValue: 100,
        expectedReturnPct: 0,
        events: [{ id: 'e1', label: 'Large outflow', month: 2, amount: -101 }],
      })
    ).toContain('Life events reduce the scenario starting value to zero or below.');
  });
});

describe('DigitalTwinPage UI states, SIMULATED banner & API contracts', () => {
  beforeEach(() => {
    resetDigitalTwinServiceConfig();
    resetFixtureDigitalTwinSnapshot(DEFAULT_TWIN_SNAPSHOT);
  });

  afterEach(() => {
    resetDigitalTwinServiceConfig();
    resetFixtureDigitalTwinSnapshot(DEFAULT_TWIN_SNAPSHOT);
    setActiveLocalSessionToken(null);
  });

  test('always renders SIMULATED banner and handles loading and retryable error states', async () => {
    let rejectFirst!: (reason?: unknown) => void;
    const mockClient: DigitalTwinClient = {
      getSnapshot: jest
        .fn()
        .mockImplementationOnce(
          () =>
            new Promise((_resolve, reject) => {
              rejectFirst = reject;
            })
        )
        .mockResolvedValueOnce(DEFAULT_TWIN_SNAPSHOT),
      simulateWhatIf: jest.fn(),
    };

    render(<DigitalTwinPage client={mockClient} />);

    // Loading state
    expect(screen.getByTestId('twin-loading')).toBeInTheDocument();
    expect(screen.getByTestId('twin-simulated-banner')).toBeVisible();
    expect(screen.getByTestId('twin-simulated-banner')).toHaveTextContent('SIMULATED');
    expect(screen.getByTestId('twin-simulated-badge')).toHaveTextContent('SIMULATED');
    expect(screen.getByTestId('twin-footer')).toHaveTextContent('SIMULATED');

    // Error state
    rejectFirst(new Error('Twin service temporarily unavailable'));
    expect(await screen.findByTestId('twin-error')).toHaveTextContent(
      'Twin service temporarily unavailable'
    );
    expect(screen.getByTestId('twin-simulated-banner')).toBeVisible();

    // Retry recovery
    fireEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByTestId('twin-snapshot-section')).toBeInTheDocument();
  });

  test('renders separate labelled figures without combining net worth, plus runway and liabilities', async () => {
    render(<DigitalTwinPage />);

    expect(await screen.findByTestId('twin-snapshot-section')).toBeInTheDocument();
    expect(screen.getByTestId('twin-simulated-banner')).toBeVisible();
    expect(screen.getByTestId('twin-figure-manual_portfolios-USD')).toHaveTextContent(
      'manual investment assets'
    );
    expect(screen.getByTestId('twin-figure-manual_portfolios-USD')).toHaveTextContent('$25,000.00 USD');
    expect(screen.getByTestId('twin-figure-paper_account-USD')).toHaveTextContent(
      'paper account equity (cash plus paper positions)'
    );
    expect(screen.getByTestId('twin-figure-paper_account-USD')).toHaveTextContent('$10,450.00 USD');
    expect(screen.getByTestId('twin-uncombined-notice')).toHaveTextContent(
      'Combined Net Worth: Not calculated'
    );
    expect(screen.getByTestId('twin-runway-card')).toHaveTextContent('5.0 months');
    expect(screen.getByTestId('twin-liabilities-card')).toHaveTextContent('INCOMPLETE');
    expect(screen.getByTestId('twin-excluded-sources')).toHaveTextContent('legacy_shared_simulation');
  });

  test('handles empty snapshot state cleanly when no asset figures exist', async () => {
    resetFixtureDigitalTwinSnapshot(null);
    render(<DigitalTwinPage />);

    expect(await screen.findByTestId('twin-empty')).toBeInTheDocument();
    expect(screen.getByTestId('twin-simulated-banner')).toBeVisible();
    expect(screen.getByTestId('twin-runway-card')).toHaveTextContent(
      'Insufficient spending history'
    );
  });

  test('supports adding/removing life events, running what-if simulation, and toggling chart/table', async () => {
    render(<DigitalTwinPage />);
    expect(await screen.findByTestId('whatif-comparison-chart')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Event Label'), {
      target: { value: 'Annual Bonus' },
    });
    fireEvent.change(screen.getByLabelText('Month'), {
      target: { value: '24' },
    });
    fireEvent.change(screen.getByLabelText('Amount'), {
      target: { value: '5000' },
    });
    fireEvent.click(screen.getByTestId('add-life-event-btn'));

    expect(screen.getByTestId('life-events-list')).toHaveTextContent('Annual Bonus');

    fireEvent.click(screen.getByTestId('run-whatif-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('whatif-events-breakdown')).toHaveTextContent('Annual Bonus');
      expect(screen.getByTestId('whatif-result-status')).toHaveTextContent('SIMULATED');
    });

    fireEvent.click(screen.getByTestId('toggle-whatif-table'));
    expect(await screen.findByTestId('whatif-comparison-table')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-whatif-table'));
    expect(await screen.findByTestId('whatif-comparison-chart')).toBeInTheDocument();
  });

  test('shows validation error when invalid life-event horizon is submitted', async () => {
    render(<DigitalTwinPage />);
    await screen.findByTestId('twin-snapshot-section');

    fireEvent.change(screen.getByLabelText('Horizon (Months)'), {
      target: { value: '6' },
    });
    fireEvent.click(screen.getByTestId('run-whatif-btn'));

    expect(await screen.findByTestId('whatif-validation-error')).toHaveTextContent(
      'Life event "Emergency home repair" month must be between 1 and horizon (6 months).'
    );
  });

  test('ignores superseded snapshot loads and keeps loading tied to the active request', async () => {
    let resolveFirst!: (snapshot: typeof DEFAULT_TWIN_SNAPSHOT) => void;
    const mockClient: DigitalTwinClient = {
      getSnapshot: jest
        .fn()
        .mockImplementationOnce(
          () =>
            new Promise((resolve) => {
              resolveFirst = resolve;
            })
        ),
      simulateWhatIf: jest.fn(),
    };

    const { rerender } = render(<DigitalTwinPage client={mockClient} />);
    expect(screen.getByTestId('twin-loading')).toBeInTheDocument();

    rerender(
      <DigitalTwinPage
        client={{
          getSnapshot: jest.fn().mockResolvedValue({
            ...DEFAULT_TWIN_SNAPSHOT,
            asOfDate: '2026-11-29',
          }),
          simulateWhatIf: jest.fn(),
        }}
      />
    );
    expect(await screen.findByTestId('twin-snapshot-section')).toBeInTheDocument();
    expect(screen.getByTestId('twin-snapshot-section')).toHaveTextContent('2026-11-29');

    resolveFirst({
      ...DEFAULT_TWIN_SNAPSHOT,
      asOfDate: '2026-11-20',
    });
    await waitFor(() => {
      expect(screen.queryByTestId('twin-loading')).not.toBeInTheDocument();
      expect(screen.getByTestId('twin-snapshot-section')).toHaveTextContent('2026-11-29');
    });
  });

  test('disables scenario fields while the submitted what-if request is pending', async () => {
    let resolveSimulation!: (result: ReturnType<typeof runDeterministicWhatIf>) => void;
    const mockClient: DigitalTwinClient = {
      getSnapshot: jest.fn().mockResolvedValue(DEFAULT_TWIN_SNAPSHOT),
      simulateWhatIf: jest.fn().mockImplementation(
        () =>
          new Promise((resolve) => {
            resolveSimulation = resolve;
          })
      ),
    };

    render(<DigitalTwinPage client={mockClient} />);
    await screen.findByTestId('twin-snapshot-section');

    fireEvent.click(screen.getByTestId('run-whatif-btn'));
    expect(screen.getByLabelText('Starting Value')).toBeDisabled();
    expect(screen.getByLabelText('Horizon (Months)')).toBeDisabled();
    expect(screen.getByLabelText('Event Label')).toBeDisabled();
    expect(screen.getByTestId('run-whatif-btn')).toBeDisabled();

    resolveSimulation(runDeterministicWhatIf(DEFAULT_WHAT_IF_INPUT));
    await waitFor(() => {
      expect(screen.getByTestId('run-whatif-btn')).not.toBeDisabled();
      expect(screen.getByLabelText('Starting Value')).not.toBeDisabled();
    });
  });

  test('uses the active local platform bearer token when API session storage is empty', async () => {
    setActiveLocalSessionToken('memory-local-twin-token');
    const mockFetch = jest.fn().mockResolvedValue({
      status: 200,
      ok: true,
      json: async () => ({
        success: true,
        message: 'Digital twin snapshot retrieved',
        data: {
          as_of_date: '2026-11-28',
          figures: [],
          combined_net_worth: null,
          combined_net_worth_note: 'Not calculated',
          runway: {
            cash_amount: '0',
            cash_label: 'persistent paper account cash',
            monthly_expenses_estimate: '0',
            monthly_expenses_period_days: 90,
            estimated_months: null,
            as_of_date: '2026-11-28',
            status: 'INSUFFICIENT_SPENDING_HISTORY',
          },
          liabilities: {
            reported_amount: null,
            currency: null,
            items: [],
            complete: false,
            note: 'Liability records are unavailable.',
          },
          excluded_sources: [],
        },
        meta: { dataStatus: 'CACHED' },
      }),
    });

    configureDigitalTwinService({
      mode: 'api',
      fetchImpl: mockFetch as unknown as typeof fetch,
    });
    render(<DigitalTwinPage />);

    expect(await screen.findByTestId('twin-empty')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/twin'),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer memory-local-twin-token',
        }),
      })
    );
    setActiveLocalSessionToken(null);
  });

  test('integrates with /api/v1/twin and /api/v1/twin/what-if in API mode with Bearer auth and isolation errors', async () => {
    const apiSnapshotResponse = {
      success: true,
      message: 'Digital twin snapshot retrieved',
      data: {
        as_of_date: '2026-11-28',
        figures: [
          {
            label: 'manual investment assets',
            source: 'manual_portfolios',
            currency: 'USD',
            amount: '2500.00',
            kind: 'assets',
          },
          {
            label: 'paper account equity (cash plus paper positions)',
            source: 'paper_account',
            currency: 'USD',
            amount: '1200.00',
            kind: 'simulated_assets',
          },
        ],
        combined_net_worth: null,
        combined_net_worth_note:
          'Not calculated: source figures are separate, currencies may differ, and liabilities are not recorded.',
        runway: {
          cash_amount: '1000.00',
          cash_label: 'persistent paper account cash',
          monthly_expenses_estimate: '206.30',
          monthly_expenses_period_days: 90,
          estimated_months: '4.8',
          as_of_date: '2026-11-28',
          status: 'ESTIMATE',
        },
        liabilities: {
          reported_amount: null,
          currency: null,
          items: [],
          complete: false,
          note: 'Liability records are not available in the current data model.',
        },
        excluded_sources: [
          {
            source: 'legacy_shared_simulation',
            reason: 'The legacy in-memory demo account is shared and has no owner scope.',
          },
        ],
      },
      meta: { dataStatus: 'CACHED' },
    };

    const apiWhatIfResponse = {
      success: true,
      message: 'What-if scenario simulated',
      data: {
        status: 'SIMULATED',
        currency: 'USD',
        seed: 42,
        horizon_months: 12,
        baseline: {
          initial_value: 2500.0,
          mean_final_value: 2500.0,
          median_final_value: 2500.0,
          percentiles: { p10: 2500.0, p50: 2500.0, p90: 2500.0 },
          probability_of_loss: 0.0,
          percentile_trajectories: {
            p10: Array.from({ length: 13 }, () => 2500.0),
            p25: Array.from({ length: 13 }, () => 2500.0),
            p50: Array.from({ length: 13 }, () => 2500.0),
            p75: Array.from({ length: 13 }, () => 2500.0),
            p90: Array.from({ length: 13 }, () => 2500.0),
          },
        },
        scenario: {
          initial_value: 2400.0,
          mean_final_value: 2400.0,
          median_final_value: 2400.0,
          percentiles: { p10: 2400.0, p50: 2400.0, p90: 2400.0 },
          probability_of_loss: 0.0,
          percentile_trajectories: {
            p10: Array.from({ length: 13 }, () => 2400.0),
            p25: Array.from({ length: 13 }, () => 2400.0),
            p50: Array.from({ length: 13 }, () => 2400.0),
            p75: Array.from({ length: 13 }, () => 2400.0),
            p90: Array.from({ length: 13 }, () => 2400.0),
          },
        },
        scenario_minus_baseline_mean: -100.0,
        events: [
          {
            label: 'Emergency home repair',
            month: 12,
            amount: -100.0,
            currency: 'USD',
            present_value_adjustment: -100.0,
          },
        ],
        assumptions: [
          'Monte Carlo paths use the seeded GBM engine with constant return and volatility.',
        ],
        disclaimer: 'Educational simulation prototype only.',
      },
      meta: { dataStatus: 'SIMULATED' },
    };

    const mockFetch = jest
      .fn()
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => apiSnapshotResponse,
      })
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => apiWhatIfResponse,
      })
      .mockResolvedValueOnce({
        status: 401,
        ok: false,
        json: async () => ({ success: false, detail: 'Authorization header missing' }),
      });

    configureDigitalTwinService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
      getAuthToken: () => 'bearer_twin_user_a',
    });

    render(
      <DigitalTwinPage
        initialWhatIfInput={{
          initialValue: 2500,
          expectedReturnPct: 0,
          volatilityPct: 0,
          horizonMonths: 12,
          numPaths: 8,
          seed: 42,
          currency: 'USD',
          events: [{ id: 'e1', label: 'Emergency home repair', month: 12, amount: -100 }],
        }}
      />
    );

    expect(screen.getByTestId('twin-simulated-badge')).toHaveTextContent('Live API');
    expect(await screen.findByTestId('twin-figure-manual_portfolios-USD')).toHaveTextContent(
      '$2,500.00 USD'
    );
    expect(screen.getByTestId('twin-runway-card')).toHaveTextContent('4.8 months');
    expect(screen.getByTestId('whatif-empty')).toBeInTheDocument();

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      'http://127.0.0.1:8000/api/v1/twin',
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer bearer_twin_user_a',
        }),
      })
    );

    fireEvent.click(screen.getByTestId('run-whatif-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('whatif-comparison-chart')).toBeInTheDocument();
      expect(screen.getByTestId('whatif-mean-impact')).toHaveTextContent('-$100.00 USD');
    });

    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      'http://127.0.0.1:8000/api/v1/twin/what-if',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer bearer_twin_user_a',
        }),
      })
    );
    const postedBody = JSON.parse((mockFetch.mock.calls[1][1] as RequestInit).body as string);
    expect(postedBody).toEqual({
      initial_value: 2500,
      annualized_return: 0,
      annualized_volatility: 0,
      horizon_months: 12,
      num_paths: 8,
      seed: 42,
      currency: 'USD',
      events: [{ label: 'Emergency home repair', month: 12, amount: -100 }],
    });

    // Unauthenticated refresh surfaces auth error cleanly
    fireEvent.click(screen.getByTestId('refresh-twin-btn'));
    expect(await screen.findByTestId('twin-error')).toHaveTextContent(
      'Authentication required to access your owner-scoped digital twin snapshot.'
    );
  });
});
