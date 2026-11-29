import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  History,
  Info,
  Play,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Table as TableIcon,
} from 'lucide-react';

export type SimulationMode = 'fixture' | 'api';

export interface SimulationInput {
  portfolioLabel: string;
  initialCapital: number;
  monthlyContribution: number;
  horizonYears: number;
  expectedReturnPct: number;
  volatilityPct: number;
  numPaths: number;
  seed: number;
  currency: 'USD' | 'INR';
}

export interface PercentilePoint {
  year: number;
  p10: number;
  p25: number;
  p50: number;
  p75: number;
  p90: number;
  deterministic: number;
}

export interface SimulationAssumptions {
  modelName: string;
  distribution: string;
  seed: number;
  numPaths: number;
  horizonYears: number;
  expectedAnnualReturnPct: number;
  annualVolatilityPct: number;
  initialCapital: number;
  monthlyContribution: number;
  currency: 'USD' | 'INR';
  inflationAdjusted: boolean;
  feesAndTaxesIncluded: boolean;
  zeroVolatilityClosedFormNote: string;
  limitations: string[];
}

export interface StressScenarioResult {
  id: string;
  name: string;
  shockPct: number;
  shockYear: number;
  stressedMedianEnding: number;
  baselineMedianEnding: number;
  maxDrawdownPct: number;
  estimatedRecoveryYears: number | null;
  description: string;
}

export interface SimulationSummary {
  endingP10: number;
  endingP50: number;
  endingP90: number;
  deterministicEnding: number;
  probabilityOfGainPct: number;
  medianMaxDrawdownPct: number;
}

export interface SimulationRun {
  runId: string;
  createdAt: string;
  source: string;
  capabilityLabel: 'ANALYTICAL';
  input: SimulationInput;
  percentiles: PercentilePoint[];
  assumptions: SimulationAssumptions;
  stressScenarios: StressScenarioResult[];
  summary: SimulationSummary;
}

export interface SimulationServiceConfig {
  mode: SimulationMode;
  apiBaseUrl: string;
  timeoutMs: number;
  fetchImpl?: typeof fetch;
  getAuthToken?: () => string | null;
}

export interface SimulationClient {
  listRuns: () => Promise<SimulationRun[]>;
  runSimulation: (input: SimulationInput) => Promise<SimulationRun>;
  getRun: (runId: string) => Promise<SimulationRun>;
}

export const DEFAULT_SIMULATION_INPUT: SimulationInput = {
  portfolioLabel: 'Core Balanced Portfolio',
  initialCapital: 25000,
  monthlyContribution: 500,
  horizonYears: 10,
  expectedReturnPct: 7.5,
  volatilityPct: 15,
  numPaths: 400,
  seed: 42,
  currency: 'USD',
};

let runtimeOverrides: Partial<SimulationServiceConfig> = {};
let fixtureRunsStore: SimulationRun[] = [];
let fixtureRunCounter = 1;

function defaultAuthToken(): string | null {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage.getItem('finex_access_token');
    }
  } catch {
    return null;
  }
  return null;
}

export function getSimulationConfig(): SimulationServiceConfig {
  const configuredMode = (
    runtimeOverrides.mode ??
    process.env.REACT_APP_SIMULATION_MODE ??
    'fixture'
  )
    .toString()
    .trim()
    .toLowerCase();
  const mode: SimulationMode = configuredMode === 'api' ? 'api' : 'fixture';
  const rawBaseUrl =
    runtimeOverrides.apiBaseUrl ??
    process.env.REACT_APP_FINEX_API_BASE_URL ??
    'http://127.0.0.1:8000';

  return {
    mode,
    apiBaseUrl: rawBaseUrl.trim().replace(/\/+$/, ''),
    timeoutMs: runtimeOverrides.timeoutMs ?? 8000,
    fetchImpl: runtimeOverrides.fetchImpl,
    getAuthToken: runtimeOverrides.getAuthToken ?? defaultAuthToken,
  };
}

export function configureSimulationService(overrides: Partial<SimulationServiceConfig>): void {
  runtimeOverrides = { ...runtimeOverrides, ...overrides };
}

export function resetSimulationServiceConfig(): void {
  runtimeOverrides = {};
}

export function resetFixtureSimulations(initialRuns: SimulationRun[] = []): void {
  fixtureRunsStore = [...initialRuns];
  fixtureRunCounter = initialRuns.length + 1;
}

export function roundCurrency(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function formatMoney(value: number, currency: 'USD' | 'INR' = 'USD'): string {
  const symbol = currency === 'INR' ? '₹' : '$';
  const abs = Math.abs(value);
  const formatted = abs.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${value < 0 ? '-' : ''}${symbol}${formatted} ${currency}`;
}

export function formatCompactMoney(value: number, currency: 'USD' | 'INR' = 'USD'): string {
  const symbol = currency === 'INR' ? '₹' : '$';
  const abs = Math.abs(value);
  if (abs >= 1_000_000) {
    return `${symbol}${(value / 1_000_000).toFixed(2)}M`;
  }
  if (abs >= 1_000) {
    return `${symbol}${(value / 1_000).toFixed(1)}k`;
  }
  return `${symbol}${value.toFixed(0)}`;
}

/**
 * Deterministic 32-bit PRNG (Mulberry32) so identical seeds produce identical simulation paths.
 */
function createSeededRng(seed: number): () => number {
  let state = (Math.floor(seed) >>> 0) || 1;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function sampleStandardNormal(rng: () => number): number {
  const u1 = Math.max(rng(), 1e-12);
  const u2 = rng();
  return Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
}

/**
 * Closed-form monthly compounding baseline matching zero-volatility simulation paths.
 */
export function computeClosedFormSeries(
  initialCapital: number,
  monthlyContribution: number,
  expectedReturnPct: number,
  horizonYears: number
): number[] {
  const monthlyRate = expectedReturnPct / 100 / 12;
  const yearlyValues: number[] = [roundCurrency(initialCapital)];
  let balance = initialCapital;

  for (let year = 1; year <= horizonYears; year += 1) {
    for (let month = 0; month < 12; month += 1) {
      balance = Math.max(0, balance * (1 + monthlyRate) + monthlyContribution);
    }
    yearlyValues.push(roundCurrency(balance));
  }

  return yearlyValues;
}

function linearPercentile(sortedValues: number[], percentile: number): number {
  if (sortedValues.length === 0) {
    return 0;
  }
  if (sortedValues.length === 1) {
    return roundCurrency(sortedValues[0]);
  }
  const index = (percentile / 100) * (sortedValues.length - 1);
  const lower = Math.floor(index);
  const upper = Math.ceil(index);
  if (lower === upper) {
    return roundCurrency(sortedValues[lower]);
  }
  const weight = index - lower;
  return roundCurrency(sortedValues[lower] * (1 - weight) + sortedValues[upper] * weight);
}

export function validateSimulationInput(input: SimulationInput): string[] {
  const errors: string[] = [];
  if (!input.portfolioLabel.trim()) {
    errors.push('Portfolio or scenario label is required.');
  }
  if (!Number.isFinite(input.initialCapital) || input.initialCapital < 0) {
    errors.push('Initial capital must be 0 or greater.');
  }
  if (!Number.isFinite(input.monthlyContribution) || input.monthlyContribution < 0) {
    errors.push('Monthly contribution must be 0 or greater.');
  }
  if (input.initialCapital === 0 && input.monthlyContribution === 0) {
    errors.push('Enter either a positive initial capital or monthly contribution.');
  }
  if (
    !Number.isInteger(input.horizonYears) ||
    input.horizonYears < 1 ||
    input.horizonYears > 50
  ) {
    errors.push('Horizon must be a whole number between 1 and 50 years.');
  }
  if (
    !Number.isFinite(input.expectedReturnPct) ||
    input.expectedReturnPct < -20 ||
    input.expectedReturnPct > 40
  ) {
    errors.push('Expected annual return must be between -20% and 40%.');
  }
  if (
    !Number.isFinite(input.volatilityPct) ||
    input.volatilityPct < 0 ||
    input.volatilityPct > 80
  ) {
    errors.push('Annual volatility must be between 0% and 80%.');
  }
  if (!Number.isInteger(input.numPaths) || input.numPaths < 50 || input.numPaths > 5000) {
    errors.push('Simulation paths must be an integer between 50 and 5000.');
  }
  if (!Number.isInteger(input.seed) || input.seed < 0 || input.seed > 2147483647) {
    errors.push('Seed must be a non-negative integer.');
  }
  return errors;
}

export function buildAssumptions(input: SimulationInput): SimulationAssumptions {
  return {
    modelName: 'Seeded Geometric Brownian Motion (Monthly Steps)',
    distribution: 'Unbiased monthly log-normal shocks around discrete monthly drift (1 + r/12)',
    seed: input.seed,
    numPaths: input.numPaths,
    horizonYears: input.horizonYears,
    expectedAnnualReturnPct: input.expectedReturnPct,
    annualVolatilityPct: input.volatilityPct,
    initialCapital: input.initialCapital,
    monthlyContribution: input.monthlyContribution,
    currency: input.currency,
    inflationAdjusted: false,
    feesAndTaxesIncluded: false,
    zeroVolatilityClosedFormNote:
      'When volatility is 0%, every path matches exact monthly compounding: V(m) = V(m-1) * (1 + r/12) + C.',
    limitations: [
      'Nominal projection only; inflation, expense ratios, brokerage fees, and taxes are not deducted.',
      'Assumes constant expected return and volatility without regime shifts.',
      'Educational and analytical simulation only — not a guarantee or personalised financial advice.',
    ],
  };
}

function buildStressScenarios(
  input: SimulationInput,
  baselineMedianEnding: number
): StressScenarioResult[] {
  const monthlyRate = input.expectedReturnPct / 100 / 12;
  const templates = [
    {
      id: 'stress_equity_crash',
      name: '2008-Style Market Shock',
      shockPct: -35,
      shockYear: Math.min(2, input.horizonYears),
      description: 'Sudden 35% drawdown applied at shock year, followed by baseline monthly drift.',
    },
    {
      id: 'stress_stagflation',
      name: 'Rate Spike & Stagflation',
      shockPct: -20,
      shockYear: Math.min(3, input.horizonYears),
      description: '20% repricing shock from persistent rate tightening and compressed growth.',
    },
    {
      id: 'stress_correction',
      name: 'Mild Market Correction',
      shockPct: -12,
      shockYear: 1,
      description: '12% near-term pullback in Year 1 with ongoing monthly contributions.',
    },
  ];

  return templates.map((template) => {
    let balance = input.initialCapital;
    let peak = balance;
    let maxDrawdown = 0;
    let preShockLevel = balance;
    let shocked = false;
    let recoveryYears: number | null = null;

    for (let year = 1; year <= input.horizonYears; year += 1) {
      for (let month = 0; month < 12; month += 1) {
        balance = Math.max(0, balance * (1 + monthlyRate) + input.monthlyContribution);
        if (year === template.shockYear && month === 5) {
          preShockLevel = Math.max(balance, peak);
          balance = Math.max(0, balance * (1 + template.shockPct / 100));
          shocked = true;
        }
        if (balance > peak) {
          peak = balance;
        }
        if (peak > 0) {
          const dd = ((peak - balance) / peak) * 100;
          if (dd > maxDrawdown) {
            maxDrawdown = dd;
          }
        }
      }
      if (shocked && recoveryYears === null && balance >= preShockLevel) {
        recoveryYears = Math.max(1, year - template.shockYear);
      }
    }

    return {
      id: template.id,
      name: template.name,
      shockPct: template.shockPct,
      shockYear: template.shockYear,
      stressedMedianEnding: roundCurrency(balance),
      baselineMedianEnding: roundCurrency(baselineMedianEnding),
      maxDrawdownPct: roundCurrency(maxDrawdown),
      estimatedRecoveryYears: recoveryYears,
      description: template.description,
    };
  });
}

/**
 * Deterministic seeded Monte Carlo simulation engine (client-side fixture fallback
 * matching S4-MI01 closed-form and reproducibility guarantees).
 */
export function runDeterministicMonteCarlo(
  input: SimulationInput,
  options: { runId?: string; createdAt?: string; source?: string } = {}
): SimulationRun {
  const validationErrors = validateSimulationInput(input);
  if (validationErrors.length > 0) {
    throw new Error(validationErrors[0]);
  }

  const rng = createSeededRng(input.seed);
  const dt = 1 / 12;
  const monthlyGrowthBase = 1 + input.expectedReturnPct / 100 / 12;
  const sigma = input.volatilityPct / 100;
  const driftAdjustment = -0.5 * sigma * sigma * dt;
  const volStep = sigma * Math.sqrt(dt);

  const deterministicSeries = computeClosedFormSeries(
    input.initialCapital,
    input.monthlyContribution,
    input.expectedReturnPct,
    input.horizonYears
  );

  const yearlyBalances: number[][] = Array.from(
    { length: input.horizonYears + 1 },
    () => []
  );
  const pathMaxDrawdowns: number[] = [];
  const totalContributed =
    input.initialCapital + input.monthlyContribution * 12 * input.horizonYears;

  for (let pathIdx = 0; pathIdx < input.numPaths; pathIdx += 1) {
    let balance = input.initialCapital;
    let peak = balance;
    let maxDrawdownPct = 0;
    yearlyBalances[0].push(balance);

    for (let year = 1; year <= input.horizonYears; year += 1) {
      for (let month = 0; month < 12; month += 1) {
        if (sigma === 0) {
          balance = Math.max(0, balance * monthlyGrowthBase + input.monthlyContribution);
        } else {
          const z = sampleStandardNormal(rng);
          const shockMultiplier = Math.exp(driftAdjustment + volStep * z);
          balance = Math.max(
            0,
            balance * monthlyGrowthBase * shockMultiplier + input.monthlyContribution
          );
        }
        if (balance > peak) {
          peak = balance;
        }
        if (peak > 0) {
          const drawdown = ((peak - balance) / peak) * 100;
          if (drawdown > maxDrawdownPct) {
            maxDrawdownPct = drawdown;
          }
        }
      }
      yearlyBalances[year].push(balance);
    }
    pathMaxDrawdowns.push(maxDrawdownPct);
  }

  const percentiles: PercentilePoint[] = yearlyBalances.map((values, year) => {
    const sorted = [...values].sort((a, b) => a - b);
    return {
      year,
      p10: linearPercentile(sorted, 10),
      p25: linearPercentile(sorted, 25),
      p50: linearPercentile(sorted, 50),
      p75: linearPercentile(sorted, 75),
      p90: linearPercentile(sorted, 90),
      deterministic: deterministicSeries[year],
    };
  });

  const finalYear = percentiles[percentiles.length - 1];
  const finalValues = yearlyBalances[yearlyBalances.length - 1];
  const gainsCount = finalValues.filter((val) => val >= totalContributed).length;
  const sortedDrawdowns = [...pathMaxDrawdowns].sort((a, b) => a - b);

  return {
    runId: options.runId ?? `sim_fixture_${input.seed}_${input.horizonYears}y`,
    createdAt: options.createdAt ?? new Date().toISOString(),
    source: options.source ?? 'monte-carlo-fixture',
    capabilityLabel: 'ANALYTICAL',
    input: { ...input },
    percentiles,
    assumptions: buildAssumptions(input),
    stressScenarios: buildStressScenarios(input, finalYear.p50),
    summary: {
      endingP10: finalYear.p10,
      endingP50: finalYear.p50,
      endingP90: finalYear.p90,
      deterministicEnding: finalYear.deterministic,
      probabilityOfGainPct: roundCurrency((gainsCount / input.numPaths) * 100),
      medianMaxDrawdownPct: linearPercentile(sortedDrawdowns, 50),
    },
  };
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

function mapPercentilePoint(raw: unknown, index: number): PercentilePoint {
  const rec = asRecord(raw) ?? {};
  const p50 = asNumber(rec.p50) ?? asNumber(rec.median) ?? 0;
  return {
    year: asNumber(rec.year) ?? asNumber(rec.step) ?? index,
    p10: asNumber(rec.p10) ?? p50,
    p25: asNumber(rec.p25) ?? p50,
    p50,
    p75: asNumber(rec.p75) ?? p50,
    p90: asNumber(rec.p90) ?? p50,
    deterministic: asNumber(rec.deterministic) ?? asNumber(rec.closed_form) ?? p50,
  };
}

function mapApiSimulationRun(raw: unknown): SimulationRun {
  const rec = asRecord(raw);
  if (!rec) {
    throw new Error('Malformed simulation response from server.');
  }

  const inputRec = asRecord(rec.input) ?? asRecord(rec.parameters) ?? {};
  const assumptionsRec = asRecord(rec.assumptions) ?? {};

  const currencyRaw = (
    asString(inputRec.currency) ??
    asString(assumptionsRec.currency) ??
    asString(rec.currency) ??
    'USD'
  ).toUpperCase();
  const currency: 'USD' | 'INR' = currencyRaw === 'INR' ? 'INR' : 'USD';

  const input: SimulationInput = {
    portfolioLabel:
      asString(inputRec.portfolioLabel) ??
      asString(inputRec.portfolio_label) ??
      asString(rec.portfolio_label) ??
      'Saved Simulation Run',
    initialCapital:
      asNumber(inputRec.initialCapital) ??
      asNumber(inputRec.initial_capital) ??
      asNumber(assumptionsRec.initial_capital) ??
      DEFAULT_SIMULATION_INPUT.initialCapital,
    monthlyContribution:
      asNumber(inputRec.monthlyContribution) ??
      asNumber(inputRec.monthly_contribution) ??
      asNumber(assumptionsRec.monthly_contribution) ??
      DEFAULT_SIMULATION_INPUT.monthlyContribution,
    horizonYears:
      asNumber(inputRec.horizonYears) ??
      asNumber(inputRec.horizon_years) ??
      asNumber(assumptionsRec.horizon_years) ??
      DEFAULT_SIMULATION_INPUT.horizonYears,
    expectedReturnPct:
      asNumber(inputRec.expectedReturnPct) ??
      asNumber(inputRec.expected_return_pct) ??
      asNumber(assumptionsRec.expected_annual_return_pct) ??
      DEFAULT_SIMULATION_INPUT.expectedReturnPct,
    volatilityPct:
      asNumber(inputRec.volatilityPct) ??
      asNumber(inputRec.volatility_pct) ??
      asNumber(assumptionsRec.annual_volatility_pct) ??
      DEFAULT_SIMULATION_INPUT.volatilityPct,
    numPaths:
      asNumber(inputRec.numPaths) ??
      asNumber(inputRec.num_paths) ??
      asNumber(assumptionsRec.num_paths) ??
      DEFAULT_SIMULATION_INPUT.numPaths,
    seed:
      asNumber(inputRec.seed) ??
      asNumber(assumptionsRec.seed) ??
      DEFAULT_SIMULATION_INPUT.seed,
    currency,
  };

  const rawPercentiles = Array.isArray(rec.percentiles)
    ? rec.percentiles
    : Array.isArray(rec.fan_chart)
      ? rec.fan_chart
      : Array.isArray(rec.series)
        ? rec.series
        : [];
  const percentiles = rawPercentiles.map(mapPercentilePoint);
  if (percentiles.length === 0) {
    throw new Error('Simulation response did not contain percentile fan-chart data.');
  }

  const defaultAssumptions = buildAssumptions(input);
  const rawLimitations = Array.isArray(assumptionsRec.limitations)
    ? assumptionsRec.limitations
        .map((item) => asString(item))
        .filter((item): item is string => Boolean(item))
    : defaultAssumptions.limitations;

  const assumptions: SimulationAssumptions = {
    modelName:
      asString(assumptionsRec.modelName) ??
      asString(assumptionsRec.model_name) ??
      defaultAssumptions.modelName,
    distribution:
      asString(assumptionsRec.distribution) ?? defaultAssumptions.distribution,
    seed: asNumber(assumptionsRec.seed) ?? input.seed,
    numPaths:
      asNumber(assumptionsRec.numPaths) ??
      asNumber(assumptionsRec.num_paths) ??
      input.numPaths,
    horizonYears:
      asNumber(assumptionsRec.horizonYears) ??
      asNumber(assumptionsRec.horizon_years) ??
      input.horizonYears,
    expectedAnnualReturnPct:
      asNumber(assumptionsRec.expectedAnnualReturnPct) ??
      asNumber(assumptionsRec.expected_annual_return_pct) ??
      input.expectedReturnPct,
    annualVolatilityPct:
      asNumber(assumptionsRec.annualVolatilityPct) ??
      asNumber(assumptionsRec.annual_volatility_pct) ??
      input.volatilityPct,
    initialCapital:
      asNumber(assumptionsRec.initialCapital) ??
      asNumber(assumptionsRec.initial_capital) ??
      input.initialCapital,
    monthlyContribution:
      asNumber(assumptionsRec.monthlyContribution) ??
      asNumber(assumptionsRec.monthly_contribution) ??
      input.monthlyContribution,
    currency,
    inflationAdjusted:
      typeof assumptionsRec.inflationAdjusted === 'boolean'
        ? assumptionsRec.inflationAdjusted
        : typeof assumptionsRec.inflation_adjusted === 'boolean'
          ? assumptionsRec.inflation_adjusted
          : false,
    feesAndTaxesIncluded:
      typeof assumptionsRec.feesAndTaxesIncluded === 'boolean'
        ? assumptionsRec.feesAndTaxesIncluded
        : typeof assumptionsRec.fees_and_taxes_included === 'boolean'
          ? assumptionsRec.fees_and_taxes_included
          : false,
    zeroVolatilityClosedFormNote:
      asString(assumptionsRec.zeroVolatilityClosedFormNote) ??
      asString(assumptionsRec.zero_volatility_closed_form_note) ??
      defaultAssumptions.zeroVolatilityClosedFormNote,
    limitations: rawLimitations.length > 0 ? rawLimitations : defaultAssumptions.limitations,
  };

  const rawStress = Array.isArray(rec.stressScenarios)
    ? rec.stressScenarios
    : Array.isArray(rec.stress_scenarios)
      ? rec.stress_scenarios
      : [];
  const lastPoint = percentiles[percentiles.length - 1];
  const stressScenarios: StressScenarioResult[] = rawStress
    .map((item, idx): StressScenarioResult | null => {
      const sRec = asRecord(item);
      if (!sRec) {
        return null;
      }
      return {
        id: asString(sRec.id) ?? `stress_${idx}`,
        name: asString(sRec.name) ?? `Stress Scenario ${idx + 1}`,
        shockPct: asNumber(sRec.shockPct) ?? asNumber(sRec.shock_pct) ?? -20,
        shockYear: asNumber(sRec.shockYear) ?? asNumber(sRec.shock_year) ?? 1,
        stressedMedianEnding:
          asNumber(sRec.stressedMedianEnding) ??
          asNumber(sRec.stressed_median_ending) ??
          lastPoint.p10,
        baselineMedianEnding:
          asNumber(sRec.baselineMedianEnding) ??
          asNumber(sRec.baseline_median_ending) ??
          lastPoint.p50,
        maxDrawdownPct:
          asNumber(sRec.maxDrawdownPct) ?? asNumber(sRec.max_drawdown_pct) ?? 20,
        estimatedRecoveryYears:
          asNumber(sRec.estimatedRecoveryYears) ??
          asNumber(sRec.estimated_recovery_years) ??
          null,
        description:
          asString(sRec.description) ?? 'Historical drawdown stress projection.',
      };
    })
    .filter((item): item is StressScenarioResult => item !== null);

  const summaryRec = asRecord(rec.summary) ?? {};
  const summary: SimulationSummary = {
    endingP10:
      asNumber(summaryRec.endingP10) ?? asNumber(summaryRec.ending_p10) ?? lastPoint.p10,
    endingP50:
      asNumber(summaryRec.endingP50) ?? asNumber(summaryRec.ending_p50) ?? lastPoint.p50,
    endingP90:
      asNumber(summaryRec.endingP90) ?? asNumber(summaryRec.ending_p90) ?? lastPoint.p90,
    deterministicEnding:
      asNumber(summaryRec.deterministicEnding) ??
      asNumber(summaryRec.deterministic_ending) ??
      lastPoint.deterministic,
    probabilityOfGainPct:
      asNumber(summaryRec.probabilityOfGainPct) ??
      asNumber(summaryRec.probability_of_gain_pct) ??
      50,
    medianMaxDrawdownPct:
      asNumber(summaryRec.medianMaxDrawdownPct) ??
      asNumber(summaryRec.median_max_drawdown_pct) ??
      0,
  };

  return {
    runId: asString(rec.runId) ?? asString(rec.run_id) ?? asString(rec.id) ?? 'sim_api_run',
    createdAt:
      asString(rec.createdAt) ?? asString(rec.created_at) ?? new Date().toISOString(),
    source: asString(rec.source) ?? 'simulations-api',
    capabilityLabel: 'ANALYTICAL',
    input,
    percentiles,
    assumptions,
    stressScenarios,
    summary,
  };
}

async function simulationApiRequest(
  path: string,
  init: RequestInit = {}
): Promise<{ status: number; ok: boolean; payload: unknown }> {
  const config = getSimulationConfig();
  const fetchFn =
    config.fetchImpl ??
    (typeof globalThis.fetch === 'function' ? globalThis.fetch.bind(globalThis) : undefined);

  if (!fetchFn) {
    throw new Error('Simulation API fetch implementation is unavailable.');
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

export const simulationService: SimulationClient = {
  listRuns: async (): Promise<SimulationRun[]> => {
    const config = getSimulationConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await simulationApiRequest('/api/v1/simulations');
      if (status === 401 || status === 403) {
        throw new Error('Authentication required to access your saved simulation runs.');
      }
      if (!ok) {
        throw new Error(
          extractApiError(payload, 'Unable to load saved simulations right now.')
        );
      }
      const data = unwrapEnvelope(payload);
      const rawItems = Array.isArray(data)
        ? data
        : asRecord(data)?.items && Array.isArray(asRecord(data)?.items)
          ? (asRecord(data)?.items as unknown[])
          : asRecord(data)?.runs && Array.isArray(asRecord(data)?.runs)
            ? (asRecord(data)?.runs as unknown[])
            : [];
      return rawItems.map(mapApiSimulationRun);
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    return [...fixtureRunsStore];
  },

  runSimulation: async (input: SimulationInput): Promise<SimulationRun> => {
    const validationErrors = validateSimulationInput(input);
    if (validationErrors.length > 0) {
      throw new Error(validationErrors[0]);
    }

    const config = getSimulationConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await simulationApiRequest('/api/v1/simulations/run', {
        method: 'POST',
        body: JSON.stringify({
          portfolio_label: input.portfolioLabel.trim(),
          initial_capital: input.initialCapital,
          monthly_contribution: input.monthlyContribution,
          horizon_years: input.horizonYears,
          expected_return_pct: input.expectedReturnPct,
          volatility_pct: input.volatilityPct,
          num_paths: input.numPaths,
          seed: input.seed,
          currency: input.currency,
        }),
      });
      if (status === 401 || status === 403) {
        throw new Error('Authentication required to run and save simulations.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Simulation run failed. Please retry.'));
      }
      return mapApiSimulationRun(unwrapEnvelope(payload));
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    const run = runDeterministicMonteCarlo(input, {
      runId: `sim_fixture_${fixtureRunCounter++}_seed_${input.seed}`,
    });
    fixtureRunsStore = [run, ...fixtureRunsStore];
    return run;
  },

  getRun: async (runId: string): Promise<SimulationRun> => {
    const config = getSimulationConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await simulationApiRequest(
        `/api/v1/simulations/${encodeURIComponent(runId)}`
      );
      if (status === 404) {
        throw new Error('Simulation run not found for the current user.');
      }
      if (status === 401 || status === 403) {
        throw new Error('Not authorized to view this simulation run.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to load simulation run.'));
      }
      return mapApiSimulationRun(unwrapEnvelope(payload));
    }

    await new Promise((resolve) => setTimeout(resolve, 30));
    const found = fixtureRunsStore.find((item) => item.runId === runId);
    if (!found) {
      throw new Error('Simulation run not found for the current user.');
    }
    return found;
  },
};

interface FanChartProps {
  percentiles: PercentilePoint[];
  currency: 'USD' | 'INR';
  selectedYear: number;
  onSelectYear: (year: number) => void;
}

const FanChart: React.FC<FanChartProps> = ({
  percentiles,
  currency,
  selectedYear,
  onSelectYear,
}) => {
  const width = 760;
  const height = 320;
  const padLeft = 72;
  const padRight = 24;
  const padTop = 20;
  const padBottom = 42;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const maxYear = Math.max(1, percentiles[percentiles.length - 1]?.year ?? 1);
  const allValues = percentiles.flatMap((pt) => [pt.p10, pt.p90, pt.deterministic]);
  const rawMax = Math.max(...allValues, 1);
  const rawMin = Math.min(...allValues, 0);
  const yMin = Math.min(0, rawMin);
  const yMax = rawMax <= yMin ? yMin + 100 : rawMax * 1.08;

  const xForYear = (year: number) => padLeft + (year / maxYear) * plotW;
  const yForVal = (val: number) =>
    padTop + plotH - ((val - yMin) / (yMax - yMin)) * plotH;

  const bandPolygon = (upperKey: 'p90' | 'p75', lowerKey: 'p10' | 'p25') => {
    const upper = percentiles.map((pt) => `${xForYear(pt.year).toFixed(1)},${yForVal(pt[upperKey]).toFixed(1)}`);
    const lower = [...percentiles]
      .reverse()
      .map((pt) => `${xForYear(pt.year).toFixed(1)},${yForVal(pt[lowerKey]).toFixed(1)}`);
    return [...upper, ...lower].join(' ');
  };

  const linePoints = (key: 'p50' | 'deterministic') =>
    percentiles
      .map((pt) => `${xForYear(pt.year).toFixed(1)},${yForVal(pt[key]).toFixed(1)}`)
      .join(' ');

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => yMin + (yMax - yMin) * fraction);
  const xStep = maxYear <= 10 ? 1 : Math.ceil(maxYear / 8);
  const xTicks = percentiles
    .filter((pt) => pt.year === 0 || pt.year === maxYear || pt.year % xStep === 0)
    .map((pt) => pt.year);

  const inspected =
    percentiles.find((pt) => pt.year === selectedYear) ?? percentiles[percentiles.length - 1];

  return (
    <div data-testid="simulation-fan-chart">
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '16px',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: '12px',
          fontSize: '0.8rem',
          color: 'var(--text-secondary)',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px', alignItems: 'center' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '12px',
                height: '12px',
                borderRadius: '3px',
                background: 'rgba(99, 102, 241, 0.25)',
                border: '1px solid rgba(99, 102, 241, 0.55)',
              }}
            />
            p10–p90 Outer Band
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '12px',
                height: '12px',
                borderRadius: '3px',
                background: 'rgba(16, 185, 129, 0.32)',
                border: '1px solid rgba(16, 185, 129, 0.65)',
              }}
            />
            p25–p75 Interquartile Band
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '14px',
                height: '3px',
                background: '#10b981',
                borderRadius: '2px',
              }}
            />
            p50 Median
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '14px',
                height: '2px',
                borderTop: '2px dashed #06b6d4',
              }}
            />
            Closed-Form Baseline
          </span>
        </div>
        <span>Hover or scrub year to inspect percentiles</span>
      </div>

      <div style={{ width: '100%', overflowX: 'auto' }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`Monte Carlo simulation fan chart over ${maxYear} years`}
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
                  stroke="rgba(255,255,255,0.08)"
                  strokeDasharray="3 3"
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="#94a3b8"
                  fontSize="11"
                >
                  {formatCompactMoney(tick, currency)}
                </text>
              </g>
            );
          })}

          {xTicks.map((yr) => {
            const x = xForYear(yr);
            return (
              <text
                key={yr}
                x={x}
                y={height - 14}
                textAnchor="middle"
                fill="#94a3b8"
                fontSize="11"
              >
                Yr {yr}
              </text>
            );
          })}

          <polygon
            data-testid="fan-band-p10-p90"
            points={bandPolygon('p90', 'p10')}
            fill="rgba(99, 102, 241, 0.2)"
            stroke="rgba(99, 102, 241, 0.45)"
            strokeWidth="1"
          />

          <polygon
            data-testid="fan-band-p25-p75"
            points={bandPolygon('p75', 'p25')}
            fill="rgba(16, 185, 129, 0.28)"
            stroke="rgba(16, 185, 129, 0.5)"
            strokeWidth="1"
          />

          <polyline
            data-testid="fan-line-deterministic"
            fill="none"
            stroke="#06b6d4"
            strokeWidth="2"
            strokeDasharray="5 4"
            points={linePoints('deterministic')}
          />

          <polyline
            data-testid="fan-line-p50"
            fill="none"
            stroke="#10b981"
            strokeWidth="3"
            points={linePoints('p50')}
          />

          {inspected && (
            <line
              x1={xForYear(inspected.year)}
              y1={padTop}
              x2={xForYear(inspected.year)}
              y2={padTop + plotH}
              stroke="rgba(248, 250, 252, 0.35)"
              strokeDasharray="4 4"
            />
          )}

          {percentiles.map((pt) => (
            <circle
              key={pt.year}
              cx={xForYear(pt.year)}
              cy={yForVal(pt.p50)}
              r={pt.year === selectedYear ? 5.5 : 3.5}
              fill={pt.year === selectedYear ? '#ffffff' : '#10b981'}
              stroke="#0b0f19"
              strokeWidth="1.5"
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => onSelectYear(pt.year)}
              onClick={() => onSelectYear(pt.year)}
            />
          ))}
        </svg>
      </div>

      <div
        style={{
          marginTop: '12px',
          display: 'flex',
          flexDirection: 'column',
          gap: '10px',
          padding: '14px',
          borderRadius: '10px',
          background: 'rgba(255, 255, 255, 0.03)',
          border: '1px solid var(--border-glass)',
        }}
        data-testid="fan-year-inspector"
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
            htmlFor="fan-year-scrubber"
            style={{ fontSize: '0.85rem', fontWeight: 600, color: '#ffffff' }}
          >
            Inspect Horizon Year: Year {inspected.year}
          </label>
          <input
            id="fan-year-scrubber"
            type="range"
            min={0}
            max={maxYear}
            value={inspected.year}
            onChange={(e) => onSelectYear(Number(e.target.value))}
            style={{ width: '220px', accentColor: '#10b981' }}
          />
        </div>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
            gap: '10px',
            fontSize: '0.8rem',
          }}
        >
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>p10 (Downside)</span>
            <strong style={{ color: '#f8fafc' }}>{formatMoney(inspected.p10, currency)}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>p25</span>
            <strong style={{ color: '#f8fafc' }}>{formatMoney(inspected.p25, currency)}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--primary-emerald)', display: 'block' }}>p50 (Median)</span>
            <strong style={{ color: '#10b981' }}>{formatMoney(inspected.p50, currency)}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>p75</span>
            <strong style={{ color: '#f8fafc' }}>{formatMoney(inspected.p75, currency)}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>p90 (Upside)</span>
            <strong style={{ color: '#f8fafc' }}>{formatMoney(inspected.p90, currency)}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--accent-cyan)', display: 'block' }}>Closed-Form</span>
            <strong style={{ color: '#06b6d4' }}>
              {formatMoney(inspected.deterministic, currency)}
            </strong>
          </div>
        </div>
      </div>
    </div>
  );
};

export interface SimulationsPageProps {
  client?: SimulationClient;
  initialInput?: Partial<SimulationInput>;
}

export const SimulationsPage: React.FC<SimulationsPageProps> = ({
  client = simulationService,
  initialInput,
}) => {
  const [formInput, setFormInput] = useState<SimulationInput>({
    ...DEFAULT_SIMULATION_INPUT,
    ...initialInput,
  });
  const [activeRun, setActiveRun] = useState<SimulationRun | null>(null);
  const [savedRuns, setSavedRuns] = useState<SimulationRun[]>([]);
  const [loadingInitial, setLoadingInitial] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [selectedYear, setSelectedYear] = useState<number>(
    initialInput?.horizonYears ?? DEFAULT_SIMULATION_INPUT.horizonYears
  );
  const [showTable, setShowTable] = useState(false);

  const config = getSimulationConfig();

  const liveAssumptions = useMemo(
    () => activeRun?.assumptions ?? buildAssumptions(formInput),
    [activeRun, formInput]
  );

  const loadSavedRuns = useCallback(async () => {
    setLoadingInitial(true);
    setError(null);
    try {
      const runs = await client.listRuns();
      setSavedRuns(runs);
      if (runs.length > 0) {
        setActiveRun(runs[0]);
        setFormInput(runs[0].input);
        setSelectedYear(runs[0].input.horizonYears);
      } else if (config.mode === 'fixture') {
        const baseline = runDeterministicMonteCarlo(
          { ...DEFAULT_SIMULATION_INPUT, ...initialInput },
          { runId: 'sim_fixture_initial_preview', source: 'monte-carlo-fixture' }
        );
        setActiveRun(baseline);
        setSelectedYear(baseline.input.horizonYears);
      } else {
        setActiveRun(null);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load simulation runs right now.'
      );
      setActiveRun(null);
    } finally {
      setLoadingInitial(false);
    }
  }, [client, config.mode, initialInput]);

  useEffect(() => {
    void loadSavedRuns();
  }, [loadSavedRuns]);

  const handleRunSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    const errors = validateSimulationInput(formInput);
    if (errors.length > 0) {
      setValidationErrors(errors);
      return;
    }
    setValidationErrors([]);
    setError(null);
    setRunning(true);
    try {
      const result = await client.runSimulation(formInput);
      setActiveRun(result);
      setSelectedYear(result.input.horizonYears);
      setSavedRuns((prev) => [
        result,
        ...prev.filter((existing) => existing.runId !== result.runId),
      ]);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to execute simulation run.'
      );
    } finally {
      setRunning(false);
    }
  };

  const handleSelectSavedRun = async (runId: string) => {
    setError(null);
    setRunning(true);
    try {
      const loaded = await client.getRun(runId);
      setActiveRun(loaded);
      setFormInput(loaded.input);
      setSelectedYear(loaded.input.horizonYears);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to load saved simulation run.'
      );
    } finally {
      setRunning(false);
    }
  };

  const updateNumericField = (field: keyof SimulationInput, rawValue: string) => {
    const parsed = rawValue.trim() === '' ? NaN : Number(rawValue);
    setFormInput((prev) => ({ ...prev, [field]: parsed }));
  };

  return (
    <div>
      {/* Header & Capability Label */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '20px',
        }}
      >
        <div>
          <h2 style={{ fontSize: '1.75rem', color: '#ffffff' }}>
            Predictive Risk &amp; Monte Carlo Simulations
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            Reproducible seeded Monte Carlo fan chart, stress drawdowns, and transparent model assumptions
          </p>
        </div>
        <span
          data-testid="simulations-capability-badge"
          className="badge badge-info"
          style={{ fontSize: '0.75rem' }}
        >
          ANALYTICAL · {config.mode === 'api' ? 'Live API' : 'Deterministic Fixture Engine'}
        </span>
      </div>

      {/* Analytical Disclaimer */}
      <div
        data-testid="simulations-disclaimer"
        style={{
          marginBottom: '20px',
          padding: '12px 16px',
          borderRadius: '10px',
          background: 'rgba(6, 182, 212, 0.08)',
          border: '1px solid rgba(6, 182, 212, 0.28)',
          color: '#cbd5e1',
          fontSize: '0.82rem',
          display: 'flex',
          alignItems: 'flex-start',
          gap: '10px',
        }}
      >
        <Info size={18} color="#06b6d4" style={{ flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong>ANALYTICAL MODEL:</strong> Projections are deterministic seeded simulations for educational exploration only. They do not represent real-money execution, guaranteed outcomes, or licensed investment advice.
        </div>
      </div>

      {/* ALWAYS-VISIBLE ASSUMPTIONS PANEL (Acceptance Criterion: S4-NI01) */}
      <section
        aria-label="Simulation assumptions"
        data-testid="assumptions-panel"
        className="glass-card"
        style={{
          padding: '20px 24px',
          marginBottom: '24px',
          borderLeft: '4px solid var(--accent-cyan)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '10px',
            marginBottom: '14px',
          }}
        >
          <h3
            style={{
              fontSize: '1.05rem',
              color: '#ffffff',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <ShieldAlert size={18} color="#06b6d4" />
            Model Assumptions &amp; Scope (Always Visible)
          </h3>
          <span
            data-testid="assumptions-seed-badge"
            style={{
              fontSize: '0.75rem',
              padding: '4px 10px',
              borderRadius: '999px',
              background: 'rgba(16, 185, 129, 0.14)',
              border: '1px solid rgba(16, 185, 129, 0.35)',
              color: '#10b981',
              fontWeight: 600,
            }}
          >
            Seed: {Number.isFinite(liveAssumptions.seed) ? liveAssumptions.seed : 'Invalid'} ·{' '}
            {Number.isFinite(liveAssumptions.numPaths) ? liveAssumptions.numPaths : '—'} paths
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))',
            gap: '12px',
            marginBottom: '14px',
            fontSize: '0.82rem',
          }}
        >
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>Model</span>
            <strong style={{ color: '#f8fafc' }}>{liveAssumptions.modelName}</strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>
              Expected Return / Volatility
            </span>
            <strong style={{ color: '#f8fafc' }}>
              {Number.isFinite(liveAssumptions.expectedAnnualReturnPct)
                ? `${liveAssumptions.expectedAnnualReturnPct}%`
                : '—'}{' '}
              /{' '}
              {Number.isFinite(liveAssumptions.annualVolatilityPct)
                ? `${liveAssumptions.annualVolatilityPct}%`
                : '—'}
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>
              Capital &amp; Contribution
            </span>
            <strong style={{ color: '#f8fafc' }}>
              {Number.isFinite(liveAssumptions.initialCapital)
                ? formatMoney(liveAssumptions.initialCapital, liveAssumptions.currency)
                : '—'}{' '}
              +{' '}
              {Number.isFinite(liveAssumptions.monthlyContribution)
                ? formatMoney(liveAssumptions.monthlyContribution, liveAssumptions.currency)
                : '—'}
              /mo
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>
              Inflation, Fees &amp; Taxes
            </span>
            <strong style={{ color: '#f59e0b' }}>
              {liveAssumptions.inflationAdjusted ? 'Real' : 'Nominal'} ·{' '}
              {liveAssumptions.feesAndTaxesIncluded
                ? 'Fees/tax included'
                : 'Fees & taxes not modelled'}
            </strong>
          </div>
        </div>

        <div
          style={{
            fontSize: '0.78rem',
            color: 'var(--text-secondary)',
            borderTop: '1px solid var(--border-glass)',
            paddingTop: '10px',
          }}
        >
          <p style={{ marginBottom: '6px' }}>
            <strong>Closed-form check:</strong> {liveAssumptions.zeroVolatilityClosedFormNote}
          </p>
          <ul style={{ paddingLeft: '18px', display: 'grid', gap: '4px' }}>
            {liveAssumptions.limitations.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      </section>

      {/* Main Grid: Controls + Fan Chart */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          alignItems: 'start',
        }}
      >
        {/* Left: Simulation Parameter Controls */}
        <section className="glass-card" style={{ padding: '24px' }}>
          <h3
            style={{
              fontSize: '1.1rem',
              color: '#ffffff',
              marginBottom: '16px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Sliders size={18} color="#10b981" /> Simulation Parameters
          </h3>

          <form
            data-testid="simulation-form"
            onSubmit={handleRunSimulation}
            style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}
          >
            <div>
              <label
                htmlFor="sim-label"
                style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
              >
                Scenario Label
              </label>
              <input
                id="sim-label"
                type="text"
                value={formInput.portfolioLabel}
                onChange={(e) =>
                  setFormInput((prev) => ({ ...prev, portfolioLabel: e.target.value }))
                }
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  borderRadius: '8px',
                  background: 'var(--bg-input)',
                  border: '1px solid var(--border-glass)',
                  color: '#ffffff',
                }}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label
                  htmlFor="sim-initial-capital"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Initial Capital
                </label>
                <input
                  id="sim-initial-capital"
                  type="number"
                  min={0}
                  step="100"
                  value={Number.isFinite(formInput.initialCapital) ? formInput.initialCapital : ''}
                  onChange={(e) => updateNumericField('initialCapital', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-monthly-contribution"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Monthly Contribution
                </label>
                <input
                  id="sim-monthly-contribution"
                  type="number"
                  min={0}
                  step="50"
                  value={
                    Number.isFinite(formInput.monthlyContribution)
                      ? formInput.monthlyContribution
                      : ''
                  }
                  onChange={(e) => updateNumericField('monthlyContribution', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label
                  htmlFor="sim-horizon"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Horizon (Years)
                </label>
                <input
                  id="sim-horizon"
                  type="number"
                  min={1}
                  max={50}
                  value={Number.isFinite(formInput.horizonYears) ? formInput.horizonYears : ''}
                  onChange={(e) => updateNumericField('horizonYears', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-currency"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Currency
                </label>
                <select
                  id="sim-currency"
                  value={formInput.currency}
                  onChange={(e) =>
                    setFormInput((prev) => ({
                      ...prev,
                      currency: e.target.value === 'INR' ? 'INR' : 'USD',
                    }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                >
                  <option value="USD">USD ($)</option>
                  <option value="INR">INR (₹)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label
                  htmlFor="sim-return"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Expected Return (% p.a.)
                </label>
                <input
                  id="sim-return"
                  type="number"
                  step="0.5"
                  value={
                    Number.isFinite(formInput.expectedReturnPct)
                      ? formInput.expectedReturnPct
                      : ''
                  }
                  onChange={(e) => updateNumericField('expectedReturnPct', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-volatility"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Annual Volatility (% p.a.)
                </label>
                <input
                  id="sim-volatility"
                  type="number"
                  min={0}
                  step="0.5"
                  value={Number.isFinite(formInput.volatilityPct) ? formInput.volatilityPct : ''}
                  onChange={(e) => updateNumericField('volatilityPct', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div>
                <label
                  htmlFor="sim-paths"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Simulation Paths
                </label>
                <input
                  id="sim-paths"
                  type="number"
                  min={50}
                  max={5000}
                  step="50"
                  value={Number.isFinite(formInput.numPaths) ? formInput.numPaths : ''}
                  onChange={(e) => updateNumericField('numPaths', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-seed"
                  style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Random Seed
                </label>
                <input
                  id="sim-seed"
                  type="number"
                  min={0}
                  value={Number.isFinite(formInput.seed) ? formInput.seed : ''}
                  onChange={(e) => updateNumericField('seed', e.target.value)}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '8px',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-glass)',
                    color: '#ffffff',
                  }}
                />
              </div>
            </div>

            {validationErrors.length > 0 && (
              <div
                role="alert"
                data-testid="simulation-validation-error"
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  background: 'rgba(239, 68, 68, 0.12)',
                  border: '1px solid rgba(239, 68, 68, 0.35)',
                  color: '#fecaca',
                  fontSize: '0.8rem',
                }}
              >
                {validationErrors[0]}
              </div>
            )}

            <button
              type="submit"
              className="btn-primary"
              disabled={running}
              style={{ justifyContent: 'center', marginTop: '4px' }}
            >
              <Play size={16} />
              {running ? 'Running simulation…' : 'Run Simulation'}
            </button>
          </form>
        </section>

        {/* Right: Fan Chart, Summary & Table Toggle */}
        <section className="glass-card" style={{ padding: '24px', gridColumn: 'span 1' }}>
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
                color: '#ffffff',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <BarChart3 size={18} color="#10b981" /> Percentile Fan Chart
            </h3>

            {activeRun && (
              <button
                type="button"
                className="btn-secondary"
                data-testid="toggle-percentile-table"
                onClick={() => setShowTable((prev) => !prev)}
                style={{ fontSize: '0.78rem', padding: '6px 12px' }}
              >
                <TableIcon size={14} />
                {showTable ? 'Show Fan Chart' : 'View Percentile Table'}
              </button>
            )}
          </div>

          {loadingInitial && (
            <div
              data-testid="simulations-loading"
              style={{ padding: '24px 0', color: 'var(--text-secondary)' }}
            >
              Loading simulations and saved runs…
            </div>
          )}

          {!loadingInitial && error && (
            <div
              role="alert"
              data-testid="simulations-error"
              style={{
                padding: '16px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.12)',
                border: '1px solid rgba(239, 68, 68, 0.35)',
                color: '#fecaca',
                fontSize: '0.85rem',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '12px',
              }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <AlertTriangle size={16} /> {error}
              </span>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void loadSavedRuns()}
                style={{ fontSize: '0.75rem', padding: '6px 10px' }}
              >
                <RefreshCw size={14} /> Retry
              </button>
            </div>
          )}

          {!loadingInitial && !error && !activeRun && (
            <div
              data-testid="simulations-empty"
              style={{
                padding: '28px',
                textAlign: 'center',
                color: 'var(--text-secondary)',
                borderRadius: '10px',
                background: 'rgba(255,255,255,0.02)',
                border: '1px dashed var(--border-glass)',
              }}
            >
              <Activity size={26} style={{ marginBottom: '8px', opacity: 0.7 }} />
              <p>No simulation selected yet. Configure parameters and click Run Simulation.</p>
            </div>
          )}

          {!loadingInitial && !error && activeRun && (
            <>
              <div
                data-testid="simulation-summary"
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))',
                  gap: '12px',
                  marginBottom: '18px',
                }}
              >
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'rgba(16, 185, 129, 0.08)',
                    border: '1px solid rgba(16, 185, 129, 0.28)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                    Median Ending (p50)
                  </div>
                  <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#10b981' }}>
                    {formatMoney(activeRun.summary.endingP50, activeRun.input.currency)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'rgba(255,255,255,0.03)',
                    border: '1px solid var(--border-glass)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                    p10 – p90 Range
                  </div>
                  <div style={{ fontSize: '0.88rem', fontWeight: 600, color: '#ffffff' }}>
                    {formatCompactMoney(activeRun.summary.endingP10, activeRun.input.currency)} –{' '}
                    {formatCompactMoney(activeRun.summary.endingP90, activeRun.input.currency)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'rgba(255,255,255,0.03)',
                    border: '1px solid var(--border-glass)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                    Closed-Form Baseline
                  </div>
                  <div style={{ fontSize: '0.95rem', fontWeight: 600, color: '#06b6d4' }}>
                    {formatMoney(activeRun.summary.deterministicEnding, activeRun.input.currency)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: 'rgba(255,255,255,0.03)',
                    border: '1px solid var(--border-glass)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                    Gain Prob / Med Max DD
                  </div>
                  <div style={{ fontSize: '0.92rem', fontWeight: 600, color: '#ffffff' }}>
                    {activeRun.summary.probabilityOfGainPct}% / -{activeRun.summary.medianMaxDrawdownPct}%
                  </div>
                </div>
              </div>

              {!showTable ? (
                <FanChart
                  percentiles={activeRun.percentiles}
                  currency={activeRun.input.currency}
                  selectedYear={selectedYear}
                  onSelectYear={setSelectedYear}
                />
              ) : (
                <div style={{ overflowX: 'auto' }} data-testid="percentile-table">
                  <table
                    style={{
                      width: '100%',
                      borderCollapse: 'collapse',
                      fontSize: '0.8rem',
                      textAlign: 'right',
                    }}
                  >
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border-glass)', color: 'var(--text-muted)' }}>
                        <th style={{ padding: '8px', textAlign: 'left' }}>Year</th>
                        <th style={{ padding: '8px' }}>p10</th>
                        <th style={{ padding: '8px' }}>p25</th>
                        <th style={{ padding: '8px' }}>p50</th>
                        <th style={{ padding: '8px' }}>p75</th>
                        <th style={{ padding: '8px' }}>p90</th>
                        <th style={{ padding: '8px' }}>Closed-Form</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activeRun.percentiles.map((pt) => (
                        <tr
                          key={pt.year}
                          style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}
                        >
                          <td style={{ padding: '8px', textAlign: 'left', fontWeight: 600 }}>
                            Year {pt.year}
                          </td>
                          <td style={{ padding: '8px' }}>{formatMoney(pt.p10, activeRun.input.currency)}</td>
                          <td style={{ padding: '8px' }}>{formatMoney(pt.p25, activeRun.input.currency)}</td>
                          <td style={{ padding: '8px', color: '#10b981', fontWeight: 600 }}>
                            {formatMoney(pt.p50, activeRun.input.currency)}
                          </td>
                          <td style={{ padding: '8px' }}>{formatMoney(pt.p75, activeRun.input.currency)}</td>
                          <td style={{ padding: '8px' }}>{formatMoney(pt.p90, activeRun.input.currency)}</td>
                          <td style={{ padding: '8px', color: '#06b6d4' }}>
                            {formatMoney(pt.deterministic, activeRun.input.currency)}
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

      {/* Stress & Drawdown Scenarios + Saved Runs */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          marginTop: '24px',
        }}
      >
        <section className="glass-card" style={{ padding: '24px' }} data-testid="stress-scenarios">
          <h3
            style={{
              fontSize: '1.05rem',
              color: '#ffffff',
              marginBottom: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Activity size={18} color="#f59e0b" /> Stress &amp; Drawdown Scenarios
          </h3>

          {activeRun && activeRun.stressScenarios.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {activeRun.stressScenarios.map((scenario) => (
                <div
                  key={scenario.id}
                  style={{
                    padding: '14px',
                    borderRadius: '10px',
                    background: 'rgba(255,255,255,0.03)',
                    border: '1px solid var(--border-glass)',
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
                    <strong style={{ color: '#ffffff', fontSize: '0.9rem' }}>
                      {scenario.name}
                    </strong>
                    <span className="badge badge-warning">
                      {scenario.shockPct}% @ Yr {scenario.shockYear}
                    </span>
                  </div>
                  <p style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '8px' }}>
                    {scenario.description}
                  </p>
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      gap: '14px',
                      fontSize: '0.78rem',
                      color: '#cbd5e1',
                    }}
                  >
                    <span>
                      Stressed Ending:{' '}
                      <strong>
                        {formatMoney(scenario.stressedMedianEnding, activeRun.input.currency)}
                      </strong>
                    </span>
                    <span>
                      Max Drawdown: <strong>-{scenario.maxDrawdownPct}%</strong>
                    </span>
                    <span>
                      Recovery:{' '}
                      <strong>
                        {scenario.estimatedRecoveryYears !== null
                          ? `~${scenario.estimatedRecoveryYears} yr(s)`
                          : 'Beyond horizon'}
                      </strong>
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
              Run or select a simulation to inspect stress &amp; drawdown scenarios.
            </p>
          )}
        </section>

        <section className="glass-card" style={{ padding: '24px' }} data-testid="saved-runs-panel">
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
                color: '#ffffff',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <History size={18} color="#6366f1" /> Saved Simulation Runs
            </h3>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void loadSavedRuns()}
              disabled={loadingInitial}
              style={{ fontSize: '0.75rem', padding: '5px 10px' }}
            >
              <RefreshCw size={13} /> Refresh
            </button>
          </div>

          {!loadingInitial && savedRuns.length === 0 && (
            <div
              data-testid="saved-runs-empty"
              style={{
                padding: '20px',
                borderRadius: '10px',
                background: 'rgba(255,255,255,0.02)',
                border: '1px dashed var(--border-glass)',
                color: 'var(--text-secondary)',
                fontSize: '0.84rem',
              }}
            >
              No saved simulation runs yet. Run a simulation to save a reproducible snapshot.
            </div>
          )}

          {savedRuns.length > 0 && (
            <div
              data-testid="saved-runs-list"
              style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}
            >
              {savedRuns.map((run) => {
                const isSelected = activeRun?.runId === run.runId;
                return (
                  <div
                    key={run.runId}
                    style={{
                      padding: '12px 14px',
                      borderRadius: '10px',
                      background: isSelected
                        ? 'rgba(16, 185, 129, 0.12)'
                        : 'rgba(255,255,255,0.03)',
                      border: isSelected
                        ? '1px solid rgba(16, 185, 129, 0.45)'
                        : '1px solid var(--border-glass)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '12px',
                    }}
                  >
                    <div>
                      <div
                        style={{
                          fontWeight: 600,
                          color: '#ffffff',
                          fontSize: '0.88rem',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                        }}
                      >
                        {isSelected && <CheckCircle2 size={14} color="#10b981" />}
                        {run.input.portfolioLabel}
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                        Seed {run.input.seed} · {run.input.horizonYears}y · Median{' '}
                        {formatMoney(run.summary.endingP50, run.input.currency)}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => void handleSelectSavedRun(run.runId)}
                      style={{ fontSize: '0.75rem', padding: '6px 10px' }}
                    >
                      Load Run
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Capability Footer */}
      <footer
        data-testid="simulations-footer"
        style={{
          marginTop: '24px',
          paddingTop: '14px',
          borderTop: '1px solid var(--border-glass)',
          fontSize: '0.78rem',
          color: 'var(--text-muted)',
          textAlign: 'center',
        }}
      >
        ANALYTICAL · Educational simulation model only — no real money, brokerage execution, or personalised investment advice.
      </footer>
    </div>
  );
};

export default SimulationsPage;
