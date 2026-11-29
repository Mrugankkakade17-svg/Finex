import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
  DEFAULT_SIMULATION_INPUT,
  SimulationClient,
  SimulationsPage,
  computeClosedFormSeries,
  configureSimulationService,
  resetFixtureSimulations,
  resetSimulationServiceConfig,
  runDeterministicMonteCarlo,
  validateSimulationInput,
} from './SimulationsPage';

describe('Deterministic Monte Carlo math & validation', () => {
  test('produces identical output for identical seeds', () => {
    const runA = runDeterministicMonteCarlo(DEFAULT_SIMULATION_INPUT, {
      runId: 'run_a',
      createdAt: '2026-11-28T00:00:00Z',
    });
    const runB = runDeterministicMonteCarlo(DEFAULT_SIMULATION_INPUT, {
      runId: 'run_b',
      createdAt: '2026-11-28T00:00:00Z',
    });

    expect(runA.percentiles).toEqual(runB.percentiles);
    expect(runA.summary).toEqual(runB.summary);
    expect(runA.stressScenarios).toEqual(runB.stressScenarios);
  });

  test('zero-volatility case equals the closed-form monthly compounding series', () => {
    const zeroVolInput = {
      ...DEFAULT_SIMULATION_INPUT,
      volatilityPct: 0,
      horizonYears: 5,
      numPaths: 100,
    };
    const run = runDeterministicMonteCarlo(zeroVolInput);
    const closedForm = computeClosedFormSeries(
      zeroVolInput.initialCapital,
      zeroVolInput.monthlyContribution,
      zeroVolInput.expectedReturnPct,
      zeroVolInput.horizonYears
    );

    run.percentiles.forEach((point, idx) => {
      expect(point.p10).toBe(closedForm[idx]);
      expect(point.p25).toBe(closedForm[idx]);
      expect(point.p50).toBe(closedForm[idx]);
      expect(point.p75).toBe(closedForm[idx]);
      expect(point.p90).toBe(closedForm[idx]);
      expect(point.deterministic).toBe(closedForm[idx]);
    });
  });

  test('validates boundary constraints cleanly', () => {
    expect(validateSimulationInput(DEFAULT_SIMULATION_INPUT)).toEqual([]);
    expect(
      validateSimulationInput({ ...DEFAULT_SIMULATION_INPUT, horizonYears: 0 })
    ).toContain('Horizon must be a whole number between 1 and 50 years.');
    expect(
      validateSimulationInput({ ...DEFAULT_SIMULATION_INPUT, volatilityPct: -1 })
    ).toContain('Annual volatility must be between 0% and 80%.');
  });
});

describe('SimulationsPage UI & integration contracts', () => {
  beforeEach(() => {
    resetSimulationServiceConfig();
    resetFixtureSimulations();
  });

  afterEach(() => {
    resetSimulationServiceConfig();
    resetFixtureSimulations();
  });

  test('keeps assumptions panel always visible during loading, error, and empty states', async () => {
    let rejectList!: (reason?: unknown) => void;
    const pendingClient: SimulationClient = {
      listRuns: () =>
        new Promise((_resolve, reject) => {
          rejectList = reject;
        }),
      runSimulation: jest.fn(),
      getRun: jest.fn(),
    };

    render(<SimulationsPage client={pendingClient} />);

    // Loading state: assumptions panel MUST be visible
    expect(screen.getByTestId('simulations-loading')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
    expect(screen.getByTestId('simulations-capability-badge')).toHaveTextContent('ANALYTICAL');
    expect(screen.getByTestId('simulations-footer')).toHaveTextContent('ANALYTICAL');

    // Error state: assumptions panel MUST remain visible
    rejectList(new Error('Simulation service offline'));
    expect(await screen.findByTestId('simulations-error')).toHaveTextContent(
      'Simulation service offline'
    );
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });

  test('renders fan chart, always-visible assumptions, stress scenarios, and percentile table toggle', async () => {
    render(<SimulationsPage />);

    expect(await screen.findByTestId('simulation-fan-chart')).toBeInTheDocument();
    expect(screen.getByTestId('fan-band-p10-p90')).toBeInTheDocument();
    expect(screen.getByTestId('fan-band-p25-p75')).toBeInTheDocument();
    expect(screen.getByTestId('fan-line-p50')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
    expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 42');
    expect(screen.getByTestId('stress-scenarios')).toHaveTextContent('2008-Style Market Shock');
    expect(screen.getByTestId('saved-runs-empty')).toBeInTheDocument();

    // Toggle to accessible percentile table and back
    fireEvent.click(screen.getByTestId('toggle-percentile-table'));
    expect(await screen.findByTestId('percentile-table')).toBeInTheDocument();
    expect(screen.getByText('Year 10')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();

    fireEvent.click(screen.getByTestId('toggle-percentile-table'));
    expect(await screen.findByTestId('simulation-fan-chart')).toBeInTheDocument();
  });

  test('runs a new seeded simulation, updates assumptions, and persists in saved runs list', async () => {
    render(<SimulationsPage />);
    await screen.findByTestId('simulation-fan-chart');

    fireEvent.change(screen.getByLabelText('Scenario Label'), {
      target: { value: 'Retirement Growth Test' },
    });
    fireEvent.change(screen.getByLabelText('Random Seed'), {
      target: { value: '777' },
    });
    fireEvent.click(screen.getByRole('button', { name: /run simulation/i }));

    await waitFor(() => {
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 777');
      expect(screen.getByTestId('saved-runs-list')).toHaveTextContent('Retirement Growth Test');
    });
  });

  test('shows validation error without losing assumptions when invalid horizon is submitted', async () => {
    render(<SimulationsPage />);
    await screen.findByTestId('simulation-fan-chart');

    fireEvent.change(screen.getByLabelText('Horizon (Years)'), {
      target: { value: '0' },
    });
    fireEvent.click(screen.getByRole('button', { name: /run simulation/i }));

    expect(await screen.findByTestId('simulation-validation-error')).toHaveTextContent(
      'Horizon must be a whole number between 1 and 50 years.'
    );
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });

  test('integrates with /api/v1/simulations endpoints in API mode and enforces user-scoped auth errors', async () => {
    const sampleApiRun = {
      run_id: 'run_user_a_1',
      created_at: '2026-11-28T10:00:00Z',
      source: 's4-pa01-simulations',
      input: {
        portfolio_label: 'API Portfolio',
        initial_capital: 50000,
        monthly_contribution: 1000,
        horizon_years: 3,
        expected_return_pct: 7,
        volatility_pct: 12,
        num_paths: 500,
        seed: 99,
        currency: 'USD',
      },
      percentiles: [
        { year: 0, p10: 50000, p25: 50000, p50: 50000, p75: 50000, p90: 50000, deterministic: 50000 },
        { year: 1, p10: 59000, p25: 62000, p50: 66000, p75: 70000, p90: 74000, deterministic: 65900 },
        { year: 2, p10: 68000, p25: 75000, p50: 83000, p75: 92000, p90: 100000, deterministic: 82800 },
        { year: 3, p10: 78000, p25: 89000, p50: 101500, p75: 115000, p90: 129000, deterministic: 100900 },
      ],
      assumptions: {
        model_name: 'Seeded GBM (Backend)',
        seed: 99,
        num_paths: 500,
        horizon_years: 3,
        expected_annual_return_pct: 7,
        annual_volatility_pct: 12,
        initial_capital: 50000,
        monthly_contribution: 1000,
        currency: 'USD',
        inflation_adjusted: false,
        fees_and_taxes_included: false,
      },
      summary: {
        ending_p10: 78000,
        ending_p50: 101500,
        ending_p90: 129000,
        deterministic_ending: 100900,
        probability_of_gain_pct: 91.5,
        median_max_drawdown_pct: 11.2,
      },
    };

    const mockFetch = jest
      .fn()
      // Initial listRuns -> empty for user
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ success: true, data: [] }),
      })
      // POST /api/v1/simulations/run
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({ success: true, data: sampleApiRun }),
      })
      // GET /api/v1/simulations/{id} for cross-user 404 isolation
      .mockResolvedValueOnce({
        status: 404,
        ok: false,
        json: async () => ({ success: false, message: 'Not found' }),
      });

    configureSimulationService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
      getAuthToken: () => 'test_bearer_token_abc',
    });

    render(<SimulationsPage />);

    expect(screen.getByTestId('simulations-capability-badge')).toHaveTextContent('Live API');
    expect(await screen.findByTestId('simulations-empty')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: /run simulation/i }));

    await waitFor(() => {
      expect(screen.getByTestId('simulation-fan-chart')).toBeInTheDocument();
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 99');
      expect(screen.getByTestId('saved-runs-list')).toHaveTextContent('API Portfolio');
    });

    // Verify Bearer authorization header was passed to /api/v1/simulations/run
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      'http://127.0.0.1:8000/api/v1/simulations/run',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer test_bearer_token_abc',
        }),
      })
    );

    // Clicking Load Run when backend returns 404 surfaces isolation error gracefully
    fireEvent.click(screen.getByRole('button', { name: 'Load Run' }));
    expect(await screen.findByTestId('simulations-error')).toHaveTextContent(
      'Simulation run not found for the current user.'
    );
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });
});
