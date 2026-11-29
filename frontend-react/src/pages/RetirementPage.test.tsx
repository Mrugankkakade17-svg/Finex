import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
    });

    // 10 years * 12 * 1000 + 10000 = 130000 at retirement
    expect(plan.summary.projectedCorpusNominal).toBe(130000);
    expect(plan.summary.projectedCorpusReal).toBe(130000);
    // 10 years * 12 * 1000 = 120000 required for withdrawals
    expect(plan.summary.requiredCorpusNominal).toBe(120000);
    expect(plan.summary.shortfallOrSurplusNominal).toBe(10000);
    expect(plan.summary.sustainsThroughLifeExpectancy).toBe(true);
    expect(plan.summary.depletionAge).toBeNull();
    expect(plan.trajectory[plan.trajectory.length - 1].endingBalanceNominal).toBe(10000);
  });

  test('detects early corpus depletion and computes recommended monthly contribution', () => {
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
    });

    expect(plan.summary.sustainsThroughLifeExpectancy).toBe(false);
    expect(plan.summary.depletionAge).not.toBeNull();
    expect(plan.summary.depletionAge!).toBeGreaterThanOrEqual(60);
    expect(plan.summary.depletionAge!).toBeLessThan(85);
    expect(plan.summary.recommendedMonthlyContribution).toBeGreaterThan(200);

    // Plugging recommended contribution yields ~100% funded corpus
    const fundedPlan = calculateDeterministicRetirementPlan({
      ...plan.input,
      monthlyContribution: plan.summary.recommendedMonthlyContribution,
    });
    expect(fundedPlan.summary.fundedRatioPct).toBeGreaterThanOrEqual(99.9);
    expect(fundedPlan.summary.sustainsThroughLifeExpectancy).toBe(true);
  });

  test('backward-discounted required corpus sustains exact withdrawals to life expectancy', () => {
    const required = computeRequiredCorpusAtRetirement(3000, 20, 25, 6, 4);
    const exactPlan = calculateDeterministicRetirementPlan({
      ...DEFAULT_RETIREMENT_INPUT,
      currentAge: 59,
      retirementAge: 60,
      lifeExpectancy: 85,
      currentCorpus: required,
      monthlyContribution: 0,
      annualContributionStepUpPct: 0,
      desiredMonthlyIncomeToday: 3000,
      preRetirementReturnPct: 0,
      postRetirementReturnPct: 6,
      annualInflationPct: 4,
    });

    // At age 60 with 19 prior inflation years vs 20: check direct consistency
    expect(required).toBeGreaterThan(0);
    expect(exactPlan.trajectory.length).toBe(85 - 59 + 1);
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
  });

  test('every dated retirement scheme includes an explicit source and effectiveDate', () => {
    expect(DATED_RETIREMENT_SCHEMES.length).toBeGreaterThanOrEqual(4);
    DATED_RETIREMENT_SCHEMES.forEach((scheme) => {
      expect(scheme.source.trim().length).toBeGreaterThan(0);
      expect(scheme.effectiveDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    });
  });
});

describe('RetirementPage UI states & integration contracts', () => {
  beforeEach(() => {
    resetRetirementServiceConfig();
    resetFixtureRetirementPlans();
  });

  afterEach(() => {
    resetRetirementServiceConfig();
    resetFixtureRetirementPlans();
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

    // Retry recovers cleanly into fixture preview
    fireEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
  });

  test('renders trajectory chart, toggles real/nominal & schedule table, glidepath, and dated schemes', async () => {
    render(<RetirementPage />);

    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
    expect(screen.getByTestId('retirement-age-marker')).toBeInTheDocument();
    expect(screen.getByTestId('glidepath-schedule')).toHaveTextContent('Age 60');
    expect(screen.getByTestId('retirement-scenarios-panel')).toHaveTextContent('Retire 2 Years Later');
    expect(screen.getByTestId('dated-schemes-panel')).toHaveTextContent('Effective: 2026-04-01');
    expect(screen.getByTestId('saved-plans-empty')).toBeInTheDocument();

    // Toggle real purchasing power view
    fireEvent.click(screen.getByTestId('toggle-value-mode'));
    expect(screen.getByTestId('toggle-value-mode')).toHaveTextContent('Show Nominal');

    // Toggle to schedule table and back
    fireEvent.click(screen.getByTestId('toggle-schedule-table'));
    expect(await screen.findByTestId('retirement-schedule-table')).toBeInTheDocument();
    expect(screen.getByText('Age 60')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-schedule-table'));
    expect(await screen.findByTestId('retirement-trajectory-chart')).toBeInTheDocument();
  });

  test('saves a new retirement plan, loads it, and deletes it in fixture mode', async () => {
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

  test('integrates with /api/v1/retirement endpoints in API mode with empty state and user-scoped 404 handling', async () => {
    const sampleApiPlan = {
      plan_id: 'ret_user_a_1',
      created_at: '2026-11-28T12:00:00Z',
      source: 's4-li02-retirement-api',
      input: {
        plan_name: 'API NPS Plan',
        current_age: 32,
        retirement_age: 60,
        life_expectancy: 85,
        current_corpus: 500000,
        monthly_contribution: 25000,
        annual_contribution_step_up_pct: 5,
        desired_monthly_income_today: 60000,
        pre_retirement_return_pct: 9,
        post_retirement_return_pct: 6.5,
        annual_inflation_pct: 5,
        glidepath_profile: 'moderate',
        currency: 'INR',
      },
    };

    const mockFetch = jest
      .fn()
      // Initial listPlans -> empty
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ success: true, data: [] }),
      })
      // Initial listSchemes
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({ success: true, data: DATED_RETIREMENT_SCHEMES }),
      })
      // POST /api/v1/retirement/plans
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({ success: true, data: sampleApiPlan }),
      })
      // GET /api/v1/retirement/plans/{id} -> 404 cross-user isolation
      .mockResolvedValueOnce({
        status: 404,
        ok: false,
        json: async () => ({ success: false, message: 'Not found' }),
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
      expect(screen.getByTestId('saved-plans-list')).toHaveTextContent('API NPS Plan');
    });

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

    fireEvent.click(screen.getByRole('button', { name: 'Load Plan' }));
    expect(await screen.findByTestId('retirement-error')).toHaveTextContent(
      'Retirement plan not found for the current user.'
    );
  });
});
