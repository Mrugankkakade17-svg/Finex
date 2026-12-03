Warning: truncated output (original token count: 26509)
Total output lines: 2891

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  Calendar,
  CheckCircle2,
  Clock,
  Compass,
  History,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Table as TableIcon,
  Trash2,
} from 'lucide-react';
import {
  CapabilityBanner,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components';
import { getActivePlatformBearerToken } from '../services/platformApi';

export type RetirementMode = 'fixture' | 'api';
export type GlidepathProfile = 'conservative' | 'moderate' | 'growth';
export type RetirementCurrency = 'USD' | 'INR';

export interface RetirementPlanInput {
  planName: string;
  currentAge: number;
  retirementAge: number;
  lifeExpectancy: number;
  currentCorpus: number;
  monthlyContribution: number;
  annualContributionStepUpPct: number;
  desiredMonthlyIncomeToday: number;
  preRetirementReturnPct: number;
  postRetirementReturnPct: number;
  annualInflationPct: number;
  withdrawalRatePct: number;
  glidepathProfile: GlidepathProfile;
  currency: RetirementCurrency;
}

export interface GlidepathAllocation {
  equityPct: number;
  debtPct: number;
  cashPct: number;
}

export interface RetirementTrajectoryPoint {
  age: number;
  yearOffset: number;
  phase: 'accumulation' | 'withdrawal';
  openingBalanceNominal: number;
  annualContributionNominal: number;
  annualWithdrawalNominal: number;
  endingBalanceNominal: number;
  endingBalanceReal: number;
  annualWithdrawalReal: number;
  glidepath: GlidepathAllocation;
}

export interface DatedRetirementScheme {
  schemeId: string;
  name: string;
  region: 'IN' | 'US';
  currency: RetirementCurrency;
  indicativeReturnNote: string;
  annualContributionLimit: string;
  lockInAndWithdrawalRule: string;
  taxTreatmentSummary: string;
  source: string;
  effectiveDate: string;
  disclaimer: string;
}

export interface RetirementScenarioComparison {
  id: string;
  name: string;
  description: string;
  retirementAge: number;
  annualInflationPct: number;
  projectedCorpusNominal: number;
  projectedCorpusReal: number;
  requiredCorpusNominal: number;
  shortfallOrSurplusNominal: number;
  fundedRatioPct: number;
  depletionAge: number | null;
  sustainsThroughLifeExpectancy: boolean;
}

export interface RetirementAssumptions {
  modelName: string;
  glidepathProfile: GlidepathProfile;
  preRetirementReturnPct: number;
  postRetirementReturnPct: number;
  annualInflationPct: number;
  annualContributionStepUpPct: number;
  desiredMonthlyIncomeToday: number;
  withdrawalRatePct: number;
  feesAndTaxesIncluded: boolean;
  compoundingConvention: string;
  limitations: string[];
}

export interface RetirementSummary {
  yearsToRetirement: number;
  yearsInRetirement: number;
  projectedCorpusNominal: number;
  projectedCorpusReal: number;
  requiredCorpusNominal: number;
  requiredCorpusReal: number;
  shortfallOrSurplusNominal: number;
  shortfallOrSurplusReal: number;
  fundedRatioPct: number;
  initialMonthlyWithdrawalNominal: number;
  recommendedMonthlyContribution: number;
  depletionAge: number | null;
  sustainsThroughLifeExpectancy: boolean;
}

export interface RetirementPlan {
  planId: string;
  createdAt: string;
  source: string;
  capabilityLabel: 'ANALYTICAL';
  input: RetirementPlanInput;
  summary: RetirementSummary;
  trajectory: RetirementTrajectoryPoint[];
  assumptions: RetirementAssumptions;
  scenarios: RetirementScenarioComparison[];
  schemes: DatedRetirementScheme[];
}

export interface RetirementServiceConfig {
  mode: RetirementMode;
  apiBaseUrl: string;
  timeoutMs: number;
  fetchImpl?: typeof fetch;
  getAuthToken?: () => string | null;
}

export interface RetirementClient {
  listPlans: () => Promise<RetirementPlan[]>;
  savePlan: (input: RetirementPlanInput) => Promise<RetirementPlan>;
  getPlan: (planId: string) => Promise<RetirementPlan>;
  deletePlan: (planId: string) => Promise<void>;
  listSchemes: () => Promise<DatedRetirementScheme[]>;
}

export const DEFAULT_RETIREMENT_INPUT: RetirementPlanInput = {
  planName: 'Core Retirement Plan',
  currentAge: 30,
  retirementAge: 60,
  lifeExpectancy: 85,
  currentCorpus: 25000,
  monthlyContribution: 1000,
  annualContributionStepUpPct: 3,
  desiredMonthlyIncomeToday: 3500,
  preRetirementReturnPct: 8.5,
  postRetirementReturnPct: 6.0,
  annualInflationPct: 4.5,
  withdrawalRatePct: 4.0,
  glidepathProfile: 'moderate',
  currency: 'USD',
};

export const DATED_RETIREMENT_SCHEMES: DatedRetirementScheme[] = [
  {
    schemeId: 'EPF',
    name: "Employees' Provident Fund (EPF)",
    region: 'IN',
    currency: 'INR',
    indicativeReturnNote: '8.25% p.a. declared CBT rate (FY 2023-24 & maintained FY 2024-25)',
    annualContributionLimit: '12% statutory employee contribution on basic + DA (₹15,000/mo ceiling)',
    lockInAndWithdrawalRule: 'Retirement withdrawal at age 58 (partial advances subject to EPF Scheme rules)',
    taxTreatmentSummary: 'Statutory retirement accumulation benchmark under EPF Act, 1952',
    source: 'EPFO Central Board of Trustees Notification / Gazette of India',
    effectiveDate: '2023-04-01',
    disclaimer: 'Official scheme benchmark as of effective date; rates are declared annually.',
  },
  {
    schemeId: 'PPF',
    name: 'Public Provident Fund (PPF)',
    region: 'IN',
    currency: 'INR',
    indicativeReturnNote: '7.10% p.a. compounded annually',
    annualContributionLimit: '₹500 min – ₹1,50,000 max per financial year',
    lockInAndWithdrawalRule: '15-year maturity block; partial withdrawal permitted after year 5',
    taxTreatmentSummary: 'Government-backed small savings benchmark under PPF Scheme, 2019',
    source: 'Department of Economic Affairs, Ministry of Finance Notification',
    effectiveDate: '2020-04-01',
    disclaimer: 'Quarterly small savings rate notification; verify current quarter rate.',
  },
  {
    schemeId: 'NPS',
    name: 'National Pension System (NPS Tier I)',
    region: 'IN',
    currency: 'INR',
    indicativeReturnNote: 'Market-linked across Equity (E), Corporate Debt (C), Govt Bonds (G)',
    annualContributionLimit: 'Minimum ₹1,000/yr; flexible contributions above minimum',
    lockInAndWithdrawalRule: 'Normal exit at age 60 (lump sum + mandatory annuity component)',
    taxTreatmentSummary: 'Eligible under Income-tax Act retirement provisions (regime dependent)',
    source: 'PFRDA NPS Scheme Architecture & Exit Guidelines',
    effectiveDate: '2026-04-01',
    disclaimer: 'Dated educational reference only; verify PFRDA/tax rules for current FY.',
  },
  {
    schemeId: 'US-401K',
    name: '401(k) & Roth IRA US Benchmarks',
    region: 'US',
    currency: 'USD',
    indicativeReturnNote: 'Market-linked (diversified equity/bond index allocation)',
    annualContributionLimit: '$23,500 401(k) / $7,000 IRA standard annual deferral benchmarks',
    lockInAndWithdrawalRule: 'Penalty-free qualified distributions generally starting age 59.5',
    taxTreatmentSummary: 'Pre-tax or Roth after-tax qualified growth (income phase-outs apply)',
    source: 'IRS Retirement Plan Contribution Limits Reference',
    effectiveDate: '2026-01-01',
    disclaimer: 'Dated educational reference only; personal tax eligibility is not modelled.',
  },
];

let runtimeOverrides: Partial<RetirementServiceConfig> = {};
let fixturePlansStore: RetirementPlan[] = [];
let fixturePlanCounter = 1;

export function getRetirementConfig(): RetirementServiceConfig {
  const configuredMode = (
    runtimeOverrides.mode ??
    process.env.REACT_APP_RETIREMENT_MODE ??
    'fixture'
  )
    .toString()
    .trim()
    .toLowerCase();
  const mode: RetirementMode = configuredMode === 'api' ? 'api' : 'fixture';
  const rawBaseUrl =
    runtimeOverrides.apiBaseUrl ??
    process.env.REACT_APP_FINEX_API_BASE_URL ??
    'http://127.0.0.1:8000';

  return {
    mode,
    apiBaseUrl: rawBaseUrl.trim().replace(/\/+$/, ''),
    timeoutMs: runtimeOverrides.timeoutMs ?? 8000,
    fetchImpl: runtimeOverrides.fetchImpl,
    getAuthToken: runtimeOverrides.getAuthToken ?? getActivePlatformBearerToken,
  };
}

export function configureRetirementService(overrides: Partial<RetirementServiceConfig>): void {
  runtimeOverrides = { ...runtimeOverrides, ...overrides };
}

export function resetRetirementServiceConfig(): void {
  runtimeOverrides = {};
}

export function resetFixtureRetirementPlans(initialPlans: RetirementPlan[] = []): void {
  fixturePlansStore = [...initialPlans];
  fixturePlanCounter = initialPlans.length + 1;
}

export function roundCurrency(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function formatMoney(value: number, currency: RetirementCurrency = 'USD'): string {
  const symbol = currency === 'INR' ? '₹' : '$';
  const abs = Math.abs(value);
  const formatted = abs.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${value < 0 ? '-' : ''}${symbol}${formatted} ${currency}`;
}

export function formatCompactMoney(value: number, currency: RetirementCurrency = 'USD'): string {
  const symbol = currency === 'INR' ? '₹' : '$';
  const abs = Math.abs(value);
  if (abs >= 1_000_000) {
    return `${value < 0 ? '-' : ''}${symbol}${(abs / 1_000_000).toFixed(2)}M`;
  }
  if (abs >= 1_000) {
    return `${value < 0 ? '-' : ''}${symbol}${(abs / 1_000).toFixed(1)}k`;
  }
  return `${value < 0 ? '-' : ''}${symbol}${abs.toFixed(0)}`;
}

export function validateRetirementInput(input: RetirementPlanInput): string[] {
  const errors: string[] = [];
  if (!input.planName.trim()) {
    errors.push('Plan name is required.');
  }
  if (!Number.isInteger(input.currentAge) || input.currentAge < 18 || input.currentAge > 85) {
    errors.push('Current age must be a whole number between 18 and 85.');
  }
  if (
    !Number.isInteger(input.retirementAge) ||
    input.retirementAge <= input.currentAge ||
    input.retirementAge > 90
  ) {
    errors.push('Retirement age must be greater than current age and at most 90.');
  }
  if (
    !Number.isInteger(input.lifeExpectancy) ||
    input.lifeExpectancy <= input.retirementAge ||
    input.lifeExpectancy > 105
  ) {
    errors.push('Life expectancy age must be greater than retirement age and at most 105.');
  }
  if (!Number.isFinite(input.currentCorpus) || input.currentCorpus < 0) {
    errors.push('Current corpus must be 0 or greater.');
  }
  if (!Number.isFinite(input.monthlyContribution) || input.monthlyContribution < 0) {
    errors.push('Monthly contribution must be 0 or greater.');
  }
  if (
    !Number.isFinite(input.annualContributionStepUpPct) ||
    input.annualContributionStepUpPct < 0 ||
    input.annualContributionStepUpPct > 25
  ) {
    errors.push('Annual contribution step-up must be between 0% and 25%.');
  }
  if (!Number.isFinite(input.desiredMonthlyIncomeToday) || input.desiredMonthlyIncomeToday <= 0) {
    errors.push('Desired monthly retirement income must be greater than 0.');
  }
  if (
    !Number.isFinite(input.preRetirementReturnPct) ||
    input.preRetirementReturnPct < -10 ||
    input.preRetirementReturnPct > 30
  ) {
    errors.push('Pre-retirement return must be between -10% and 30%.');
  }
  if (
    !Number.isFinite(input.postRetirementReturnPct) ||
    input.postRetirementReturnPct < -10 ||
    input.postRetirementReturnPct > 25
  ) {
    errors.push('Post-retirement return must be between -10% and 25%.');
  }
  if (
    !Number.isFinite(input.annualInflationPct) ||
    input.annualInflationPct < 0 ||
    input.annualInflationPct > 20
  ) {
    errors.push('Annual inflation rate must be between 0% and 20%.');
  }
  if (
    !Number.isFinite(input.withdrawalRatePct) ||
    input.withdrawalRatePct <= 0 ||
    input.withdrawalRatePct > 10
  ) {
    errors.push('Withdrawal rate must be greater than 0% and at most 10%.');
  }
  return errors;
}

/**
 * Deterministic age-based equity/debt/cash glidepath aligned with FinEx F2 risk profiles.
 * Weights are always >= 0 and sum strictly to 100%.
 */
export function computeGlidepathWeights(
  age: number,
  currentAge: number,
  retirementAge: number,
  lifeExpectancy: number,
  profile: GlidepathProfile
): GlidepathAllocation {
  const presets: Record<
    GlidepathProfile,
    { startEq: number; retEq: number; endEq: number; startCash: number; retCash: number }
  > = {
    growth: { startEq: 80, retEq: 45, endEq: 30, startCash: 5, retCash: 15 },
    moderate: { startEq: 65, retEq: 35, endEq: 25, startCash: 5, retCash: 15 },
    conservative: { startEq: 45, retEq: 20, endEq: 15, startCash: 10, retCash: 20 },
  };
  const cfg = presets[profile];

  let equityPct: number;
  let cashPct: number;
  if (age <= retirementAge) {
    const span = Math.max(1, retirementAge - currentAge);
    const progress = Math.min(1, Math.max(0, (age - currentAge) / span));
    equityPct = Math.round(cfg.startEq + (cfg.retEq - cfg.startEq) * progress);
    cashPct = Math.round(cfg.startCash + (cfg.retCash - cfg.startCash) * progress);
  } else {
    const postSpan = Math.max(1, lifeExpectancy - retirementAge);
    const progress = Math.min(1, Math.max(0, (age - retirementAge) / postSpan));
    equityPct = Math.round(cfg.retEq + (cfg.endEq - cfg.retEq) * progress);
    cashPct = cfg.retCash;
  }

  equityPct = Math.max(0, Math.min(100, equityPct));
  cashPct = Math.max(0, Math.min(100 - equityPct, cashPct));
  const debtPct = Math.max(0, 100 - equityPct - cashPct);
  return { equityPct, debtPct, cashPct };
}

/**
 * Required corpus at retirement matching the S4-LI02 backend contract:
 * inflation-adjusted annual expenses divided by the selected initial withdrawal rate.
 */
export function computeRequiredCorpusAtRetirement(
  desiredMonthlyIncomeToday: number,
  yearsToRetirement: number,
  annualInflationPct: number,
  withdrawalRatePct: number
): number {
  const infFactor = Math.pow(1 + annualInflationPct / 100, yearsToRetirement);
  const monthlyExpensesAtRetirement = roundCurrency(desiredMonthlyIncomeToday * infFactor);
  const annualExpensesAtRetirement = roundCurrency(monthlyExpensesAtRetirement * 12);
  const withdrawalRate = withdrawalRatePct / 100;
  if (withdrawalRate <= 0) {
    return 0;
  }
  return roundCurrency(annualExpensesAtRetirement / withdrawalRate);
}

/**
 * Annuity-due monthly compounding matching S4-LI01/S4-LI02 backend:
 * contributions are added at the beginning of each month before monthly return is applied.
 */
function projectAccumulationCorpus(
  currentCorpus: number,
  monthlyContribution: number,
  annualStepUpPct: number,
  yearsToRetirement: number,
  preRetirementReturnPct: number
): number {
  const rPre = preRetirementReturnPct / 100 / 12;
  const stepFactor = 1 + annualStepUpPct / 100;
  let balance = currentCorpus;
  for (let yr = 1; yr <= yearsToRetirement; yr += 1) {
    const contrib = monthlyContribution * Math.pow(stepFactor, yr - 1);
    for (let m = 0; m < 12; m += 1) {
      balance = Math.max(0, (balance + contrib) * (1 + rPre));
    }
  }
  return balance;
}

/**
 * Deterministic annuity-due accumulation and inflation-indexed withdrawal calculation
 * aligned with the S4-LI01 / S4-LI02 backend mathematical contract.
 */
export function calculateDeterministicRetirementPlan(
  input: RetirementPlanInput,
  options: {
    planId?: string;
    createdAt?: string;
    source?: string;
    schemes?: DatedRetirementScheme[];
    includeScenarios?: boolean;
    requiredCorpusOverride?: number;
  } = {}
): RetirementPlan {
  const errors = validateRetirementInput(input);
  if (errors.length > 0) {
    throw new Error(errors[0]);
  }

  const yearsToRetirement = input.retirementAge - input.currentAge;
  const yearsInRetirement = input.lifeExpectancy - input.retirementAge;
  const rPre = input.preRetirementReturnPct / 100 / 12;
  const rPost = input.postRetirementReturnPct / 100 / 12;
  const infRate = input.annualInflationPct / 100;
  const stepFactor = 1 + input.annualContributionStepUpPct / 100;

  const trajectory: RetirementTrajectoryPoint[] = [];
  let balance = input.currentCorpus;
  let depletionAge: number | null = null;

  trajectory.push({
    age: input.currentAge,
    yearOffset: 0,
    phase: 'accumulation',
    openingBalanceNominal: roundCurrency(balance),
    annualContributionNominal: 0,
    annualWithdrawalNominal: 0,
    endingBalanceNominal: roundCurrency(balance),
    endingBalanceReal: roundCurrency(balance),
    annualWithdrawalReal: 0,
    glidepath: computeGlidepathWeights(
      input.currentAge,
      input.currentAge,
      input.retirementAge,
      input.lifeExpectancy,
      input.glidepathProfile
    ),
  });

  for (let yr = 1; yr <= yearsToRetirement; yr += 1) {
    const opening = balance;
    const monthlyContrib = input.monthlyContribution * Math.pow(stepFactor, yr - 1);
    let annualContrib = 0;

    for (let m = 0; m < 12; m += 1) {
      balance = Math.max(0, (balance + monthlyContrib) * (1 + rPre));
      annualContrib += monthlyContrib;
    }

    const age = input.currentAge + yr;
    const deflator = Math.pow(1 + infRate, yr);
    trajectory.push({
      age,
      yearOffset: yr,
      phase: 'accumulation',
      openingBalanceNominal: roundCurrency(opening),
      annualContributionNominal: roundCurrency(annualContrib),
      annualWithdrawalNominal: 0,
      endingBalanceNominal: roundCurrency(balance),
      endingBalanceReal: roundCurrency(balance / deflator),
      annualWithdrawalReal: 0,
      glidepath: computeGlidepathWeights(
        age,
        input.currentAge,
        input.retirementAge,
        input.lifeExpectancy,
        input.glidepathProfile
      ),
    });
  }

  const projectedCorpusNominal = roundCurrency(balance);
  const retirementDeflator = Math.pow(1 + infRate, yearsToRetirement);
  const projectedCorpusReal = roundCurrency(projectedCorpusNominal / retirementDeflator);

  const requiredCorpusNominal =
    options.requiredCorpusOverride ??
    computeRequiredCorpusAtRetirement(
      input.desiredMonthlyIncomeToday,
      yearsToRetirement,
      input.annualInflationPct,
      input.withdrawalRatePct
    );
  const requiredCorpusReal = roundCurrency(requiredCorpusNominal / retirementDeflator);

  for (let k = 1; k <= yearsInRetirement; k += 1) {
    const opening = balance;
    const totalOffset = yearsToRetirement + k;
    const inflationFactor = Math.pow(1 + infRate, yearsToRetirement + k - 1);
    const monthlyWithdrawal = input.desiredMonthlyIncomeToday * inflationFactor;
    let annualWithdrawal = 0;

    for (let m = 0; m < 12; m += 1) {
      if (balance <= 0) {
        balance = 0;
        if (depletionAge === null) {
          depletionAge = Number((input.retirementAge + k - 1 + m / 12).toFixed(1));
        }
        continue;
      }
      const grown = balance * (1 + rPost);
      if (grown <= monthlyWithdrawal) {
        annualWithdrawal += grown;
        balance = 0;
        if (depletionAge === null) {
          depletionAge = Number((input.retirementAge + k - 1 + (m + 1) / 12).toFixed(1));
        }
      } else {
        balance = grown - monthlyWithdrawal;
        annualWithdrawal += monthlyWithdrawal;
      }
    }

    const age = input.retirementAge + k;
    const deflator = Math.pow(1 + infRate, totalOffset);
    trajectory.push({
      age,
      yearOffset: totalOffset,
      phase: 'withdrawal',
      openingBalanceNominal: roundCurrency(opening),
      annualContributionNominal: 0,
      annualWithdrawalNominal: roundCurrency(annualWithdrawal),
      endingBalanceNominal: roundCurrency(balance),
      endingBalanceReal: roundCurrency(balance / deflator),
      annualWithdrawalReal: roundCurrency(annualWithdrawal / deflator),
      glidepath: computeGlidepathWeights(
        age,
        input.currentAge,
        input.retirementAge,
        input.lifeExpectancy,
        input.glidepathProfile
      ),
    });
  }

  let recommendedMonthlyContribution = 0;
  const targetFundingCorpus = Math.ceil(requiredCorpusNominal * 100) / 100 + 0.01;
  const…16509 tokens truncated…         currency={activePlan.input.currency}
                  selectedAge={selectedAge}
                  onSelectAge={setSelectedAge}
                  valueMode={valueMode}
                />
              ) : (
                <div style={{ overflowX: 'auto', maxHeight: '380px' }} data-testid="retirement-schedule-table">
                  <table
                    style={{
                      width: '100%',
                      borderCollapse: 'collapse',
                      fontSize: '0.8rem',
                      textAlign: 'right',
                    }}
                  >
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--color-surface-divider)', color: 'var(--color-text-muted)' }}>
                        <th style={{ padding: '8px', textAlign: 'left' }}>Age</th>
                        <th style={{ padding: '8px', textAlign: 'left' }}>Phase</th>
                        <th style={{ padding: '8px' }}>Contribution</th>
                        <th style={{ padding: '8px' }}>Withdrawal</th>
                        <th style={{ padding: '8px' }}>Ending (Nominal)</th>
                        <th style={{ padding: '8px' }}>Ending (Real)</th>
                        <th style={{ padding: '8px' }}>Eq / Debt / Cash</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activePlan.trajectory.map((pt) => (
                        <tr
                          key={pt.age}
                          style={{ borderBottom: '1px solid var(--color-surface-divider)' }}
                        >
                          <td style={{ padding: '8px', textAlign: 'left', fontWeight: 600 }}>
                            Age {pt.age}
                          </td>
                          <td style={{ padding: '8px', textAlign: 'left', textTransform: 'capitalize' }}>
                            {pt.phase}
                          </td>
                          <td style={{ padding: '8px' }}>
                            {formatMoney(pt.annualContributionNominal, activePlan.input.currency)}
                          </td>
                          <td style={{ padding: '8px' }}>
                            {formatMoney(pt.annualWithdrawalNominal, activePlan.input.currency)}
                          </td>
                          <td style={{ padding: '8px', color: 'var(--status-success)', fontWeight: 700 }}>
                            {formatMoney(pt.endingBalanceNominal, activePlan.input.currency)}
                          </td>
                          <td style={{ padding: '8px', color: 'var(--color-accent-violet)' }}>
                            {formatMoney(pt.endingBalanceReal, activePlan.input.currency)}
                          </td>
                          <td style={{ padding: '8px' }}>
                            {pt.glidepath.equityPct}% / {pt.glidepath.debtPct}% / {pt.glidepath.cashPct}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      </div>

      {/* Glidepath Schedule & Assumptions */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          marginTop: '24px',
        }}
      >
        <section className="glass-card" style={{ padding: '24px' }} data-testid="glidepath-schedule">
          <h3
            style={{
              fontSize: '1.05rem',
              color: 'var(--color-text)',
              marginBottom: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Layers size={18} color="var(--color-accent-violet)" /> Age-Based Glidepath Milestones
          </h3>
          {activePlan ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {glidepathMilestones.map((m) => (
                <div
                  key={m.age}
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'var(--color-surface-elevated)',
                    border: '1px solid var(--color-surface-divider)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: '0.84rem',
                      marginBottom: '8px',
                    }}
                  >
                    <strong style={{ color: 'var(--color-text)' }}>
                      Age {m.age} ({m.phase})
                    </strong>
                    <span style={{ color: 'var(--color-text-muted)' }}>
                      Eq {m.weights.equityPct}% · Debt {m.weights.debtPct}% · Cash {m.weights.cashPct}%
                    </span>
                  </div>
                  <div
                    style={{
                      display: 'flex',
                      height: '8px',
                      borderRadius: '4px',
                      overflow: 'hidden',
                      background: 'var(--color-surface-divider)',
                    }}
                  >
                    <div
                      style={{ width: `${m.weights.equityPct}%`, background: 'var(--status-success)' }}
                      title={`Equity ${m.weights.equityPct}%`}
                    />
                    <div
                      style={{ width: `${m.weights.debtPct}%`, background: 'var(--color-accent-violet)' }}
                      title={`Debt ${m.weights.debtPct}%`}
                    />
                    <div
                      style={{ width: `${m.weights.cashPct}%`, background: 'var(--status-warning)' }}
                      title={`Cash ${m.weights.cashPct}%`}
                    />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
              Calculate or select a retirement plan to view its target glidepath schedule.
            </p>
          )}
        </section>

        <section className="glass-card" style={{ padding: '24px' }} data-testid="retirement-assumptions-panel">
          <h3
            style={{
              fontSize: '1.05rem',
              color: 'var(--color-text)',
              marginBottom: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <ShieldAlert size={18} color="var(--status-warning)" /> Model Assumptions &amp; Scope
          </h3>
          {activePlan ? (
            <div style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)', display: 'grid', gap: '8px' }}>
              <p>
                <strong style={{ color: 'var(--color-text)' }}>Model:</strong> {activePlan.assumptions.modelName}
              </p>
              <p>
                <strong style={{ color: 'var(--color-text)' }}>Rates:</strong> Pre-retirement{' '}
                {activePlan.assumptions.preRetirementReturnPct}% p.a., Post-retirement{' '}
                {activePlan.assumptions.postRetirementReturnPct}% p.a., Inflation{' '}
                {activePlan.assumptions.annualInflationPct}% p.a., Withdrawal Rate{' '}
                {activePlan.assumptions.withdrawalRatePct}% p.a.
              </p>
              <p>
                <strong style={{ color: 'var(--color-text)' }}>Compounding:</strong>{' '}
                {activePlan.assumptions.compoundingConvention}
              </p>
              <ul style={{ paddingLeft: '18px', display: 'grid', gap: '4px', marginTop: '4px' }}>
                {activePlan.assumptions.limitations.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          ) : (
            <p style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
              Pre-retirement return, post-retirement return, inflation indexing, and fee/tax scope appear here once a plan is calculated.
            </p>
          )}
        </section>
      </div>

      {/* What-If Scenarios + Saved Plans */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          marginTop: '24px',
        }}
      >
        <section className="glass-card" style={{ padding: '24px' }} data-testid="retirement-scenarios-panel">
          <h3
            style={{
              fontSize: '1.05rem',
              color: 'var(--color-text)',
              marginBottom: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Clock size={18} color="var(--status-success)" /> Sensitivity Scenarios
          </h3>

          {activePlan && activePlan.scenarios.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {activePlan.scenarios.map((sc) => (
                <div
                  key={sc.id}
                  style={{
                    padding: '12px 14px',
                    borderRadius: '10px',
                    background: 'var(--color-surface-elevated)',
                    border: '1px solid var(--color-surface-divider)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '8px',
                      marginBottom: '4px',
                    }}
                  >
                    <strong style={{ color: 'var(--color-text)', fontSize: '0.88rem' }}>{sc.name}</strong>
                    <span
                      className={`badge ${sc.sustainsThroughLifeExpectancy ? 'badge-success' : 'badge-warning'}`}
                    >
                      {sc.fundedRatioPct}% funded
                    </span>
                  </div>
                  <p style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', marginBottom: '6px' }}>
                    {sc.description}
                  </p>
                  <div style={{ fontSize: '0.78rem', color: 'var(--color-text)', display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
                    <span>
                      Corpus @ {sc.retirementAge}:{' '}
                      <strong>{formatMoney(sc.projectedCorpusNominal, activePlan.input.currency)}</strong>
                    </span>
                    <span>
                      Longevity:{' '}
                      <strong>
                        {sc.sustainsThroughLifeExpectancy
                          ? `Sustains (${activePlan.input.lifeExpectancy})`
                          : `Depletes @ ${sc.depletionAge}`}
                      </strong>
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
              Calculate or load a plan to compare retirement delay, inflation, and step-up scenarios.
            </p>
          )}
        </section>

        <section className="glass-card" style={{ padding: '24px' }} data-testid="saved-plans-panel">
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '14px',
            }}
          >
            <h3
              style={{
                fontSize: '1.05rem',
                color: 'var(--color-text)',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <History size={18} color="var(--color-accent-violet)" /> Saved Retirement Plans
            </h3>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void loadInitialState()}
              disabled={loading}
              style={{ fontSize: '0.75rem', padding: '5px 10px' }}
            >
              <RefreshCw size={13} /> Refresh
            </button>
          </div>

          {!loading && savedPlans.length === 0 && (
            <div
              data-testid="saved-plans-empty"
              style={{
                padding: '20px',
                borderRadius: '10px',
                background: 'var(--color-surface-elevated)',
                border: '1px dashed var(--color-surface-divider)',
                color: 'var(--color-text-muted)',
                fontSize: '0.84rem',
              }}
            >
              No saved retirement plans yet. Click Calculate &amp; Save Plan to store a reproducible plan.
            </div>
          )}

          {savedPlans.length > 0 && (
            <div
              data-testid="saved-plans-list"
              style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}
            >
              {savedPlans.map((plan) => {
                const isSelected = activePlan?.planId === plan.planId;
                return (
                  <div
                    key={plan.planId}
                    style={{
                      padding: '12px 14px',
                      borderRadius: '10px',
                      background: isSelected
                        ? 'rgba(29, 122, 95, 0.1)'
                        : 'var(--color-surface-elevated)',
                      border: isSelected
                        ? '1px solid rgba(29, 122, 95, 0.45)'
                        : '1px solid var(--color-surface-divider)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '10px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <div>
                      <div
                        style={{
                          fontWeight: 700,
                          color: 'var(--color-text)',
                          fontSize: '0.88rem',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                        }}
                      >
                        {isSelected && <CheckCircle2 size={14} color="var(--status-success)" />}
                        {plan.input.planName}
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>
                        Age {plan.input.currentAge} → {plan.input.retirementAge} ·{' '}
                        {plan.summary.fundedRatioPct}% funded ·{' '}
                        {formatCompactMoney(plan.summary.projectedCorpusNominal, plan.input.currency)}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        type="button"
                        className="btn-secondary"
                        disabled={submitting || deletingId !== null}
                        onClick={() => void handleLoadSavedPlan(plan.planId)}
                        style={{ fontSize: '0.75rem', padding: '6px 10px' }}
                      >
                        Load Plan
                      </button>
                      <button
                        type="button"
                        className="btn-secondary"
                        aria-label={`Delete ${plan.input.planName}`}
                        disabled={submitting || deletingId === plan.planId}
                        onClick={() => void handleDeleteSavedPlan(plan.planId)}
                        style={{ fontSize: '0.75rem', padding: '6px 10px', color: 'var(--status-error)' }}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Dated Retirement Scheme Parameters */}
      <section
        className="glass-card"
        style={{ padding: '24px', marginTop: '24px' }}
        data-testid="dated-schemes-panel"
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '8px',
            marginBottom: '14px',
          }}
        >
          <h3
            style={{
              fontSize: '1.05rem',
              color: 'var(--color-text)',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <BookOpen size={18} color="var(--color-accent-violet)" /> Dated Retirement Scheme Parameters
          </h3>
          <span style={{ fontSize: '0.76rem', color: 'var(--color-text-muted)' }}>
            Every parameter carries an official source &amp; effective date
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: '14px',
          }}
        >
          {schemes.map((scheme) => (
            <article
              key={scheme.schemeId}
              data-testid={`scheme-card-${scheme.schemeId}`}
              style={{
                padding: '14px',
                borderRadius: '10px',
                background: 'var(--color-surface-elevated)',
                border: '1px solid var(--color-surface-divider)',
                display: 'flex',
                flexDirection: 'column',
                gap: '6px',
                fontSize: '0.79rem',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '8px',
                }}
              >
                <strong style={{ color: 'var(--color-text)', fontSize: '0.88rem' }}>{scheme.name}</strong>
                <span className="badge badge-info">{scheme.region}</span>
              </div>
              <p style={{ color: 'var(--color-text)' }}>
                <strong>Limit:</strong> {scheme.annualContributionLimit}
              </p>
              <p style={{ color: 'var(--color-text-muted)' }}>
                <strong>Return/Rate:</strong> {scheme.indicativeReturnNote}
              </p>
              <p style={{ color: 'var(--color-text-muted)' }}>
                <strong>Lock-in:</strong> {scheme.lockInAndWithdrawalRule}
              </p>
              <p style={{ color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center', gap: '6px', marginTop: '4px' }}>
                <Calendar size={13} />
                <span>
                  Source: {scheme.source} · Effective: {scheme.effectiveDate}
                </span>
              </p>
            </article>
          ))}
        </div>
      </section>

      {/* Capability Footer */}
      <footer
        data-testid="retirement-footer"
        style={{
          marginTop: '24px',
          paddingTop: '14px',
          borderTop: '1px solid var(--color-surface-divider)',
          fontSize: '0.78rem',
          color: 'var(--color-text-muted)',
          textAlign: 'center',
        }}
      >
        ANALYTICAL · Educational retirement projection model only — no real-money brokerage, guaranteed returns, or personalised tax/investment advice.
      </footer>
    </div>
  );
};

export default RetirementPage;

