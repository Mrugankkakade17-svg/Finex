import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { setActiveLocalSessionToken } from '../services/platformApi';
import {
  DATED_RETIREMENT_SCHEMES,
  DEFAULT_RETIREMENT_INPUT,
  RetirementClient,
  RetirementPage,
  calculateDeterministicRetirementPlan,
  computeGlidepathWeights,
  computeRequiredCorpusAtRetirement,
  configureRetirementService,
  resetFixtureRetirementPlans,
  resetRetirementServiceConfig,
  retirementService,
  validateRetirementInput,
} from './RetirementPage';

describe('Deterministic retirement math, glidepath & validation', () => {
  test('matches exact closed-form arithmetic when returns and inflation are zero', () => {
    const plan = calculateDeterministicRetirementPlan({
      ...DEFAULT_RETIREMENT_INPUT,
      currentAge: 40,
      retirementAge: 50,
      lifeExpectancy: 60,
      currentCorpus: 10000,
      monthlyContribution: 1000,
      annualContributionStepUpPct: 0,
      desiredMonthlyIncomeToday: 1000,
      preRetirementReturnPct: 0,
      postRetirementReturnPct: 0,
      annualInflationPct: 0,
      withdrawalRatePct: 4,
    });

    expect(plan.summary.projectedCorpusNominal).toBe(130000);
    expect(plan.summary.projectedCorpusReal).toBe(130000);
    // 1000 * 12 / 0.04 = 300000
    expect(plan.summary.requiredCorpusNominal).toBe(300000);
    expect(plan.summary.shortfallOrSurplusNominal).toBe(-170000);
    expect(plan.summary.sustainsThroughLifeExpectancy).toBe(true);
    expect(plan.summary.depletionAge).toBeNull();
    expect(plan.trajectory[plan.trajectory.length - 1].endingBalanceNominal).toBe(10000);
  });

  test('matches S4-LI01/S4-LI02 annuity-due accumulation and withdrawal-rate target for non-zero returns', () => {
    const plan = calculateDeterministicRetirementPlan({
      ...DEFAULT_RETIREMENT_INPUT,
      currentAge: 30,
      retirementAge: 60,
      lifeExpectancy: 90,
      currentCorpus: 25000,
      monthlyContribution: 1000,
      annualContributionStepUpPct: 0,
      desiredMonthlyIncomeToday: 3500,
      preRetirementReturnPct: 8.5,
      postRetirementReturnPct: 8.5,
      annualInflationPct: 4.5,
      withdrawalRatePct: 4,
    });

    // Closed-form annuity-due check:
    // P*(1+r)^n + C*(1+r)*(((1+r)^n - 1)/r) with P=25000, C=1000, r=0.085/12, n=360
    expect(plan.summary.projectedCorpusNominal).toBe(1979710.68);
    // Trajectory at retirement age must equal summary projectedCorpusNominal (chart parity)
    const retirementPoint = plan.trajectory.find((pt) => pt.age === 60);
    expect(retirementPoint?.endingBalanceNominal).toBe(1979710.68);

    // S4-LI02 required_corpus = round(round(3500 * 1.045^30, 2) * 12 / 0.04, 2)
    expect(plan.summary.requiredCorpusNominal).toBe(3932583);
    expect(plan.scenarios[0].requiredCorpusNominal).toBe(3932583);
    expect(plan.summary.fundedRatioPct).toBe(50.34);
  });

  test('detects early corpus depletion and computes recommended monthly contribution for target corpus', () => {
    const plan = calculateDeterministicRetirementPlan({
      ...DEFAULT_RETIREMENT_INPUT,
      currentAge: 45,
      retirementAge: 60,
      lifeExpectancy: 85,
      currentCorpus: 5000,
      monthlyContribution: 200,
      annualContributionStepUpPct: 0,
      desiredMonthlyIncomeToday: 4000,
      preRetirementReturnPct: 7,
      postRetirementReturnPct: 5,
      annualInflationPct: 4,
      withdrawalRatePct: 4,
    });

    expect(plan.summary.sustainsThroughLifeExpectancy).toBe(false);
    expect(plan.summary.depletionAge).not.toBeNull();
    expect(plan.summary.depletionAge!).toBeGreaterThanOrEqual(60);
    expect(plan.summary.depletionAge!).toBeLessThan(85);
    expect(plan.summary.recommendedMonthlyContribution).toBeGreaterThan(200);

    const fundedPlan = calculateDeterministicRetirementPlan({
      ...plan.input,
      monthlyContribution: plan.summary.recommendedMonthlyContribution,
    });
    expect(fundedPlan.summary.fundedRatioPct).toBeGreaterThanOrEqual(100);
    expect(fundedPlan.summary.sustainsThroughLifeExpectancy).toBe(true);
  });

  test('computeRequiredCorpusAtRetirement honors withdrawalRatePct contract', () => {
    const req4 = computeRequiredCorpusAtRetirement(3500, 30, 4.5, 4);
    const req5 = computeRequiredCorpusAtRetirement(3500, 30, 4.5, 5);
    expect(req4).toBe(3932583);
    expect(req5).toBeLessThan(req4);
  });

  test('glidepath weights are non-negative, sum to 100%, and de-risk with age', () => {
    const profiles = ['conservative', 'moderate', 'growth'] as const;
    profiles.forEach((profile) => {
      const young = computeGlidepathWeights(25, 25, 60, 85, profile);
      const mid = computeGlidepathWeights(45, 25, 60, 85, profile);
      const retired = computeGlidepathWeights(60, 25, 60, 85, profile);
      const late = computeGlidepathWeights(80, 25, 60, 85, profile);

      [young, mid, retired, late].forEach((w) => {
        expect(w.equityPct).toBeGreaterThanOrEqual(0);
        expect(w.debtPct).toBeGreaterThanOrEqual(0);
        expect(w.cashPct).toBeGreaterThanOrEqual(0);
        expect(w.equityPct + w.debtPct + w.cashPct).toBe(100);
      });

      expect(young.equityPct).toBeGreaterThanOrEqual(mid.equityPct);
      expect(mid.equityPct).toBeGreaterThanOrEqual(retired.equityPct);
      expect(retired.equityPct).toBeGreaterThanOrEqual(late.equityPct);
    });
  });

  test('validates age ordering and numeric bounds', () => {
    expect(validateRetirementInput(DEFAULT_RETIREMENT_INPUT)).toEqual([]);
    expect(
      validateRetirementInput({ ...DEFAULT_RETIREMENT_INPUT, planName: '   ' })
    ).toContain('Plan name is required.');
    expect(
      validateRetirementInput({ ...DEFAULT_RETIREMENT_INPUT, retirementAge: 30 })
    ).toContain('Retirement age must be greater than current age and at most 90.');
    expect(
      validateRetirementInput({ ...DEFAULT_RETIREMENT_INPUT, lifeExpectancy: 60 })
    ).toContain('Life expectancy age must be greater than retirement age and at most 105.');
    expect(
      validateRetirementInput({ ...DEFAULT_RETIREMENT_INPUT, desiredMonthlyIncomeToday: 0 })
    ).toContain('Desired monthly retirement income must be greater than 0.');
    expect(
      validateRetirementInput({ ...DEFAULT_RETIREMENT_INPUT, withdrawalRatePct: 0 })
    ).toContain('Withdrawal rate must be greater than 0% and at most 10%.');
  });

  test('every dated retirement scheme includes an explicit source and effectiveDate', () => {
    expect(DATED_RETIREMENT_SCHEMES.length).toBeGreaterThanOrEqual(4);
    DATED_RETIREMENT_SCHEMES.forEach((scheme) => {
      expect(scheme.source.trim().length).toBeGreaterThan(0);
      expect(scheme.effectiveDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    });
  });
});

describe('RetirementPage UI states, concurrency & S4-LI02 integration contracts', () => {
  beforeEach(() => {
    resetRetirementServiceConfig();
    resetFixtureRetirementPlans();
    setActiveLocalSessionToken(null);
  });

  afterEach(() => {
    resetRetirementServiceConfig();
    resetFixtureRetirementPlans();
    setActiveLocalSessionToken(null);
  });

  test('retrieves live bearer token from canonical platformApi in-memory session', async () => {
    setActiveLocalSessionToken('canonical_platform_bearer_xyz');
    const mockFetch = jest.fn().mockResolvedValueOnce({
      status: 200,
      ok: true,
      json: async () => ({ data: [] }),
    });

    configureRetirementService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
    });

    await retirementService.listPlans();

    expect(mockFetch).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/api/v1/retirement/plans',
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer canonical_platform_bearer_xyz',
        }),
      })
    );
  });

  test('renders loading state, error state with retry recovery, and capability labels', async () => {
    let rejectFirst!: (reason?: unknown) => void;
    let callCount = 0;
    const flakeyClient: RetirementClient = {
      listPlans: () => {
        callCount += 1;
        if (callCount === 1) {
          return new Promise((_resolve, reject) => {
            rejectFirst = reject;
          });
        }
        return Promise.resolve([]);
      },
      savePlan: jest.fn(),
      getPlan: jest.fn(),
      deletePlan: jest.fn(),
      listSchemes: () => Promise.resolve(DATED_RETIREMENT_SCHEMES),
    };

    render(<RetirementPage client={flakeyClient} />);

    expect(screen.getByTestId('retirement-loading')).toBeInTheDocument();
    expect(screen.getByTestId('retirement-capability-badge')).toHaveTextContent('ANALYTICAL');
    expect(screen.getByTestId('retirement-footer')).toHaveTextContent('ANALYTICAL');

    rejectFirst(new Error('Retirement service unavailable'));
    expect(await screen.findByTestId('retirement-error')).toHaveTextContent(
      'Retirement service unavailable'
    );

    fireEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
  });

  test('renders trajectory chart, toggles real/nominal & schedule table, glidepath, and dated schemes', async () => {
    render(<RetirementPage />);

    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
    expect(screen.getByTestId('retirement-age-marker')).toBeInTheDocument();
    expect(screen.getByTestId('glidepath-schedule')).toHaveTextContent('Age 60');
    expect(screen.getByTestId('retirement-scenarios-panel')).toHaveTextContent('Retire 2 Years Later');
    expect(screen.getByTestId('dated-schemes-panel')).toHaveTextContent('Effective: 2023-04-01');
    expect(screen.getByTestId('saved-plans-empty')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-value-mode'));
    expect(screen.getByTestId('toggle-value-mode')).toHaveTextContent('Show Nominal');

    fireEvent.click(screen.getByTestId('toggle-schedule-table'));
    expect(await screen.findByTestId('retirement-schedule-table')).toBeInTheDocument();
    expect(screen.getByText('Age 60')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-schedule-table'));
    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
  });

  test('saves a new retirement plan and deletes it cleanly to empty state in fixture mode', async () => {
    render(<RetirementPage />);
    await screen.findByTestId('retirement-trajectory-chart');

    fireEvent.change(screen.getByLabelText('Plan Name'), {
      target: { value: 'Early Freedom 55' },
    });
    fireEvent.change(screen.getByLabelText('Retirement Age'), {
      target: { value: '55' },
    });
    fireEvent.click(screen.getByRole('button', { name: /calculate & save plan/i }));

    await waitFor(() => {
      expect(screen.getByTestId('saved-plans-list')).toHaveTextContent('Early Freedom 55');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Delete Early Freedom 55' }));

    await waitFor(() => {
      expect(screen.getByTestId('saved-plans-empty')).toBeInTheDocument();
      expect(screen.getByTestId('retirement-empty')).toBeInTheDocument();
    });
  });

  test('guards against out-of-order concurrent Load Plan / Refresh requests and disables buttons while busy', async () => {
    const planA = calculateDeterministicRetirementPlan(
      { ...DEFAULT_RETIREMENT_INPUT, planName: 'Plan Alpha', retirementAge: 58 },
      { planId: 'plan_alpha' }
    );
    const planB = calculateDeterministicRetirementPlan(
      { ...DEFAULT_RETIREMENT_INPUT, planName: 'Plan Beta', retirementAge: 62 },
      { planId: 'plan_beta' }
    );

    let resolveGetPlanA!: (plan: typeof planA) => void;
    let listCall = 0;
    const raceClient: RetirementClient = {
      listPlans: () => {
        listCall += 1;
        return Promise.resolve(listCall === 1 ? [planA, planB] : [planB, planA]);
      },
      savePlan: jest.fn(),
      getPlan: () =>
        new Promise((resolve) => {
          resolveGetPlanA = resolve;
        }),
      deletePlan: jest.fn(),
      listSchemes: () => Promise.resolve(DATED_RETIREMENT_SCHEMES),
    };

    render(<RetirementPage client={raceClient} />);

    await screen.findByTestId('saved-plans-list');
    const loadButtons = screen.getAllByRole('button', { name: 'Load Plan' });

    // Trigger stale getPlan(plan_alpha) which remains pending
    fireEvent.click(loadButtons[0]);

    // While submitting, Load Plan buttons must be disabled
    screen.getAllByRole('button', { name: 'Load Plan' }).forEach((btn) => {
      expect(btn).toBeDisabled();
    });

    // Trigger newer refresh (listPlans returns Plan Beta first)
    fireEvent.click(screen.getByRole('button', { name: /refresh/i }));
    await waitFor(() => {
      expect(screen.getByLabelText('Plan Name')).toHaveValue('Plan Beta');
    });

    // Now resolve the older deferred getPlan(plan_alpha); it must NOT overwrite Plan Beta
    await act(async () => {
      resolveGetPlanA(planA);
    });
    expect(screen.getByLabelText('Plan Name')).toHaveValue('Plan Beta');
  });

  test('shows validation error when retirement age is invalid', async () => {
    render(<RetirementPage />);
    await screen.findByTestId('retirement-trajectory-chart');

    fireEvent.change(screen.getByLabelText('Retirement Age'), {
      target: { value: '25' },
    });
    fireEvent.click(screen.getByRole('button', { name: /calculate & save plan/i }));

    expect(await screen.findByTestId('retirement-validation-error')).toHaveTextContent(
      'Retirement age must be greater than current age and at most 90.'
    );
  });

  test('integrates with S4-LI02 /api/v1/retirement/plans contract with chart parity and user-scoped 404 isolation', async () => {
    // Exact S4-LI02 backend calculation values for these inputs:
    // Age 30->60, corpus=25000, contrib=1000, expenses=3500, return=8.5%, inflation=4.5%, wr=4%
    const sampleS4Li02Response = {
      plan_id: 'ret-user-a-001',
      title: 'S4-LI02 Verified Plan',
      inputs: {
        title: 'S4-LI02 Verified Plan',
        current_age: 30,
        retirement_age: 60,
        life_expectancy: 90,
        current_corpus: '25000',
        monthly_contribution: '1000',
        monthly_expenses: '3500',
        expected_annual_return_pct: '8.5',
        inflation_pct: '4.5',
        withdrawal_rate_pct: '4.0',
      },
      calculation: {
        years_to_retirement: 30,
        retirement_years: 30,
        projected_corpus: '1979710.68',
        monthly_expenses_at_retirement: '13108.61',
        annual_expenses_at_retirement: '157303.32',
        required_corpus: '3932583.00',
        funded_ratio_pct: '50.34',
        assumptions: [
          'Monthly contributions are added at the beginning of each month.',
          'Returns and inflation remain constant over the projection period.',
        ],
      },
      created_at: '2026-11-28T12:00:00Z',
    };

    const mockFetch = jest
      .fn()
      // Initial GET /api/v1/retirement/plans -> empty
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ message: 'Retirement plans retrieved successfully', data: [] }),
      })
      // Initial GET /api/v1/retirement/schemes
      .mockResolvedValueOnce({
        status: 404,
        ok: false,
        json: async () => ({ detail: 'Not found' }),
      })
      // POST /api/v1/retirement/plans
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({
          message: 'Retirement plan calculated and saved successfully',
          data: sampleS4Li02Response,
        }),
      })
      // GET /api/v1/retirement/plans/{id} -> 404 cross-user isolation
      .mockResolvedValueOnce({
        status: 404,
        ok: false,
        json: async () => ({ detail: 'Retirement plan not found.' }),
      });

    configureRetirementService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
      getAuthToken: () => 'bearer_token_ret_123',
    });

    render(<RetirementPage />);

    expect(screen.getByTestId('retirement-capability-badge')).toHaveTextContent('Live API');
    expect(await screen.findByTestId('retirement-empty')).toBeInTheDocument();
    expect(screen.getByTestId('saved-plans-empty')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /calculate & save plan/i }));

    await waitFor(() => {
      expect(screen.getByTestId('retirement-trajectory-chart')).toBeInTheDocument();
      expect(screen.getByTestId('saved-plans-list')).toHaveTextContent('S4-LI02 Verified Plan');
      expect(screen.getByTestId('retirement-summary')).toHaveTextContent('50.34%');
      expect(screen.getByTestId('retirement-summary')).toHaveTextContent('$1,979,710.68 USD');
      expect(screen.getByTestId('retirement-summary')).toHaveTextContent('$3,932,583.00 USD');
    });

    // Verify chart inspector at retirement age 60 matches backend projected_corpus exactly
    expect(screen.getByTestId('retirement-age-inspector')).toHaveTextContent('$1,979,710.68 USD');

    expect(mockFetch).toHaveBeenNthCalledWith(
      3,
      'http://127.0.0.1:8000/api/v1/retirement/plans',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer bearer_token_ret_123',
        }),
      })
    );

    const postBody = JSON.parse(
      (mockFetch.mock.calls[2][1] as RequestInit).body as string
    );
    expect(postBody).toEqual(
      expect.objectContaining({
        title: 'Core Retirement Plan',
        current_age: 30,
        retirement_age: 60,
        monthly_expenses: 3500,
        expected_annual_return_pct: 8.5,
        inflation_pct: 4.5,
        withdrawal_rate_pct: 4,
      })
    );

    fireEvent.click(screen.getByRole('button', { name: 'Load Plan' }));
    expect(await screen.findByTestId('retirement-error')).toHaveTextContent(
      'Retirement plan not found for the current user.'
    );
  });
});
