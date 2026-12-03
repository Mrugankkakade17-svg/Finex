import { expect, test } from '@playwright/test';
import {
  fulfillApiJson,
  fulfillApiOptions,
  resetE2EFixture,
  signInAndCompleteOnboarding,
} from './test-helpers';

type Goal = {
  goal_id: string;
  title: string;
  target_amount: string;
  current_amount: string;
  horizon_years: number;
  monthly_contribution: string;
  expected_annual_return_pct: string;
  projected_final_amount: string;
  shortfall_or_surplus: string;
  is_on_track: boolean;
  assumptions_statement: string;
  projections: Array<Record<string, string | number>>;
  target_date: string | null;
};

function buildProgress(goal: Goal): Record<string, unknown> {
  const current = Number(goal.current_amount);
  const target = Number(goal.target_amount);
  return {
    goal_id: goal.goal_id,
    title: goal.title,
    target_amount: goal.target_amount,
    current_amount: goal.current_amount,
    remaining_amount: (target - current).toFixed(2),
    surplus_amount: Math.max(0, current - target).toFixed(2),
    progress_pct: ((current / target) * 100).toFixed(2),
    total_contributed: goal.current_amount,
    contributions_count: 0,
    last_contribution_date: null,
    as_of_date: '2026-12-03',
    target_date: goal.target_date,
    horizon_years: goal.horizon_years,
    months_remaining: goal.horizon_years * 12,
    is_overdue: false,
    is_completed: current >= target,
    configured_monthly_contribution: goal.monthly_contribution,
    expected_annual_return_pct: goal.expected_annual_return_pct,
    required_monthly_contribution: null,
    monthly_contribution_gap: null,
    is_on_track: goal.is_on_track,
    formula_summary: 'Annuity-due deterministic compounding formula.',
    assumptions_statement: goal.assumptions_statement,
  };
}

test.describe('E2E 3: Goal to retirement to digital twin journey', () => {
  test('creates a goal, saves a retirement plan, and runs a twin what-if simulation', async ({
    page,
    request,
  }) => {
    await resetE2EFixture(request);

    const goals: Goal[] = [];
    let nextGoalId = 1;

    await page.route('**/api/v1/capabilities', async (route) => {
      if (route.request().method() === 'OPTIONS') {
        await fulfillApiOptions(route);
        return;
      }
      await fulfillApiJson(route, {
        capabilities: { goals: true, alerts: true, retirement: true, digital_twin: true },
      });
    });
    await page.route('**/api/v1/goals**', async (route) => {
      const request = route.request();
      if (request.method() === 'OPTIONS') {
        await fulfillApiOptions(route);
        return;
      }

      const path = new URL(request.url()).pathname;
      if (path === '/api/v1/goals' && request.method() === 'GET') {
        await fulfillApiJson(route, goals);
      } else if (path === '/api/v1/goals' && request.method() === 'POST') {
        const input = request.postDataJSON() as Record<string, unknown>;
        const target = Number(input.target_amount);
        const current = Number(input.current_amount);
        const horizon = Number(input.horizon_years);
        const monthly = Number(input.monthly_contribution);
        const annualReturn = Number(input.expected_annual_return_pct);
        const projected = current * (1 + annualReturn / 1200) ** (horizon * 12) +
          monthly * (((1 + annualReturn / 1200) ** (horizon * 12) - 1) / (annualReturn / 1200 || 1)) * (1 + annualReturn / 1200);
        const goal: Goal = {
          goal_id: `e2e-goal-${nextGoalId++}`,
          title: String(input.title),
          target_amount: target.toFixed(2),
          current_amount: current.toFixed(2),
          horizon_years: horizon,
          monthly_contribution: monthly.toFixed(2),
          expected_annual_return_pct: annualReturn.toFixed(2),
          projected_final_amount: projected.toFixed(2),
          shortfall_or_surplus: (projected - target).toFixed(2),
          is_on_track: projected >= target,
          assumptions_statement: 'Deterministic model based on constant monthly compounding. No guarantee of future performance.',
          projections: [{ year: 2046, projected_balance: projected.toFixed(2), contributions_total: (current + monthly * horizon * 12).toFixed(2), growth_total: Math.max(0, projected - current - monthly * horizon * 12).toFixed(2) }],
          target_date: null,
        };
        goals.unshift(goal);
        await fulfillApiJson(route, goal, 201);
      } else if (path.endsWith('/progress') && request.method() === 'GET') {
        const goal = goals.find((item) => item.goal_id === path.split('/').at(-2));
        if (!goal) {
          await fulfillApiJson(route, { code: 'GOAL_NOT_FOUND', message: 'Goal not found.' }, 404);
          return;
        }
        await fulfillApiJson(route, buildProgress(goal));
      } else if (path.endsWith('/contributions') && request.method() === 'GET') {
        await fulfillApiJson(route, []);
      } else {
        await fulfillApiJson(route, { code: 'NOT_FOUND', message: 'Goal not found.' }, 404);
      }
    });

    await signInAndCompleteOnboarding(page, 'Goal E2E');
    await page.getByRole('link', { name: 'Goal Planning' }).click();
    await expect(page).toHaveURL(/\/goals$/);
    await expect(page.getByTestId('goals-empty')).toBeVisible();

    await page.getByRole('button', { name: '+ Add New Goal' }).click();
    await page.getByLabel('Goal Title').fill('Retirement nest egg');
    await page.getByLabel('Target Amount ($)').fill('500000');
    await page.getByLabel('Current Saved ($)').fill('30000');
    await page.getByLabel('Horizon (Years)').fill('20');
    await page.getByLabel('Monthly Contribution ($)').fill('1000');
    await page.getByLabel('Expected Annual Return (%)').fill('6');
    await page.getByRole('button', { name: 'Save Goal' }).click();
    await expect(page.getByTestId('goal-card-e2e-goal-1')).toContainText('Retirement nest egg');
    await expect(page.getByTestId('goal-card-e2e-goal-1')).toContainText('On Track');

    await page.getByRole('link', { name: 'Retirement Planning' }).click();
    await expect(page).toHaveURL(/\/retirement$/);
    await expect(page.getByTestId('retirement-trajectory-chart')).toBeVisible();
    await page.getByLabel('Plan Name').fill('Goal to Twin retirement plan');
    await page.getByLabel('Retirement Age').fill('55');
    await page.getByRole('button', { name: 'Calculate & Save Plan' }).click();
    await expect(page.getByTestId('saved-plans-list')).toContainText('Goal to Twin retirement plan');
    await expect(page.getByTestId('retirement-summary')).toBeVisible();

    await page.getByRole('link', { name: 'Digital Twin' }).click();
    await expect(page).toHaveURL(/\/digital-twin$/);
    await expect(page.getByTestId('twin-simulated-banner')).toBeVisible();
    const manualAssets = page.getByTestId('twin-figure-manual_portfolios-USD');
    await expect(manualAssets).toContainText('$25,000.00');
    await manualAssets.getByRole('button', { name: 'Use as What-If Starting Capital' }).click();
    await expect(page.getByLabel('Starting Value')).toHaveValue('25000');
    await page.getByTestId('run-whatif-btn').click();
    await expect(page.getByTestId('whatif-result-status')).toBeVisible();
    await expect(page.getByTestId('whatif-mean-impact')).toBeVisible();
    await expect(page.getByTestId('whatif-seed-badge')).toContainText('42');
  });
});

