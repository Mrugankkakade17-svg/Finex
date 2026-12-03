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
  const zeroContribEnding = projectAccumulationCorpus(
    input.currentCorpus,
    0,
    input.annualContributionStepUpPct,
    yearsToRetirement,
    input.preRetirementReturnPct
  );
  if (zeroContribEnding < targetFundingCorpus) {
    let lo = 0;
    let hi = Math.max(1000, targetFundingCorpus / Math.max(1, yearsToRetirement * 12));
    while (
      projectAccumulationCorpus(
        input.currentCorpus,
        hi,
        input.annualContributionStepUpPct,
        yearsToRetirement,
        input.preRetirementReturnPct
      ) < targetFundingCorpus
    ) {
      hi *= 2;
      if (hi > 1e9) break;
    }
    for (let iter = 0; iter < 50; iter += 1) {
      const mid = (lo + hi) / 2;
      const projected = projectAccumulationCorpus(
        input.currentCorpus,
        mid,
        input.annualContributionStepUpPct,
        yearsToRetirement,
        input.preRetirementReturnPct
      );
      if (projected < targetFundingCorpus) {
        lo = mid;
      } else {
        hi = mid;
      }
    }
    recommendedMonthlyContribution = Math.ceil((hi - 1e-9) * 100) / 100;
  }

  const shortfallOrSurplusNominal = roundCurrency(projectedCorpusNominal - requiredCorpusNominal);
  const shortfallOrSurplusReal = roundCurrency(projectedCorpusReal - requiredCorpusReal);
  const fundedRatioPct =
    requiredCorpusNominal > 0
      ? roundCurrency((projectedCorpusNominal / requiredCorpusNominal) * 100)
      : 100;

  const summary: RetirementSummary = {
    yearsToRetirement,
    yearsInRetirement,
    projectedCorpusNominal,
    projectedCorpusReal,
    requiredCorpusNominal,
    requiredCorpusReal,
    shortfallOrSurplusNominal,
    shortfallOrSurplusReal,
    fundedRatioPct,
    initialMonthlyWithdrawalNominal: roundCurrency(
      input.desiredMonthlyIncomeToday * retirementDeflator
    ),
    recommendedMonthlyContribution,
    depletionAge,
    sustainsThroughLifeExpectancy: depletionAge === null,
  };

  const assumptions: RetirementAssumptions = {
    modelName: 'Deterministic Accumulation & Inflation-Indexed Withdrawal Model',
    glidepathProfile: input.glidepathProfile,
    preRetirementReturnPct: input.preRetirementReturnPct,
    postRetirementReturnPct: input.postRetirementReturnPct,
    annualInflationPct: input.annualInflationPct,
    annualContributionStepUpPct: input.annualContributionStepUpPct,
    desiredMonthlyIncomeToday: input.desiredMonthlyIncomeToday,
    withdrawalRatePct: input.withdrawalRatePct,
    feesAndTaxesIncluded: false,
    compoundingConvention:
      'Annuity-due monthly compounding: contributions added at the beginning of each month ((balance + contribution) * (1 + r/12)); withdrawals escalate annually by inflation.',
    limitations: [
      'Deterministic returns assumed; sequence-of-returns risk is not modelled here (use Predictive Simulations for stochastic fan charts).',
      'Personal income tax, capital gains tax, advisory fees, and fund expense ratios are excluded.',
      'Dated reference scheme limits and statutory rates reflect their stated effective dates and require verification for future years.',
    ],
  };

  const includeScenarios = options.includeScenarios ?? true;
  const scenarios: RetirementScenarioComparison[] = includeScenarios
    ? buildComparisonScenarios(input, summary)
    : [];

  const schemes = options.schemes ?? DATED_RETIREMENT_SCHEMES;

  return {
    planId: options.planId ?? `ret_fixture_${input.currentAge}_${input.retirementAge}`,
    createdAt: options.createdAt ?? new Date().toISOString(),
    source: options.source ?? 'retirement-deterministic-fixture',
    capabilityLabel: 'ANALYTICAL',
    input: { ...input },
    summary,
    trajectory,
    assumptions,
    scenarios,
    schemes,
  };
}

function buildComparisonScenarios(
  input: RetirementPlanInput,
  baselineSummary: RetirementSummary
): RetirementScenarioComparison[] {
  const candidates: Array<{
    id: string;
    name: string;
    description: string;
    override: Partial<RetirementPlanInput>;
  }> = [];

  if (input.retirementAge + 2 < input.lifeExpectancy) {
    candidates.push({
      id: 'scenario_delay_2y',
      name: 'Retire 2 Years Later',
      description: `Defer retirement from age ${input.retirementAge} to ${input.retirementAge + 2} (2 extra contribution years, 2 fewer withdrawal years).`,
      override: { retirementAge: input.retirementAge + 2 },
    });
  }

  candidates.push({
    id: 'scenario_high_inflation',
    name: 'Elevated Inflation (+1.5% p.a.)',
    description: `Stress test inflation rising from ${input.annualInflationPct}% to ${Math.min(20, input.annualInflationPct + 1.5)}%.`,
    override: { annualInflationPct: Math.min(20, input.annualInflationPct + 1.5) },
  });

  candidates.push({
    id: 'scenario_step_up_5',
    name: 'Higher Step-Up (+2% p.a.)',
    description: 'Increase annual contribution step-up during working years.',
    override: {
      annualContributionStepUpPct: Math.min(25, Math.max(5, input.annualContributionStepUpPct + 2)),
    },
  });

  const baselineRow: RetirementScenarioComparison = {
    id: 'scenario_baseline',
    name: 'Current Plan (Baseline)',
    description: 'Active parameters as configured.',
    retirementAge: input.retirementAge,
    annualInflationPct: input.annualInflationPct,
    projectedCorpusNominal: baselineSummary.projectedCorpusNominal,
    projectedCorpusReal: baselineSummary.projectedCorpusReal,
    requiredCorpusNominal: baselineSummary.requiredCorpusNominal,
    shortfallOrSurplusNominal: baselineSummary.shortfallOrSurplusNominal,
    fundedRatioPct: baselineSummary.fundedRatioPct,
    depletionAge: baselineSummary.depletionAge,
    sustainsThroughLifeExpectancy: baselineSummary.sustainsThroughLifeExpectancy,
  };

  const derivedRows = candidates.map((item) => {
    const computed = calculateDeterministicRetirementPlan(
      { ...input, ...item.override },
      { includeScenarios: false }
    );
    return {
      id: item.id,
      name: item.name,
      description: item.description,
      retirementAge: computed.input.retirementAge,
      annualInflationPct: computed.input.annualInflationPct,
      projectedCorpusNominal: computed.summary.projectedCorpusNominal,
      projectedCorpusReal: computed.summary.projectedCorpusReal,
      requiredCorpusNominal: computed.summary.requiredCorpusNominal,
      shortfallOrSurplusNominal: computed.summary.shortfallOrSurplusNominal,
      fundedRatioPct: computed.summary.fundedRatioPct,
      depletionAge: computed.summary.depletionAge,
      sustainsThroughLifeExpectancy: computed.summary.sustainsThroughLifeExpectancy,
    };
  });

  return [baselineRow, ...derivedRows];
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return null;
}

function asString(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === 'string' && value.trim().length > 0) {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return undefined;
}

function unwrapEnvelope(payload: unknown): unknown {
  const rec = asRecord(payload);
  if (rec && 'data' in rec) {
    return rec.data;
  }
  return payload;
}

function extractApiError(payload: unknown, fallback: string): string {
  const rec = asRecord(payload);
  if (!rec) {
    return fallback;
  }
  const errObj = asRecord(rec.error);
  return asString(errObj?.message) ?? asString(rec.message) ?? asString(rec.detail) ?? fallback;
}

function mapApiScheme(raw: unknown, idx: number): DatedRetirementScheme | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const currencyRaw = (asString(rec.currency) ?? 'USD').toUpperCase();
  const regionRaw = (asString(rec.region) ?? (currencyRaw === 'INR' ? 'IN' : 'US')).toUpperCase();
  return {
    schemeId:
      asString(rec.schemeId) ?? asString(rec.scheme_id) ?? asString(rec.id) ?? `scheme_${idx}`,
    name: asString(rec.name) ?? asString(rec.scheme_name) ?? `Reference Scheme ${idx + 1}`,
    region: regionRaw === 'IN' ? 'IN' : 'US',
    currency: currencyRaw === 'INR' ? 'INR' : 'USD',
    indicativeReturnNote:
      asString(rec.indicativeReturnNote) ??
      asString(rec.indicative_return_note) ??
      'Market-linked / statutory benchmark',
    annualContributionLimit:
      asString(rec.annualContributionLimit) ??
      asString(rec.annual_contribution_limit) ??
      'See official scheme rules',
    lockInAndWithdrawalRule:
      asString(rec.lockInAndWithdrawalRule) ??
      asString(rec.lock_in_and_withdrawal_rule) ??
      'Subject to statutory retirement age rules',
    taxTreatmentSummary:
      asString(rec.taxTreatmentSummary) ??
      asString(rec.tax_treatment_summary) ??
      'Tax treatment depends on jurisdiction and regime',
    source: asString(rec.source) ?? asString(rec.governing_body) ?? 'FinEx Reference Registry',
    effectiveDate:
      asString(rec.effectiveDate) ??
      asString(rec.effective_date) ??
      asString(rec.as_of) ??
      '2026-01-01',
    disclaimer:
      asString(rec.disclaimer) ??
      'Dated reference parameter for educational planning only.',
  };
}

function mapApiRetirementPlan(raw: unknown): RetirementPlan {
  const rec = asRecord(raw);
  if (!rec) {
    throw new Error('Malformed retirement plan response from server.');
  }
  // Support S4-LI02 `inputs` object as well as `input` / `parameters` / flat shapes
  const inputRec = asRecord(rec.inputs) ?? asRecord(rec.input) ?? asRecord(rec.parameters) ?? rec;
  const calcRec = asRecord(rec.calculation) ?? asRecord(rec.summary) ?? {};
  const currencyRaw = (asString(inputRec.currency) ?? asString(rec.currency) ?? 'USD').toUpperCase();
  const currency: RetirementCurrency = currencyRaw === 'INR' ? 'INR' : 'USD';
  const profileRaw = (
    asString(inputRec.glidepathProfile) ??
    asString(inputRec.glidepath_profile) ??
    'moderate'
  ).toLowerCase();
  const glidepathProfile: GlidepathProfile =
    profileRaw === 'conservative' || profileRaw === 'growth' ? profileRaw : 'moderate';

  const expectedReturn =
    asNumber(inputRec.preRetirementReturnPct) ??
    asNumber(inputRec.pre_retirement_return_pct) ??
    asNumber(inputRec.expected_annual_return_pct) ??
    DEFAULT_RETIREMENT_INPUT.preRetirementReturnPct;

  const input: RetirementPlanInput = {
    planName:
      asString(rec.title) ??
      asString(inputRec.title) ??
      asString(inputRec.planName) ??
      asString(inputRec.plan_name) ??
      asString(rec.plan_name) ??
      asString(rec.name) ??
      'Saved Retirement Plan',
    currentAge:
      asNumber(inputRec.currentAge) ??
      asNumber(inputRec.current_age) ??
      DEFAULT_RETIREMENT_INPUT.currentAge,
    retirementAge:
      asNumber(inputRec.retirementAge) ??
      asNumber(inputRec.retirement_age) ??
      DEFAULT_RETIREMENT_INPUT.retirementAge,
    lifeExpectancy:
      asNumber(inputRec.lifeExpectancy) ??
      asNumber(inputRec.life_expectancy) ??
      DEFAULT_RETIREMENT_INPUT.lifeExpectancy,
    currentCorpus:
      asNumber(inputRec.currentCorpus) ??
      asNumber(inputRec.current_corpus) ??
      DEFAULT_RETIREMENT_INPUT.currentCorpus,
    monthlyContribution:
      asNumber(inputRec.monthlyContribution) ??
      asNumber(inputRec.monthly_contribution) ??
      DEFAULT_RETIREMENT_INPUT.monthlyContribution,
    annualContributionStepUpPct:
      asNumber(inputRec.annualContributionStepUpPct) ??
      asNumber(inputRec.annual_contribution_step_up_pct) ??
      0,
    desiredMonthlyIncomeToday:
      asNumber(inputRec.desiredMonthlyIncomeToday) ??
      asNumber(inputRec.desired_monthly_income_today) ??
      asNumber(inputRec.monthly_expenses) ??
      DEFAULT_RETIREMENT_INPUT.desiredMonthlyIncomeToday,
    preRetirementReturnPct: expectedReturn,
    postRetirementReturnPct:
      asNumber(inputRec.postRetirementReturnPct) ??
      asNumber(inputRec.post_retirement_return_pct) ??
      expectedReturn,
    annualInflationPct:
      asNumber(inputRec.annualInflationPct) ??
      asNumber(inputRec.annual_inflation_pct) ??
      asNumber(inputRec.inflation_pct) ??
      DEFAULT_RETIREMENT_INPUT.annualInflationPct,
    withdrawalRatePct:
      asNumber(inputRec.withdrawalRatePct) ??
      asNumber(inputRec.withdrawal_rate_pct) ??
      DEFAULT_RETIREMENT_INPUT.withdrawalRatePct,
    glidepathProfile,
    currency,
  };

  const serverRequiredCorpus =
    asNumber(calcRec.requiredCorpusNominal) ??
    asNumber(calcRec.required_corpus_nominal) ??
    asNumber(calcRec.required_corpus);

  const fallback = calculateDeterministicRetirementPlan(input, {
    planId: asString(rec.planId) ?? asString(rec.plan_id) ?? asString(rec.id) ?? 'ret_api_plan',
    createdAt: asString(rec.createdAt) ?? asString(rec.created_at) ?? new Date().toISOString(),
    source: asString(rec.source) ?? 's4-li02-retirement-api',
    requiredCorpusOverride: serverRequiredCorpus,
  });

  const rawTrajectory = Array.isArray(rec.trajectory)
    ? rec.trajectory
    : Array.isArray(rec.schedule)
      ? rec.schedule
      : null;

  const trajectory: RetirementTrajectoryPoint[] = rawTrajectory
    ? rawTrajectory.map((item, idx) => {
        const pt = asRecord(item) ?? {};
        const age = asNumber(pt.age) ?? input.currentAge + idx;
        const phaseRaw = asString(pt.phase)?.toLowerCase();
        const phase: 'accumulation' | 'withdrawal' =
          phaseRaw === 'withdrawal' || age > input.retirementAge ? 'withdrawal' : 'accumulation';
        const glideRec = asRecord(pt.glidepath) ?? {};
        const fallbackGlide = computeGlidepathWeights(
          age,
          input.currentAge,
          input.retirementAge,
          input.lifeExpectancy,
          input.glidepathProfile
        );
        return {
          age,
          yearOffset: asNumber(pt.yearOffset) ?? asNumber(pt.year_offset) ?? idx,
          phase,
          openingBalanceNominal:
            asNumber(pt.openingBalanceNominal) ?? asNumber(pt.opening_balance_nominal) ?? 0,
          annualContributionNominal:
            asNumber(pt.annualContributionNominal) ?? asNumber(pt.annual_contribution_nominal) ?? 0,
          annualWithdrawalNominal:
            asNumber(pt.annualWithdrawalNominal) ?? asNumber(pt.annual_withdrawal_nominal) ?? 0,
          endingBalanceNominal:
            asNumber(pt.endingBalanceNominal) ??
            asNumber(pt.ending_balance_nominal) ??
            asNumber(pt.corpus_nominal) ??
            0,
          endingBalanceReal:
            asNumber(pt.endingBalanceReal) ??
            asNumber(pt.ending_balance_real) ??
            asNumber(pt.corpus_real) ??
            0,
          annualWithdrawalReal:
            asNumber(pt.annualWithdrawalReal) ?? asNumber(pt.annual_withdrawal_real) ?? 0,
          glidepath: {
            equityPct:
              asNumber(glideRec.equityPct) ?? asNumber(glideRec.equity_pct) ?? fallbackGlide.equityPct,
            debtPct:
              asNumber(glideRec.debtPct) ?? asNumber(glideRec.debt_pct) ?? fallbackGlide.debtPct,
            cashPct:
              asNumber(glideRec.cashPct) ?? asNumber(glideRec.cash_pct) ?? fallbackGlide.cashPct,
          },
        };
      })
    : fallback.trajectory;

  const projectedCorpusNominal =
    asNumber(calcRec.projectedCorpusNominal) ??
    asNumber(calcRec.projected_corpus_nominal) ??
    asNumber(calcRec.projected_corpus) ??
    fallback.summary.projectedCorpusNominal;
  const requiredCorpusNominal =
    asNumber(calcRec.requiredCorpusNominal) ??
    asNumber(calcRec.required_corpus_nominal) ??
    asNumber(calcRec.required_corpus) ??
    fallback.summary.requiredCorpusNominal;
  const yearsToRetirement =
    asNumber(calcRec.yearsToRetirement) ??
    asNumber(calcRec.years_to_retirement) ??
    fallback.summary.yearsToRetirement;
  const retirementDeflator = Math.pow(1 + input.annualInflationPct / 100, yearsToRetirement);
  const projectedCorpusReal =
    asNumber(calcRec.projectedCorpusReal) ??
    asNumber(calcRec.projected_corpus_real) ??
    roundCurrency(projectedCorpusNominal / retirementDeflator);
  const requiredCorpusReal =
    asNumber(calcRec.requiredCorpusReal) ??
    asNumber(calcRec.required_corpus_real) ??
    roundCurrency(requiredCorpusNominal / retirementDeflator);
  const depletionRaw =
    calcRec.depletionAge !== undefined ? calcRec.depletionAge : calcRec.depletion_age;
  const depletionAge =
    depletionRaw === null ? null : (asNumber(depletionRaw) ?? fallback.summary.depletionAge);

  const summary: RetirementSummary = {
    yearsToRetirement,
    yearsInRetirement:
      asNumber(calcRec.yearsInRetirement) ??
      asNumber(calcRec.years_in_retirement) ??
      asNumber(calcRec.retirement_years) ??
      fallback.summary.yearsInRetirement,
    projectedCorpusNominal,
    projectedCorpusReal,
    requiredCorpusNominal,
    requiredCorpusReal,
    shortfallOrSurplusNominal:
      asNumber(calcRec.shortfallOrSurplusNominal) ??
      asNumber(calcRec.shortfall_or_surplus_nominal) ??
      roundCurrency(projectedCorpusNominal - requiredCorpusNominal),
    shortfallOrSurplusReal:
      asNumber(calcRec.shortfallOrSurplusReal) ??
      asNumber(calcRec.shortfall_or_surplus_real) ??
      roundCurrency(projectedCorpusReal - requiredCorpusReal),
    fundedRatioPct:
      asNumber(calcRec.fundedRatioPct) ??
      asNumber(calcRec.funded_ratio_pct) ??
      fallback.summary.fundedRatioPct,
    initialMonthlyWithdrawalNominal:
      asNumber(calcRec.initialMonthlyWithdrawalNominal) ??
      asNumber(calcRec.initial_monthly_withdrawal_nominal) ??
      asNumber(calcRec.monthly_expenses_at_retirement) ??
      fallback.summary.initialMonthlyWithdrawalNominal,
    recommendedMonthlyContribution:
      asNumber(calcRec.recommendedMonthlyContribution) ??
      asNumber(calcRec.recommended_monthly_contribution) ??
      fallback.summary.recommendedMonthlyContribution,
    depletionAge,
    sustainsThroughLifeExpectancy:
      typeof calcRec.sustainsThroughLifeExpectancy === 'boolean'
        ? calcRec.sustainsThroughLifeExpectancy
        : typeof calcRec.sustains_through_life_expectancy === 'boolean'
          ? calcRec.sustains_through_life_expectancy
          : depletionAge === null,
  };

  const serverAssumptions = Array.isArray(calcRec.assumptions)
    ? calcRec.assumptions.map((a) => asString(a)).filter((a): a is string => Boolean(a))
    : [];

  const rawSchemes = Array.isArray(rec.schemes) ? rec.schemes : [];
  const mappedSchemes = rawSchemes
    .map((s, idx) => mapApiScheme(s, idx))
    .filter((s): s is DatedRetirementScheme => s !== null);

  const syncedScenarios =
    fallback.scenarios.length > 0
      ? [
          {
            ...fallback.scenarios[0],
            projectedCorpusNominal: summary.projectedCorpusNominal,
            projectedCorpusReal: summary.projectedCorpusReal,
            requiredCorpusNominal: summary.requiredCorpusNominal,
            shortfallOrSurplusNominal: summary.shortfallOrSurplusNominal,
            fundedRatioPct: summary.fundedRatioPct,
            depletionAge: summary.depletionAge,
            sustainsThroughLifeExpectancy: summary.sustainsThroughLifeExpectancy,
          },
          ...fallback.scenarios.slice(1),
        ]
      : fallback.scenarios;

  return {
    ...fallback,
    summary,
    trajectory,
    scenarios: syncedScenarios,
    assumptions:
      serverAssumptions.length > 0
        ? { ...fallback.assumptions, limitations: serverAssumptions }
        : fallback.assumptions,
    schemes: mappedSchemes.length > 0 ? mappedSchemes : fallback.schemes,
  };
}

async function retirementApiRequest(
  path: string,
  init: RequestInit = {}
): Promise<{ status: number; ok: boolean; payload: unknown }> {
  const config = getRetirementConfig();
  const fetchFn =
    config.fetchImpl ??
    (typeof globalThis.fetch === 'function' ? globalThis.fetch.bind(globalThis) : undefined);

  if (!fetchFn) {
    throw new Error('Retirement API fetch implementation is unavailable.');
  }

  const controller = typeof AbortController === 'function' ? new AbortController() : undefined;
  const timeoutId = controller
    ? setTimeout(() => {
        controller.abort();
      }, config.timeoutMs)
    : undefined;

  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers as Record<string, string> | undefined),
    };
    const token = config.getAuthToken?.();
    if (token && !headers.Authorization) {
      headers.Authorization = `Bearer ${token}`;
    }

    const response = await fetchFn(`${config.apiBaseUrl}${path}`, {
      ...init,
      headers,
      signal: init.signal ?? controller?.signal,
    });

    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    return { status: response.status, ok: response.ok, payload };
  } finally {
    if (timeoutId !== undefined) {
      clearTimeout(timeoutId);
    }
  }
}

export const retirementService: RetirementClient = {
  listPlans: async (): Promise<RetirementPlan[]> => {
    const config = getRetirementConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await retirementApiRequest('/api/v1/retirement/plans');
      if (status === 401 || status === 403) {
        throw new Error('Authentication required to access your saved retirement plans.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to load retirement plans right now.'));
      }
      const data = unwrapEnvelope(payload);
      const rawItems = Array.isArray(data)
        ? data
        : asRecord(data)?.items && Array.isArray(asRecord(data)?.items)
          ? (asRecord(data)?.items as unknown[])
          : asRecord(data)?.plans && Array.isArray(asRecord(data)?.plans)
            ? (asRecord(data)?.plans as unknown[])
            : [];
      return rawItems.map(mapApiRetirementPlan);
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    return [...fixturePlansStore];
  },

  savePlan: async (input: RetirementPlanInput): Promise<RetirementPlan> => {
    const errors = validateRetirementInput(input);
    if (errors.length > 0) {
      throw new Error(errors[0]);
    }

    const config = getRetirementConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await retirementApiRequest('/api/v1/retirement/plans', {
        method: 'POST',
        body: JSON.stringify({
          title: input.planName.trim(),
          current_age: input.currentAge,
          retirement_age: input.retirementAge,
          life_expectancy: input.lifeExpectancy,
          current_corpus: input.currentCorpus,
          monthly_contribution: input.monthlyContribution,
          monthly_expenses: input.desiredMonthlyIncomeToday,
          expected_annual_return_pct: input.preRetirementReturnPct,
          inflation_pct: input.annualInflationPct,
          withdrawal_rate_pct: input.withdrawalRatePct,
        }),
      });
      if (status === 401 || status === 403) {
        throw new Error('Authentication required to calculate and save retirement plans.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to save retirement plan right now.'));
      }
      return mapApiRetirementPlan(unwrapEnvelope(payload));
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    const plan = calculateDeterministicRetirementPlan(input, {
      planId: `ret_fixture_${fixturePlanCounter++}`,
    });
    fixturePlansStore = [plan, ...fixturePlansStore];
    return plan;
  },

  getPlan: async (planId: string): Promise<RetirementPlan> => {
    const config = getRetirementConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await retirementApiRequest(
        `/api/v1/retirement/plans/${encodeURIComponent(planId)}`
      );
      if (status === 404) {
        throw new Error('Retirement plan not found for the current user.');
      }
      if (status === 401 || status === 403) {
        throw new Error('Not authorized to view this retirement plan.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to load retirement plan.'));
      }
      return mapApiRetirementPlan(unwrapEnvelope(payload));
    }

    await new Promise((resolve) => setTimeout(resolve, 30));
    const found = fixturePlansStore.find((item) => item.planId === planId);
    if (!found) {
      throw new Error('Retirement plan not found for the current user.');
    }
    return found;
  },

  deletePlan: async (planId: string): Promise<void> => {
    const config = getRetirementConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await retirementApiRequest(
        `/api/v1/retirement/plans/${encodeURIComponent(planId)}`,
        { method: 'DELETE' }
      );
      if (status === 404) {
        throw new Error('Retirement plan not found for the current user.');
      }
      if (status === 401 || status === 403) {
        throw new Error('Not authorized to delete this retirement plan.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to delete retirement plan.'));
      }
      return;
    }

    await new Promise((resolve) => setTimeout(resolve, 25));
    const exists = fixturePlansStore.some((item) => item.planId === planId);
    if (!exists) {
      throw new Error('Retirement plan not found for the current user.');
    }
    fixturePlansStore = fixturePlansStore.filter((item) => item.planId !== planId);
  },

  listSchemes: async (): Promise<DatedRetirementScheme[]> => {
    const config = getRetirementConfig();
    if (config.mode === 'api') {
      try {
        const { ok, payload } = await retirementApiRequest('/api/v1/retirement/schemes');
        if (ok) {
          const data = unwrapEnvelope(payload);
          const rawItems = Array.isArray(data)
            ? data
            : asRecord(data)?.schemes && Array.isArray(asRecord(data)?.schemes)
              ? (asRecord(data)?.schemes as unknown[])
              : [];
          const mapped = rawItems
            .map((item, idx) => mapApiScheme(item, idx))
            .filter((item): item is DatedRetirementScheme => item !== null);
          if (mapped.length > 0) {
            return mapped;
          }
        }
      } catch {
        // Fall back to verified dated scheme parameters if optional /schemes route is not mounted
      }
    }
    return DATED_RETIREMENT_SCHEMES;
  },
};

interface TrajectoryChartProps {
  trajectory: RetirementTrajectoryPoint[];
  retirementAge: number;
  requiredCorpusNominal: number;
  currency: RetirementCurrency;
  selectedAge: number;
  onSelectAge: (age: number) => void;
  valueMode: 'nominal' | 'real';
}

const TrajectoryChart: React.FC<TrajectoryChartProps> = ({
  trajectory,
  retirementAge,
  requiredCorpusNominal,
  currency,
  selectedAge,
  onSelectAge,
  valueMode,
}) => {
  const width = 760;
  const height = 310;
  const padLeft = 74;
  const padRight = 24;
  const padTop = 22;
  const padBottom = 42;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const minAge = trajectory[0]?.age ?? 30;
  const maxAge = Math.max(minAge + 1, trajectory[trajectory.length - 1]?.age ?? 85);

  const values = trajectory.map((pt) =>
    valueMode === 'real' ? pt.endingBalanceReal : pt.endingBalanceNominal
  );
  const rawMax = Math.max(...values, valueMode === 'nominal' ? requiredCorpusNominal : 0, 1);
  const yMax = rawMax * 1.1;

  const xForAge = (age: number) => padLeft + ((age - minAge) / (maxAge - minAge)) * plotW;
  const yForVal = (val: number) => padTop + plotH - (Math.max(0, val) / yMax) * plotH;

  const pathPoints = (key: 'endingBalanceNominal' | 'endingBalanceReal') =>
    trajectory
      .map((pt) => `${xForAge(pt.age).toFixed(1)},${yForVal(pt[key]).toFixed(1)}`)
      .join(' ');

  const areaPoints = (key: 'endingBalanceNominal' | 'endingBalanceReal') => {
    if (trajectory.length === 0) return '';
    const top = trajectory.map(
      (pt) => `${xForAge(pt.age).toFixed(1)},${yForVal(pt[key]).toFixed(1)}`
    );
    const baseRight = `${xForAge(maxAge).toFixed(1)},${yForVal(0).toFixed(1)}`;
    const baseLeft = `${xForAge(minAge).toFixed(1)},${yForVal(0).toFixed(1)}`;
    return [...top, baseRight, baseLeft].join(' ');
  };

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => yMax * f);
  const ageSpan = maxAge - minAge;
  const step = ageSpan <= 15 ? 2 : Math.ceil(ageSpan / 8);
  const xTicks = trajectory
    .filter(
      (pt) =>
        pt.age === minAge ||
        pt.age === retirementAge ||
        pt.age === maxAge ||
        (pt.age - minAge) % step === 0
    )
    .map((pt) => pt.age);

  const inspected =
    trajectory.find((pt) => pt.age === selectedAge) ??
    trajectory.find((pt) => pt.age === retirementAge) ??
    trajectory[0];

  const primaryKey = valueMode === 'real' ? 'endingBalanceReal' : 'endingBalanceNominal';

  return (
    <div data-testid="retirement-trajectory-chart">
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '14px',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: '12px',
          fontSize: '0.8rem',
          color: 'var(--color-text-muted)',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px', alignItems: 'center' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '14px',
                height: '3px',
                background: 'var(--status-success)',
                borderRadius: '2px',
              }}
            />
            {valueMode === 'real' ? 'Real Corpus (Today’s Purchasing Power)' : 'Nominal Corpus'}
          </span>
          {valueMode === 'nominal' && (
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
              <span
                style={{
                  width: '14px',
                  height: '2px',
                  borderTop: '2px dashed var(--color-accent-violet)',
                }}
              />
              Real (Inflation-Adjusted)
            </span>
          )}
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '14px',
                height: '2px',
                borderTop: '2px dashed var(--status-warning)',
              }}
            />
            Retirement Age ({retirementAge})
          </span>
        </div>
        <span>Scrub or hover age to inspect phase &amp; glidepath</span>
      </div>

      <div style={{ width: '100%', overflowX: 'auto' }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`Retirement corpus trajectory from age ${minAge} to ${maxAge}`}
          style={{ width: '100%', height: 'auto', minWidth: '520px', display: 'block' }}
        >
          {yTicks.map((tick, idx) => {
            const y = yForVal(tick);
            return (
              <g key={idx}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--color-surface-divider)"
                  strokeDasharray="3 3"
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="var(--color-text-muted)"
                  fontSize="11"
                >
                  {formatCompactMoney(tick, currency)}
                </text>
              </g>
            );
          })}

          {xTicks.map((age) => (
            <text
              key={age}
              x={xForAge(age)}
              y={height - 14}
              textAnchor="middle"
              fill={age === retirementAge ? 'var(--status-warning)' : 'var(--color-text-muted)'}
              fontSize="11"
              fontWeight={age === retirementAge ? 700 : 400}
            >
              Age {age}
            </text>
          ))}

          <polygon
            data-testid="trajectory-area"
            points={areaPoints(primaryKey)}
            fill="rgba(29, 122, 95, 0.14)"
          />

          {valueMode === 'nominal' && (
            <polyline
              data-testid="trajectory-line-real"
              fill="none"
              stroke="var(--color-accent-violet)"
              strokeWidth="2"
              strokeDasharray="5 4"
              points={pathPoints('endingBalanceReal')}
            />
          )}

          <polyline
            data-testid="trajectory-line-primary"
            fill="none"
            stroke="var(--status-success)"
            strokeWidth="3"
            points={pathPoints(primaryKey)}
          />

          <line
            data-testid="retirement-age-marker"
            x1={xForAge(retirementAge)}
            y1={padTop}
            x2={xForAge(retirementAge)}
            y2={padTop + plotH}
            stroke="var(--status-warning)"
            strokeWidth="1.5"
            strokeDasharray="5 4"
          />

          {inspected && (
            <line
              x1={xForAge(inspected.age)}
              y1={padTop}
              x2={xForAge(inspected.age)}
              y2={padTop + plotH}
              stroke="var(--color-text-muted)"
              strokeDasharray="3 3"
              opacity={0.5}
            />
          )}

          {trajectory.map((pt) => (
            <circle
              key={pt.age}
              cx={xForAge(pt.age)}
              cy={yForVal(pt[primaryKey])}
              r={pt.age === inspected?.age ? 5.5 : 3}
              fill={
                pt.age === inspected?.age
                  ? 'var(--color-coral)'
                  : pt.phase === 'accumulation'
                    ? 'var(--status-success)'
                    : 'var(--color-accent-violet)'
              }
              stroke="var(--color-surface)"
              strokeWidth="1.5"
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => onSelectAge(pt.age)}
              onClick={() => onSelectAge(pt.age)}
            />
          ))}
        </svg>
      </div>

      {inspected && (
        <div
          data-testid="retirement-age-inspector"
          style={{
            marginTop: '12px',
            padding: '14px',
            borderRadius: '10px',
            background: 'var(--color-surface-elevated)',
            border: '1px solid var(--color-surface-divider)',
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <label
              htmlFor="retirement-age-scrubber"
              style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--color-text)' }}
            >
              Inspect Age: {inspected.age} (
              {inspected.phase === 'accumulation' ? 'Accumulation' : 'Withdrawal'})
            </label>
            <input
              id="retirement-age-scrubber"
              type="range"
              min={minAge}
              max={maxAge}
              value={inspected.age}
              onChange={(e) => onSelectAge(Number(e.target.value))}
              style={{ width: '220px', accentColor: 'var(--status-success)' }}
            />
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(135px, 1fr))',
              gap: '10px',
              fontSize: '0.8rem',
            }}
          >
            <div>
              <span style={{ color: 'var(--color-text-muted)', display: 'block' }}>
                Nominal Corpus
              </span>
              <strong style={{ color: 'var(--status-success)' }}>
                {formatMoney(inspected.endingBalanceNominal, currency)}
              </strong>
            </div>
            <div>
              <span style={{ color: 'var(--color-text-muted)', display: 'block' }}>
                Real Corpus (Today’s)
              </span>
              <strong style={{ color: 'var(--color-accent-violet)' }}>
                {formatMoney(inspected.endingBalanceReal, currency)}
              </strong>
            </div>
            <div>
              <span style={{ color: 'var(--color-text-muted)', display: 'block' }}>
                {inspected.phase === 'accumulation' ? 'Annual Contribution' : 'Annual Withdrawal'}
              </span>
              <strong style={{ color: 'var(--color-text)' }}>
                {formatMoney(
                  inspected.phase === 'accumulation'
                    ? inspected.annualContributionNominal
                    : inspected.annualWithdrawalNominal,
                  currency
                )}
              </strong>
            </div>
            <div>
              <span style={{ color: 'var(--color-text-muted)', display: 'block' }}>
                Target Glidepath
              </span>
              <strong style={{ color: 'var(--color-text)' }}>
                {inspected.glidepath.equityPct}% Eq / {inspected.glidepath.debtPct}% Debt /{' '}
                {inspected.glidepath.cashPct}% Cash
              </strong>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export interface RetirementPageProps {
  client?: RetirementClient;
  initialInput?: Partial<RetirementPlanInput>;
}

export const RetirementPage: React.FC<RetirementPageProps> = ({
  client = retirementService,
  initialInput,
}) => {
  const [formInput, setFormInput] = useState<RetirementPlanInput>({
    ...DEFAULT_RETIREMENT_INPUT,
    ...initialInput,
  });
  const [activePlan, setActivePlan] = useState<RetirementPlan | null>(null);
  const [savedPlans, setSavedPlans] = useState<RetirementPlan[]>([]);
  const [schemes, setSchemes] = useState<DatedRetirementScheme[]>(DATED_RETIREMENT_SCHEMES);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [selectedAge, setSelectedAge] = useState<number>(
    initialInput?.retirementAge ?? DEFAULT_RETIREMENT_INPUT.retirementAge
  );
  const [valueMode, setValueMode] = useState<'nominal' | 'real'>('nominal');
  const [showTable, setShowTable] = useState(false);
  const requestSeqRef = useRef(0);

  const config = getRetirementConfig();

  const loadInitialState = useCallback(async () => {
    const requestId = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const [plans, loadedSchemes] = await Promise.all([
        client.listPlans(),
        client.listSchemes(),
      ]);
      if (requestId !== requestSeqRef.current) return;
      setSavedPlans(plans);
      setSchemes(loadedSchemes.length > 0 ? loadedSchemes : DATED_RETIREMENT_SCHEMES);

      if (plans.length > 0) {
        setActivePlan(plans[0]);
        setFormInput(plans[0].input);
        setSelectedAge(plans[0].input.retirementAge);
      } else if (config.mode === 'fixture') {
        const preview = calculateDeterministicRetirementPlan(
          { ...DEFAULT_RETIREMENT_INPUT, ...initialInput },
          {
            planId: 'ret_fixture_initial_preview',
            source: 'retirement-deterministic-fixture',
            schemes: loadedSchemes.length > 0 ? loadedSchemes : DATED_RETIREMENT_SCHEMES,
          }
        );
        setActivePlan(preview);
        setSelectedAge(preview.input.retirementAge);
      } else {
        setActivePlan(null);
      }
    } catch (err) {
      if (requestId !== requestSeqRef.current) return;
      setError(
        err instanceof Error ? err.message : 'Unable to load retirement planner right now.'
      );
      setActivePlan(null);
    } finally {
      if (requestId === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [client, config.mode, initialInput]);

  useEffect(() => {
    void loadInitialState();
  }, [loadInitialState]);

  const handleCalculateAndSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const errors = validateRetirementInput(formInput);
    if (errors.length > 0) {
      setValidationErrors(errors);
      return;
    }
    const requestId = ++requestSeqRef.current;
    setValidationErrors([]);
    setError(null);
    setSubmitting(true);
    try {
      const saved = await client.savePlan(formInput);
      if (requestId !== requestSeqRef.current) return;
      setActivePlan(saved);
      setSelectedAge(saved.input.retirementAge);
      setSavedPlans((prev) => [
        saved,
        ...prev.filter((existing) => existing.planId !== saved.planId),
      ]);
    } catch (err) {
      if (requestId !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : 'Unable to calculate retirement plan.');
    } finally {
      if (requestId === requestSeqRef.current) {
        setSubmitting(false);
      }
    }
  };

  const handleLoadSavedPlan = async (planId: string) => {
    const requestId = ++requestSeqRef.current;
    setError(null);
    setSubmitting(true);
    try {
      const loaded = await client.getPlan(planId);
      if (requestId !== requestSeqRef.current) return;
      setActivePlan(loaded);
      setFormInput(loaded.input);
      setSelectedAge(loaded.input.retirementAge);
    } catch (err) {
      if (requestId !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : 'Unable to load saved retirement plan.');
    } finally {
      if (requestId === requestSeqRef.current) {
        setSubmitting(false);
      }
    }
  };

  const handleDeleteSavedPlan = async (planId: string) => {
    setError(null);
    setDeletingId(planId);
    try {
      await client.deletePlan(planId);
      const remaining = savedPlans.filter((item) => item.planId !== planId);
      setSavedPlans(remaining);
      if (activePlan?.planId === planId) {
        if (remaining.length > 0) {
          setActivePlan(remaining[0]);
          setFormInput(remaining[0].input);
          setSelectedAge(remaining[0].input.retirementAge);
        } else {
          setActivePlan(null);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete retirement plan.');
    } finally {
      setDeletingId(null);
    }
  };

  const updateNumericField = (field: keyof RetirementPlanInput, rawValue: string) => {
    const parsed = rawValue.trim() === '' ? NaN : Number(rawValue);
    setFormInput((prev) => ({ ...prev, [field]: parsed }));
  };

  const glidepathMilestones = useMemo(() => {
    if (!activePlan) return [];
    const { currentAge, retirementAge, lifeExpectancy } = activePlan.input;
    const midAccum = Math.round((currentAge + retirementAge) / 2);
    const midRet = Math.round((retirementAge + lifeExpectancy) / 2);
    const ages = Array.from(
      new Set([currentAge, midAccum, retirementAge, midRet, lifeExpectancy])
    ).sort((a, b) => a - b);

    return ages.map((age) => ({
      age,
      phase: age <= retirementAge ? 'Accumulation' : 'Withdrawal',
      weights: computeGlidepathWeights(
        age,
        currentAge,
        retirementAge,
        lifeExpectancy,
        activePlan.input.glidepathProfile
      ),
    }));
  }, [activePlan]);

  return (
    <div>
      {/* Header & Capability Label */}
      <div className="fx-page-header">
        <div>
          <h2 style={{ fontSize: '1.75rem', color: 'var(--color-text)' }}>
            Retirement Corpus &amp; Withdrawal Planner
          </h2>
          <p style={{ color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>
            Deterministic accumulation, inflation-adjusted withdrawals, age glidepath, and dated reference schemes
          </p>
        </div>
        <span
          data-testid="retirement-capability-badge"
          className="badge badge-info"
          style={{ fontSize: '0.75rem' }}
        >
          ANALYTICAL · {config.mode === 'api' ? 'Live API' : 'Deterministic Fixture Engine'}
        </span>
      </div>

      {/* Shared Analytical Capability Banner */}
      <CapabilityBanner
        kind="ANALYTICAL"
        featureName="Retirement Corpus & Withdrawal Model"
        status="AVAILABLE"
        summary="Calculations use deterministic monthly compounding and inflation indexing for educational retirement planning. Tax liabilities, scheme eligibility, and market returns are not guaranteed."
        sourceNote={config.mode === 'api' ? 'Connected to /api/v1/retirement/plans' : 'Deterministic fixture engine'}
        testId="retirement-disclaimer"
      />

      {/* Main Grid: Form + Trajectory / States */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          alignItems: 'start',
        }}
      >
        {/* Left: Retirement Parameters Form */}
        <section className="glass-card" style={{ padding: '24px' }}>
          <h3
            style={{
              fontSize: '1.1rem',
              color: 'var(--color-text)',
              marginBottom: '16px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Sliders size={18} color="var(--status-success)" /> Plan Parameters
          </h3>

          <form
            data-testid="retirement-form"
            onSubmit={handleCalculateAndSave}
            style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}
          >
            <div>
              <label htmlFor="ret-plan-name" className="fx-label">
                Plan Name
              </label>
              <input
                id="ret-plan-name"
                type="text"
                className="fx-input"
                value={formInput.planName}
                onChange={(e) => setFormInput((prev) => ({ ...prev, planName: e.target.value }))}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
              <div>
                <label htmlFor="ret-current-age" className="fx-label">
                  Current Age
                </label>
                <input
                  id="ret-current-age"
                  type="number"
                  className="fx-input"
                  value={Number.isFinite(formInput.currentAge) ? formInput.currentAge : ''}
                  onChange={(e) => updateNumericField('currentAge', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-retirement-age" className="fx-label">
                  Retirement Age
                </label>
                <input
                  id="ret-retirement-age"
                  type="number"
                  className="fx-input"
                  value={Number.isFinite(formInput.retirementAge) ? formInput.retirementAge : ''}
                  onChange={(e) => updateNumericField('retirementAge', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-life-expectancy" className="fx-label">
                  Life Expectancy
                </label>
                <input
                  id="ret-life-expectancy"
                  type="number"
                  className="fx-input"
                  value={Number.isFinite(formInput.lifeExpectancy) ? formInput.lifeExpectancy : ''}
                  onChange={(e) => updateNumericField('lifeExpectancy', e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label htmlFor="ret-current-corpus" className="fx-label">
                  Current Corpus
                </label>
                <input
                  id="ret-current-corpus"
                  type="number"
                  min={0}
                  step="500"
                  className="fx-input"
                  value={Number.isFinite(formInput.currentCorpus) ? formInput.currentCorpus : ''}
                  onChange={(e) => updateNumericField('currentCorpus', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-monthly-contrib" className="fx-label">
                  Monthly Contribution
                </label>
                <input
                  id="ret-monthly-contrib"
                  type="number"
                  min={0}
                  step="50"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.monthlyContribution)
                      ? formInput.monthlyContribution
                      : ''
                  }
                  onChange={(e) => updateNumericField('monthlyContribution', e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label htmlFor="ret-desired-income" className="fx-label">
                  Desired Monthly Income (Today’s)
                </label>
                <input
                  id="ret-desired-income"
                  type="number"
                  min={0}
                  step="100"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.desiredMonthlyIncomeToday)
                      ? formInput.desiredMonthlyIncomeToday
                      : ''
                  }
                  onChange={(e) => updateNumericField('desiredMonthlyIncomeToday', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-step-up" className="fx-label">
                  Annual Step-Up (% p.a.)
                </label>
                <input
                  id="ret-step-up"
                  type="number"
                  min={0}
                  max={25}
                  step="0.5"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.annualContributionStepUpPct)
                      ? formInput.annualContributionStepUpPct
                      : ''
                  }
                  onChange={(e) => updateNumericField('annualContributionStepUpPct', e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label htmlFor="ret-pre-return" className="fx-label">
                  Pre-Ret Return (%)
                </label>
                <input
                  id="ret-pre-return"
                  type="number"
                  step="0.5"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.preRetirementReturnPct)
                      ? formInput.preRetirementReturnPct
                      : ''
                  }
                  onChange={(e) => updateNumericField('preRetirementReturnPct', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-post-return" className="fx-label">
                  Post-Ret Return (%)
                </label>
                <input
                  id="ret-post-return"
                  type="number"
                  step="0.5"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.postRetirementReturnPct)
                      ? formInput.postRetirementReturnPct
                      : ''
                  }
                  onChange={(e) => updateNumericField('postRetirementReturnPct', e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label htmlFor="ret-inflation" className="fx-label">
                  Inflation (% p.a.)
                </label>
                <input
                  id="ret-inflation"
                  type="number"
                  min={0}
                  step="0.5"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.annualInflationPct) ? formInput.annualInflationPct : ''
                  }
                  onChange={(e) => updateNumericField('annualInflationPct', e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="ret-withdrawal-rate" className="fx-label">
                  Initial Withdrawal Rate (%)
                </label>
                <input
                  id="ret-withdrawal-rate"
                  type="number"
                  min={0.5}
                  max={10}
                  step="0.25"
                  className="fx-input"
                  value={
                    Number.isFinite(formInput.withdrawalRatePct) ? formInput.withdrawalRatePct : ''
                  }
                  onChange={(e) => updateNumericField('withdrawalRatePct', e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label htmlFor="ret-glidepath" className="fx-label">
                  Glidepath Profile
                </label>
                <select
                  id="ret-glidepath"
                  className="fx-input"
                  value={formInput.glidepathProfile}
                  onChange={(e) =>
                    setFormInput((prev) => ({
                      ...prev,
                      glidepathProfile:
                        e.target.value === 'conservative' || e.target.value === 'growth'
                          ? e.target.value
                          : 'moderate',
                    }))
                  }
                >
                  <option value="conservative">Conservative</option>
                  <option value="moderate">Moderate</option>
                  <option value="growth">Growth</option>
                </select>
              </div>

              <div>
                <label htmlFor="ret-currency" className="fx-label">
                  Currency
                </label>
                <select
                  id="ret-currency"
                  className="fx-input"
                  value={formInput.currency}
                  onChange={(e) =>
                    setFormInput((prev) => ({
                      ...prev,
                      currency: e.target.value === 'INR' ? 'INR' : 'USD',
                    }))
                  }
                >
                  <option value="USD">USD ($)</option>
                  <option value="INR">INR (₹)</option>
                </select>
              </div>
            </div>

            {validationErrors.length > 0 && (
              <div
                role="alert"
                data-testid="retirement-validation-error"
                style={{
                  padding: '10px 12px',
                  borderRadius: '10px',
                  background: 'rgba(217, 72, 59, 0.1)',
                  border: '1px solid rgba(217, 72, 59, 0.35)',
                  color: 'var(--status-error)',
                  fontSize: '0.82rem',
                  fontWeight: 600,
                }}
              >
                {validationErrors[0]}
              </div>
            )}

            <button
              type="submit"
              className="btn-primary"
              disabled={submitting}
              style={{ justifyContent: 'center', marginTop: '4px' }}
            >
              <Play size={16} />
              {submitting ? 'Calculating plan…' : 'Calculate & Save Plan'}
            </button>
          </form>
        </section>

        {/* Right: Corpus Projection, Loading / Empty / Error States, Chart & Table */}
        <section className="glass-card" style={{ padding: '24px' }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '10px',
              marginBottom: '16px',
            }}
          >
            <h3
              style={{
                fontSize: '1.1rem',
                color: 'var(--color-text)',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <BarChart3 size={18} color="var(--status-success)" /> Corpus &amp; Withdrawal Projection
            </h3>

            {activePlan && (
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn-secondary"
                  data-testid="toggle-value-mode"
                  onClick={() =>
                    setValueMode((prev) => (prev === 'nominal' ? 'real' : 'nominal'))
                  }
                  style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                >
                  {valueMode === 'nominal' ? 'Show Real (Today’s)' : 'Show Nominal'}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  data-testid="toggle-schedule-table"
                  onClick={() => setShowTable((prev) => !prev)}
                  style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                >
                  <TableIcon size={14} />
                  {showTable ? 'Show Trajectory Chart' : 'View Schedule Table'}
                </button>
              </div>
            )}
          </div>

          {loading && (
            <LoadingState
              testId="retirement-loading"
              title="Loading retirement plans…"
              message="Fetching saved retirement plans and dated reference schemes."
            />
          )}

          {!loading && error && (
            <ErrorState
              testId="retirement-error"
              title="Unable to load retirement plan"
              message={error}
              onRetry={() => void loadInitialState()}
              retryLabel="Retry"
            />
          )}

          {!loading && !error && !activePlan && (
            <EmptyState
              testId="retirement-empty"
              icon={<Compass size={28} />}
              title="No retirement plan loaded yet"
              message="Configure your current age, retirement age, monthly contribution, and desired retirement income, then click Calculate & Save Plan."
            />
          )}

          {!loading && !error && activePlan && (
            <>
              <div
                data-testid="retirement-summary"
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
                  gap: '12px',
                  marginBottom: '18px',
                }}
              >
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'rgba(29, 122, 95, 0.08)',
                    border: '1px solid rgba(29, 122, 95, 0.28)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)' }}>
                    Projected @ Age {activePlan.input.retirementAge}
                  </div>
                  <div style={{ fontSize: '1.02rem', fontWeight: 700, color: 'var(--status-success)' }}>
                    {formatMoney(
                      valueMode === 'real'
                        ? activePlan.summary.projectedCorpusReal
                        : activePlan.summary.projectedCorpusNominal,
                      activePlan.input.currency
                    )}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'var(--color-surface-elevated)',
                    border: '1px solid var(--color-surface-divider)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)' }}>
                    Required Corpus
                  </div>
                  <div style={{ fontSize: '0.95rem', fontWeight: 700, color: 'var(--color-text)' }}>
                    {formatMoney(
                      valueMode === 'real'
                        ? activePlan.summary.requiredCorpusReal
                        : activePlan.summary.requiredCorpusNominal,
                      activePlan.input.currency
                    )}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'var(--color-surface-elevated)',
                    border: '1px solid var(--color-surface-divider)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)' }}>
                    Funded Ratio / Gap
                  </div>
                  <div
                    style={{
                      fontSize: '0.92rem',
                      fontWeight: 700,
                      color:
                        activePlan.summary.shortfallOrSurplusNominal >= 0
                          ? 'var(--status-success)'
                          : 'var(--status-warning)',
                    }}
                  >
                    {activePlan.summary.fundedRatioPct}% (
                    {activePlan.summary.shortfallOrSurplusNominal >= 0 ? '+' : ''}
                    {formatCompactMoney(
                      valueMode === 'real'
                        ? activePlan.summary.shortfallOrSurplusReal
                        : activePlan.summary.shortfallOrSurplusNominal,
                      activePlan.input.currency
                    )}
                    )
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'var(--color-surface-elevated)',
                    border: '1px solid var(--color-surface-divider)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)' }}>
                    Corpus Longevity
                  </div>
                  <div
                    data-testid="retirement-longevity-status"
                    style={{
                      fontSize: '0.92rem',
                      fontWeight: 700,
                      color: activePlan.summary.sustainsThroughLifeExpectancy
                        ? 'var(--status-success)'
                        : 'var(--status-error)',
                    }}
                  >
                    {activePlan.summary.sustainsThroughLifeExpectancy
                      ? `Sustains to age ${activePlan.input.lifeExpectancy}`
                      : `Depletes at age ${activePlan.summary.depletionAge}`}
                  </div>
                </div>
              </div>

              <div
                style={{
                  marginBottom: '16px',
                  padding: '10px 14px',
                  borderRadius: '8px',
                  background: 'rgba(117, 100, 220, 0.08)',
                  border: '1px solid rgba(117, 100, 220, 0.25)',
                  fontSize: '0.8rem',
                  color: 'var(--color-text)',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: '16px',
                  justifyContent: 'space-between',
                }}
              >
                <span>
                  1st-Year Retirement Withdrawal:{' '}
                  <strong>
                    {formatMoney(
                      activePlan.summary.initialMonthlyWithdrawalNominal,
                      activePlan.input.currency
                    )}
                    /mo
                  </strong>{' '}
                  (inflation-adjusted)
                </span>
                <span>
                  Required Monthly Saving for 100% Funding:{' '}
                  <strong>
                    {formatMoney(
                      activePlan.summary.recommendedMonthlyContribution,
                      activePlan.input.currency
                    )}
                    /mo
                  </strong>
                </span>
              </div>

              {!showTable ? (
                <TrajectoryChart
                  trajectory={activePlan.trajectory}
                  retirementAge={activePlan.input.retirementAge}
                  requiredCorpusNominal={activePlan.summary.requiredCorpusNominal}
                  currency={activePlan.input.currency}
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
