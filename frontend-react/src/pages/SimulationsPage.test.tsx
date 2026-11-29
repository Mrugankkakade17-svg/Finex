import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { createApiClient } from '../services/apiClient';
import { clearActiveAuthSession } from '../services/authService';
import { setActiveLocalSessionToken } from '../services/platformApi';
import {
  CANONICAL_ASSUMPTIONS,
  CANONICAL_DISCLAIMER,
  CANONICAL_LIMITATIONS,
  DEFAULT_FORM_VALUES,
  SimulationRunDetail,
  SimulationRunRequest,
  SimulationRunSummary,
  SimulationsApi,
  SimulationsApiError,
  SimulationsPage,
  buildFanChartData,
  computeTheoreticalAtTime,
  createSimulationsApi,
  parseAndValidateForm,
} from './SimulationsPage';

jest.mock(
  'recharts',
  () => {
    const React = require('react');
    const component = (name: string) => ({ children }: { children?: React.ReactNode }) =>
      React.createElement('div', { 'data-testid': `recharts-${name}` }, children);
    const svgComponent = (name: string) => ({ children }: { children?: React.ReactNode }) =>
      React.createElement('svg', { 'data-testid': `recharts-${name}` }, children);
    return {
      Area: component('Area'),
      CartesianGrid: component('CartesianGrid'),
      ComposedChart: svgComponent('ComposedChart'),
      Legend: component('Legend'),
      Line: component('Line'),
      ResponsiveContainer: component('ResponsiveContainer'),
      Tooltip: component('Tooltip'),
      XAxis: component('XAxis'),
      YAxis: component('YAxis'),
    };
  },
  { virtual: true },
);

function makeConfig(overrides: Partial<SimulationRunRequest> = {}): SimulationRunRequest {
  return {
    initial_value: 25000,
    annualized_return: 0.08,
    annualized_volatility: 0.15,
    time_horizon_years: 2,
    num_paths: 500,
    steps_per_year: 2,
    seed: 42,
    periodic_contribution: 0,
    compounding: 'continuous',
    ...overrides,
  };
}

function makeRunDetail(overrides: Partial<SimulationRunDetail> = {}): SimulationRunDetail {
  const config = overrides.config ?? makeConfig();
  const summary = overrides.summary ?? {
    mean_final_value: 30150,
    median_final_value: 29200,
    std_final_value: 6200,
    min_final_value: 17500,
    max_final_value: 52100,
    theoretical_expected_value: 29337.77,
    theoretical_variance: 39200000,
    percentiles: {
      p05: 20100,
      p10: 21800,
      p25: 25100,
      p50: 29200,
      p75: 34200,
      p90: 39100,
      p95: 42500,
      p99: 48800,
    },
    probability_of_loss: 0.22,
    expected_shortfall_p05: 18900,
    max_drawdown_stats: {
      mean_mdd: -0.14,
      median_mdd: -0.12,
      worst_mdd: -0.38,
      best_mdd: -0.01,
    },
  };

  return {
    run_id: 'sim-run-1',
    created_at: '2026-11-28T12:00:00+00:00',
    actual_seed: 42,
    config,
    summary,
    result: {
      ...summary,
      config,
      actual_seed: 42,
      total_steps: 4,
      dt: 0.5,
      percentile_trajectories: {
        p05: [25000, 23200, 21900, 21000, 20100],
        p10: [25000, 24000, 23100, 22400, 21800],
        p25: [25000, 25000, 25100, 25100, 25100],
        p50: [25000, 26000, 27000, 28100, 29200],
        p75: [25000, 27200, 29400, 31800, 34200],
        p90: [25000, 28400, 31700, 35300, 39100],
        p95: [25000, 29100, 33100, 37600, 42500],
        p99: [25000, 30500, 35900, 42000, 48800],
      },
      assumptions: [...CANONICAL_ASSUMPTIONS],
      limitations: [...CANONICAL_LIMITATIONS],
      disclaimer: CANONICAL_DISCLAIMER,
    },
    ...overrides,
  };
}

function makeMockApi(overrides: Partial<SimulationsApi> = {}): jest.Mocked<SimulationsApi> {
  return {
    getCapabilities: jest.fn(async () => ({ mounted: true, capabilities: {} })),
    listRuns: jest.fn(async () => []),
    createRun: jest.fn(async (req) =>
      makeRunDetail({
        run_id: 'sim-created-1',
        actual_seed: req.seed ?? 99,
        config: req,
      }),
    ),
    getRun: jest.fn(async (runId) => makeRunDetail({ run_id: runId })),
    deleteRun: jest.fn(async (runId) => ({ run_id: runId, deleted: true })),
    ...overrides,
  } as jest.Mocked<SimulationsApi>;
}

describe('Simulation validation & deterministic fan-chart math', () => {
  test('parses valid form input to exact S4-PA01 SimulationRunRequest fractions', () => {
    const parsed = parseAndValidateForm(DEFAULT_FORM_VALUES);
    expect(parsed.errors).toEqual([]);
    expect(parsed.request).toEqual({
      initial_value: 25000,
      annualized_return: 0.08,
      annualized_volatility: 0.15,
      time_horizon_years: 10,
      num_paths: 500,
      steps_per_year: 12,
      seed: 42,
      periodic_contribution: 0,
      compounding: 'continuous',
    });
  });

  test('rejects invalid bounds and workload limit exceeding 10M elements', () => {
    expect(
      parseAndValidateForm({ ...DEFAULT_FORM_VALUES, annualizedVolatilityPct: '-5' }).errors,
    ).toContain('Annualized volatility must be 0% or greater (max 2000%).');

    const overloaded = parseAndValidateForm({
      ...DEFAULT_FORM_VALUES,
      numPaths: '50000',
      timeHorizonYears: '100',
      stepsPerYear: '1000',
    });
    expect(overloaded.request).toBeNull();
    expect(overloaded.errors[0]).toMatch(/matrix-element limit/);
  });

  test('computes closed-form zero-volatility oracle and builds fan chart bands', () => {
    const continuous = computeTheoreticalAtTime(makeConfig({ time_horizon_years: 1 }), 1);
    expect(continuous).toBeCloseTo(25000 * Math.exp(0.08), 6);

    const discrete = computeTheoreticalAtTime(
      makeConfig({ compounding: 'annual_discrete', time_horizon_years: 1 }),
      1,
    );
    expect(discrete).toBeCloseTo(25000 * 1.08, 6);

    const points = buildFanChartData(makeRunDetail());
    expect(points).toHaveLength(5);
    expect(points[0].outerBand).toEqual([25000, 25000]);
    expect(points[4].outerBand).toEqual([21800, 39100]);
    expect(points[4].innerBand).toEqual([25100, 34200]);
    expect(points[4].p50).toBe(29200);
  });
});

describe('SimulationsPage UI & S4-PA01 HTTP contract', () => {
  afterEach(() => {
    clearActiveAuthSession();
    setActiveLocalSessionToken(null);
  });

  test('keeps assumptions panel always visible during loading, error, and empty states', async () => {
    let rejectList!: (err: Error) => void;
    const api = makeMockApi({
      listRuns: jest.fn(
        () =>
          new Promise<SimulationRunSummary[]>((_resolve, reject) => {
            rejectList = reject;
          }),
      ),
    });

    render(<SimulationsPage api={api} />);

    // Loading state
    expect(screen.getByTestId('simulations-loading')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
    expect(screen.getByTestId('simulations-capability-badge')).toHaveTextContent('ANALYTICAL');
    expect(screen.getByTestId('simulations-footer')).toHaveTextContent('ANALYTICAL');

    // Error state
    rejectList(new SimulationsApiError('Simulation storage unavailable', 'SIMULATION_STORE_UNAVAILABLE', { status: 503 }));
    expect(await screen.findByTestId('simulations-error')).toHaveTextContent(
      'Simulation storage unavailable',
    );
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();

    // Retry into empty state
    api.listRuns.mockResolvedValueOnce([]);
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('simulations-empty')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });

  test('loads saved run detail, renders Recharts fan chart, and toggles to accessible percentile table', async () => {
    const detail = makeRunDetail();
    const api = makeMockApi({
      listRuns: jest.fn(async () => [
        {
          run_id: detail.run_id,
          created_at: detail.created_at,
          actual_seed: detail.actual_seed,
          config: detail.config,
          summary: detail.summary,
        },
      ]),
      getRun: jest.fn(async () => detail),
    });

    render(<SimulationsPage api={api} />);

    expect(await screen.findByTestId('simulation-fan-chart')).toBeInTheDocument();
    expect(screen.getByTestId('recharts-ComposedChart')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
    expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 42');
    expect(screen.getByTestId('simulation-summary')).toHaveTextContent('$29,200.00');

    // Toggle to table view
    fireEvent.click(screen.getByTestId('toggle-fan-view'));
    expect(await screen.findByTestId('simulation-percentile-table')).toBeInTheDocument();
    expect(screen.getByText('Yr 2')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });

  test('submits new simulation, handles delete, and preserves assumptions on validation error', async () => {
    const api = makeMockApi({ listRuns: jest.fn(async () => []) });
    render(<SimulationsPage api={api} />);

    expect(await screen.findByTestId('simulations-empty')).toBeInTheDocument();

    // Validation error check
    fireEvent.change(screen.getByLabelText('Volatility (% p.a.)'), { target: { value: '-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Run Simulation/i }));
    expect(await screen.findByTestId('simulation-validation-error')).toBeInTheDocument();
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();

    // Apply zero-vol preset and submit
    fireEvent.click(screen.getByTestId('preset-zero-vol'));
    fireEvent.change(screen.getByLabelText('Seed (optional)'), { target: { value: '123' } });
    fireEvent.click(screen.getByRole('button', { name: /Run Simulation/i }));

    await waitFor(() => {
      expect(api.createRun).toHaveBeenCalledWith(
        expect.objectContaining({
          annualized_volatility: 0,
          seed: 123,
        }),
      );
      expect(screen.getByTestId('saved-runs-list')).toHaveTextContent('Seed 123');
    });

    // Delete saved run
    fireEvent.click(screen.getByRole('button', { name: 'Delete run sim-created-1' }));
    await waitFor(() => {
      expect(api.deleteRun).toHaveBeenCalledWith('sim-created-1');
      expect(screen.getByTestId('saved-runs-empty')).toBeInTheDocument();
    });
  });

  test('createSimulationsApi sends Bearer token to /api/v1/simulations and enforces 404 isolation', async () => {
    const detail = makeRunDetail({ run_id: 'run-http-1', actual_seed: 7 });
    const fetchMock = jest
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: true, data: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ success: true, data: detail }), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Simulation run not found.' }), {
          status: 404,
          headers: { 'Content-Type': 'application/json' },
        }),
      );

    setActiveLocalSessionToken('local-bearer-token-xyz');
    const httpApi = createSimulationsApi({
      apiClient: createApiClient({ baseUrl: 'http://127.0.0.1:8000', fetchImpl: fetchMock as unknown as typeof fetch }),
      getCapabilitiesFn: async () => ({ mounted: true, capabilities: {} }),
    });

    const runs = await httpApi.listRuns();
    expect(runs).toEqual([]);
    const created = await httpApi.createRun(makeConfig({ seed: 7 }));
    expect(created.run_id).toBe('run-http-1');

    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      'http://127.0.0.1:8000/api/v1/simulations',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer local-bearer-token-xyz',
        }),
      }),
    );

    await expect(httpApi.getRun('other-users-run')).rejects.toThrow(
      'Simulation run not found.',
    );
  });

  test('loads a selected saved run into form and assumptions, and handles 401 auth errors cleanly', async () => {
    const firstDetail = makeRunDetail({ run_id: 'run-a', actual_seed: 11 });
    const secondConfig = makeConfig({
      initial_value: 40000,
      annualized_return: 0.06,
      annualized_volatility: 0.1,
      time_horizon_years: 5,
      seed: 88,
    });
    const secondDetail = makeRunDetail({
      run_id: 'run-b',
      actual_seed: 88,
      config: secondConfig,
    });

    const api = makeMockApi({
      listRuns: jest.fn(async () => [
        {
          run_id: firstDetail.run_id,
          created_at: firstDetail.created_at,
          actual_seed: firstDetail.actual_seed,
          config: firstDetail.config,
          summary: firstDetail.summary,
        },
        {
          run_id: secondDetail.run_id,
          created_at: secondDetail.created_at,
          actual_seed: secondDetail.actual_seed,
          config: secondDetail.config,
          summary: secondDetail.summary,
        },
      ]),
      getRun: jest.fn(async (runId) =>
        runId === 'run-b' ? secondDetail : firstDetail,
      ),
    });

    render(<SimulationsPage api={api} />);
    await waitFor(() => {
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 11');
    });

    const loadButtons = screen.getAllByRole('button', { name: 'Load Run' });
    fireEvent.click(loadButtons[1]);

    await waitFor(() => {
      expect(api.getRun).toHaveBeenCalledWith('run-b');
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 88');
      expect(screen.getByLabelText('Initial Capital (USD)')).toHaveValue(40000);
    });

    api.createRun.mockRejectedValueOnce(
      new SimulationsApiError(
        'Authentication is required to run or inspect saved simulations.',
        'AUTHENTICATION_REQUIRED',
        { status: 401 },
      ),
    );
    fireEvent.click(screen.getByRole('button', { name: /Run Simulation/i }));
    expect(await screen.findByTestId('simulations-error')).toHaveTextContent(
      'Authentication is required to run or inspect saved simulations.',
    );
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });

  test('ignores stale historical run response when a newer run is loaded quickly (race condition)', async () => {
    const runA = makeRunDetail({ run_id: 'run-a', actual_seed: 11 });
    const runB = makeRunDetail({
      run_id: 'run-b',
      actual_seed: 77,
      config: makeConfig({ initial_value: 33000, seed: 77 }),
    });
    const runC = makeRunDetail({
      run_id: 'run-c',
      actual_seed: 99,
      config: makeConfig({ initial_value: 55000, seed: 99 }),
    });

    let resolveRunB!: (detail: SimulationRunDetail) => void;
    let resolveRunC!: (detail: SimulationRunDetail) => void;

    const api = makeMockApi({
      listRuns: jest.fn(async () => [runA, runB, runC].map((r) => ({
        run_id: r.run_id,
        created_at: r.created_at,
        actual_seed: r.actual_seed,
        config: r.config,
        summary: r.summary,
      }))),
      getRun: jest.fn((runId: string) => {
        if (runId === 'run-b') {
          return new Promise<SimulationRunDetail>((resolve) => {
            resolveRunB = resolve;
          });
        }
        if (runId === 'run-c') {
          return new Promise<SimulationRunDetail>((resolve) => {
            resolveRunC = resolve;
          });
        }
        return Promise.resolve(runA);
      }),
    });

    render(<SimulationsPage api={api} />);
    await waitFor(() => {
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 11');
    });

    const loadButtons = screen.getAllByRole('button', { name: 'Load Run' });
    // Trigger slow Run B, then immediately trigger fast Run C
    fireEvent.click(loadButtons[1]);
    fireEvent.click(loadButtons[2]);

    await act(async () => {
      resolveRunC(runC);
    });

    await waitFor(() => {
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 99');
      expect(screen.getByLabelText('Initial Capital (USD)')).toHaveValue(55000);
    });

    // Late resolution of stale Run B must NOT overwrite Run C
    await act(async () => {
      resolveRunB(runB);
    });

    expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 99');
    expect(screen.getByLabelText('Initial Capital (USD)')).toHaveValue(55000);
    expect(screen.queryByText(/Seed: 77/)).not.toBeInTheDocument();
  });

  test('clears deleted active run immediately and shows warning when fallback run load fails', async () => {
    const run1 = makeRunDetail({
      run_id: 'run-del-1',
      actual_seed: 11,
      summary: {
        ...makeRunDetail().summary,
        median_final_value: 29200,
      },
    });
    const run2Summary: SimulationRunSummary = {
      run_id: 'run-next-2',
      created_at: '2026-11-28T13:00:00+00:00',
      actual_seed: 22,
      config: makeConfig({ initial_value: 45000, seed: 22 }),
      summary: {
        ...makeRunDetail().summary,
        median_final_value: 51000,
      },
    };

    const api = makeMockApi({
      listRuns: jest.fn(async () => [
        {
          run_id: run1.run_id,
          created_at: run1.created_at,
          actual_seed: run1.actual_seed,
          config: run1.config,
          summary: run1.summary,
        },
        run2Summary,
      ]),
      getRun: jest.fn(async (runId: string) => {
        if (runId === 'run-del-1') {
          return run1;
        }
        throw new SimulationsApiError('Next run fetch timed out', 'REQUEST_TIMEOUT', {
          status: 504,
        });
      }),
      deleteRun: jest.fn(async (runId: string) => ({ run_id: runId, deleted: true })),
    });

    render(<SimulationsPage api={api} />);
    await waitFor(() => {
      expect(screen.getByTestId('assumptions-seed-badge')).toHaveTextContent('Seed: 11');
      expect(screen.getByTestId('simulation-summary')).toHaveTextContent('$29,200.00');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Delete run run-del-1' }));

    await waitFor(() => {
      expect(api.deleteRun).toHaveBeenCalledWith('run-del-1');
      // Deleted active run must be cleared immediately
      expect(screen.queryByTestId('simulation-summary')).not.toBeInTheDocument();
      expect(screen.queryByTestId('simulation-fan-chart')).not.toBeInTheDocument();
      // Must NOT show a misleading deletion error
      expect(screen.queryByTestId('simulations-error')).not.toBeInTheDocument();
      // Must surface a separate fallback-load warning
      expect(screen.getByTestId('simulations-warning')).toHaveTextContent(
        /Simulation run was deleted, but loading the next saved run failed: Next run fetch timed out/,
      );
    });

    // Empty state + remaining saved run + always-visible assumptions remain intact
    expect(screen.getByTestId('simulations-empty')).toBeInTheDocument();
    expect(screen.getByTestId('saved-runs-list')).toHaveTextContent('Seed 22');
    expect(screen.getByTestId('assumptions-panel')).toBeVisible();
  });
});
