import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getActivePlatformBearerToken } from '../services/platformApi';
import {
  AlertTriangle,
  BarChart3,
  Calendar,
  Clock,
  Info,
  Layers,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Table as TableIcon,
  Trash2,
  Wallet,
} from 'lucide-react';

export type DigitalTwinMode = 'fixture' | 'api';
export type TwinCurrency = 'USD' | 'INR' | 'EUR';
export type TwinFigureKind = 'assets' | 'simulated_assets' | string;
export type TwinRunwayStatus = 'ESTIMATE' | 'INSUFFICIENT_SPENDING_HISTORY';

export interface TwinFigure {
  label: string;
  source: string;
  currency: string;
  amount: string;
  kind: TwinFigureKind;
}

export interface TwinRunway {
  cashAmount: string;
  cashLabel: string;
  monthlyExpensesEstimate: string;
  monthlyExpensesPeriodDays: number;
  estimatedMonths: string | null;
  asOfDate: string;
  status: TwinRunwayStatus;
}

export interface TwinLiabilityItem {
  label: string;
  amount: string;
  currency: string;
}

export interface TwinLiabilities {
  reportedAmount: string | null;
  currency: string | null;
  items: TwinLiabilityItem[];
  complete: boolean;
  note: string;
}

export interface TwinExcludedSource {
  source: string;
  reason: string;
}

export interface TwinSnapshot {
  asOfDate: string;
  figures: TwinFigure[];
  combinedNetWorth: null | string;
  combinedNetWorthNote: string;
  runway: TwinRunway;
  liabilities: TwinLiabilities;
  excludedSources: TwinExcludedSource[];
  dataStatus: string;
}

export interface LifeEventDraft {
  id: string;
  label: string;
  month: number;
  amount: number;
}

export interface WhatIfScenarioInput {
  initialValue: number;
  expectedReturnPct: number;
  volatilityPct: number;
  horizonMonths: number;
  numPaths: number;
  seed: number;
  currency: string;
  events: LifeEventDraft[];
}

export interface WhatIfPercentileTrajectory {
  p05: number[];
  p10: number[];
  p25: number[];
  p50: number[];
  p75: number[];
  p90: number[];
  p95: number[];
  p99: number[];
}

export interface WhatIfBranchSummary {
  initialValue: number;
  meanFinalValue: number;
  medianFinalValue: number;
  percentiles: Record<string, number>;
  probabilityOfLoss: number;
  percentileTrajectories: WhatIfPercentileTrajectory;
}

export interface NormalizedLifeEvent {
  label: string;
  month: number;
  amount: number;
  currency: string;
  presentValueAdjustment: number;
}

export interface WhatIfScenarioResult {
  status: 'SIMULATED';
  currency: string;
  seed: number;
  horizonMonths: number;
  baseline: WhatIfBranchSummary;
  scenario: WhatIfBranchSummary;
  scenarioMinusBaselineMean: number;
  events: NormalizedLifeEvent[];
  assumptions: string[];
  disclaimer: string;
}

export interface DigitalTwinServiceConfig {
  mode: DigitalTwinMode;
  apiBaseUrl: string;
  timeoutMs: number;
  fetchImpl?: typeof fetch;
  getAuthToken?: () => string | null;
}

export interface DigitalTwinClient {
  getSnapshot: (asOfDate?: string, signal?: AbortSignal) => Promise<TwinSnapshot>;
  simulateWhatIf: (input: WhatIfScenarioInput) => Promise<WhatIfScenarioResult>;
}

export const DEFAULT_TWIN_SNAPSHOT: TwinSnapshot = {
  asOfDate: '2026-11-28',
  figures: [
    {
      label: 'manual investment assets',
      source: 'manual_portfolios',
      currency: 'USD',
      amount: '25000.00',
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
  combinedNetWorth: null,
  combinedNetWorthNote:
    'Not calculated: source figures are separate, currencies may differ, and liabilities are not recorded.',
  runway: {
    cashAmount: '6200.00',
    cashLabel: 'persistent paper account cash',
    monthlyExpensesEstimate: '1240.00',
    monthlyExpensesPeriodDays: 90,
    estimatedMonths: '5.0',
    asOfDate: '2026-11-28',
    status: 'ESTIMATE',
  },
  liabilities: {
    reportedAmount: null,
    currency: null,
    items: [],
    complete: false,
    note: 'Liability records are not available in the current data model.',
  },
  excludedSources: [
    {
      source: 'legacy_shared_simulation',
      reason: 'The legacy in-memory demo account is shared and has no owner scope.',
    },
  ],
  dataStatus: 'CACHED',
};

export const DEFAULT_WHAT_IF_INPUT: WhatIfScenarioInput = {
  initialValue: 25000,
  expectedReturnPct: 7,
  volatilityPct: 14,
  horizonMonths: 36,
  numPaths: 400,
  seed: 42,
  currency: 'USD',
  events: [
    {
      id: 'evt_1',
      label: 'Emergency home repair',
      month: 12,
      amount: -3500,
    },
  ],
};

let runtimeOverrides: Partial<DigitalTwinServiceConfig> = {};
let fixtureSnapshotStore: TwinSnapshot | null = {
  ...DEFAULT_TWIN_SNAPSHOT,
  figures: DEFAULT_TWIN_SNAPSHOT.figures.map((fig) => ({ ...fig })),
  runway: { ...DEFAULT_TWIN_SNAPSHOT.runway },
  liabilities: { ...DEFAULT_TWIN_SNAPSHOT.liabilities, items: [] },
  excludedSources: DEFAULT_TWIN_SNAPSHOT.excludedSources.map((src) => ({ ...src })),
};

function defaultAuthToken(): string | null {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return getActivePlatformBearerToken() ?? window.sessionStorage.getItem('finex_access_token');
    }
  } catch {
    return getActivePlatformBearerToken();
  }
  return getActivePlatformBearerToken();
}

export function getDigitalTwinConfig(): DigitalTwinServiceConfig {
  const configuredMode = (
    runtimeOverrides.mode ??
    process.env.REACT_APP_DIGITAL_TWIN_MODE ??
    'fixture'
  )
    .toString()
    .trim()
    .toLowerCase();
  const mode: DigitalTwinMode = configuredMode === 'api' ? 'api' : 'fixture';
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

export function configureDigitalTwinService(
  overrides: Partial<DigitalTwinServiceConfig>
): void {
  runtimeOverrides = { ...runtimeOverrides, ...overrides };
}

export function resetDigitalTwinServiceConfig(): void {
  runtimeOverrides = {};
}

export function resetFixtureDigitalTwinSnapshot(
  snapshot: TwinSnapshot | null = DEFAULT_TWIN_SNAPSHOT
): void {
  if (!snapshot) {
    fixtureSnapshotStore = null;
    return;
  }
  fixtureSnapshotStore = {
    ...snapshot,
    figures: snapshot.figures.map((fig) => ({ ...fig })),
    runway: { ...snapshot.runway },
    liabilities: {
      ...snapshot.liabilities,
      items: snapshot.liabilities.items.map((item) => ({ ...item })),
    },
    excludedSources: snapshot.excludedSources.map((src) => ({ ...src })),
  };
}

export function roundMoney(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function formatCurrencyAmount(value: number | string, currency = 'USD'): string {
  const numeric = typeof value === 'number' ? value : Number(value);
  const code = (currency || 'USD').toUpperCase();
  if (!Number.isFinite(numeric)) {
    return `0.00 ${code}`;
  }
  const symbol = code === 'INR' ? '₹' : code === 'EUR' ? '€' : '$';
  const formatted = Math.abs(numeric).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${numeric < 0 ? '-' : ''}${symbol}${formatted} ${code}`;
}

export function formatCompactCurrency(value: number, currency = 'USD'): string {
  const code = (currency || 'USD').toUpperCase();
  const symbol = code === 'INR' ? '₹' : code === 'EUR' ? '€' : '$';
  if (!Number.isFinite(value)) {
    return `${symbol}0`;
  }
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
 * Computes present-value adjustment matching backend S4-LI04:
 * present_value = amount * exp(-annualized_return * month / 12)
 */
export function computePresentValueAdjustment(
  amount: number,
  annualizedReturnDecimal: number,
  month: number
): number {
  return amount * Math.exp((-annualizedReturnDecimal * month) / 12);
}

/**
 * Exact continuous GBM zero-volatility closed-form trajectory:
 * S_t = S_0 * exp(mu * t), t = month / 12
 */
export function computeClosedFormGbmSeries(
  initialValue: number,
  annualizedReturnDecimal: number,
  horizonMonths: number
): number[] {
  const series: number[] = [];
  for (let month = 0; month <= horizonMonths; month += 1) {
    series.push(initialValue * Math.exp((annualizedReturnDecimal * month) / 12));
  }
  return series;
}

export function calculateRunwayEstimate(
  cashBalance: number,
  monthlyExpenses: number,
  lookbackDays = 90,
  asOfDate = '2026-11-28'
): TwinRunway {
  if (!Number.isFinite(cashBalance) || cashBalance < 0) {
    throw new Error('Cash balance must be non-negative.');
  }
  if (!Number.isInteger(lookbackDays) || lookbackDays < 1) {
    throw new Error('Lookback days must be positive.');
  }
  const cleanCash = roundMoney(cashBalance);
  const cleanBurn = Number.isFinite(monthlyExpenses) && monthlyExpenses > 0
    ? roundMoney(monthlyExpenses)
    : 0;
  const hasHistory = cleanBurn > 0;
  const estimatedMonths = hasHistory
    ? (Math.round((cleanCash / cleanBurn) * 10) / 10).toFixed(1)
    : null;

  return {
    cashAmount: cleanCash.toFixed(2),
    cashLabel: 'persistent paper account cash',
    monthlyExpensesEstimate: cleanBurn.toFixed(2),
    monthlyExpensesPeriodDays: lookbackDays,
    estimatedMonths,
    asOfDate,
    status: hasHistory ? 'ESTIMATE' : 'INSUFFICIENT_SPENDING_HISTORY',
  };
}

export function validateWhatIfInput(input: WhatIfScenarioInput): string[] {
  const errors: string[] = [];
  if (!Number.isFinite(input.initialValue) || input.initialValue <= 0) {
    errors.push('Initial value must be a finite number greater than 0.');
  }
  const annualReturnDec = input.expectedReturnPct / 100;
  if (!Number.isFinite(annualReturnDec) || Math.abs(annualReturnDec) > 20) {
    errors.push('Expected annual return must be within supported bounds (-2000% to 2000%).');
  }
  const annualVolDec = input.volatilityPct / 100;
  if (!Number.isFinite(annualVolDec) || annualVolDec < 0 || annualVolDec > 20) {
    errors.push('Annual volatility must be non-negative and at most 2000%.');
  }
  if (
    !Number.isInteger(input.horizonMonths) ||
    input.horizonMonths < 1 ||
    input.horizonMonths > 1200
  ) {
    errors.push('Horizon must be a whole number between 1 and 1200 months.');
  }
  if (
    !Number.isInteger(input.numPaths) ||
    input.numPaths < 1 ||
    input.numPaths > 50_000
  ) {
    errors.push('Simulation paths must be an integer between 1 and 50,000.');
  }
  if (
    Number.isInteger(input.numPaths) &&
    Number.isInteger(input.horizonMonths) &&
    input.numPaths * (input.horizonMonths + 1) > 10_000_000
  ) {
    errors.push('Simulation workload (paths x horizon) exceeds the supported limit.');
  }
  if (!Number.isInteger(input.seed) || input.seed < 0) {
    errors.push('Seed must be a non-negative integer.');
  }
  if (!/^[A-Za-z]{3}$/.test(input.currency.trim())) {
    errors.push('Currency must be a valid 3-letter ISO code (e.g. USD, INR).');
  }
  if (input.events.length > 25) {
    errors.push('You can model at most 25 life events per scenario.');
  }

  let totalPresentValueAdjustment = 0;
  input.events.forEach((evt, idx) => {
    const trimmedLabel = evt.label.trim();
    if (!trimmedLabel || trimmedLabel.length > 80) {
      errors.push(`Life event #${idx + 1} requires a label between 1 and 80 characters.`);
    }
    if (
      !Number.isInteger(evt.month) ||
      evt.month < 1 ||
      (Number.isInteger(input.horizonMonths) && evt.month > input.horizonMonths)
    ) {
      errors.push(
        `Life event "${trimmedLabel || `#${idx + 1}`}" month must be between 1 and horizon (${input.horizonMonths} months).`
      );
    }
    if (!Number.isFinite(evt.amount)) {
      errors.push(`Life event "${trimmedLabel || `#${idx + 1}`}" amount must be finite.`);
    } else if (Number.isFinite(annualReturnDec) && Number.isInteger(evt.month)) {
      const pv = computePresentValueAdjustment(evt.amount, annualReturnDec, evt.month);
      if (!Number.isFinite(pv)) {
        errors.push(`Life event "${trimmedLabel || `#${idx + 1}`}" exceeds numerical bounds.`);
      } else {
        totalPresentValueAdjustment += pv;
      }
    }
  });

  if (
    errors.length === 0 &&
    (!Number.isFinite(input.initialValue + totalPresentValueAdjustment) ||
      input.initialValue + totalPresentValueAdjustment <= 0)
  ) {
    errors.push('Life events reduce the scenario starting value to zero or below.');
  }

  return errors;
}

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

function quantile(sortedValues: number[], pct: number): number {
  if (sortedValues.length === 0) return 0;
  if (sortedValues.length === 1) return sortedValues[0];
  const idx = (pct / 100) * (sortedValues.length - 1);
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sortedValues[lo];
  const w = idx - lo;
  return sortedValues[lo] * (1 - w) + sortedValues[hi] * w;
}

function runSeededGbmBranch(
  initialValue: number,
  annualReturnDec: number,
  annualVolDec: number,
  horizonMonths: number,
  numPaths: number,
  seed: number
): WhatIfBranchSummary {
  const dt = 1 / 12;
  const driftStep = (annualReturnDec - 0.5 * annualVolDec * annualVolDec) * dt;
  const volStep = annualVolDec * Math.sqrt(dt);

  const rng = createSeededRng(seed);
  const paths: number[][] = Array.from({ length: numPaths }, () => {
    const arr = new Array<number>(horizonMonths + 1);
    arr[0] = initialValue;
    return arr;
  });

  if (annualVolDec === 0) {
    const closedForm = computeClosedFormGbmSeries(initialValue, annualReturnDec, horizonMonths);
    for (let p = 0; p < numPaths; p += 1) {
      for (let m = 1; m <= horizonMonths; m += 1) {
        paths[p][m] = closedForm[m];
      }
    }
  } else {
    for (let p = 0; p < numPaths; p += 1) {
      let current = initialValue;
      for (let m = 1; m <= horizonMonths; m += 1) {
        const z = sampleStandardNormal(rng);
        current = current * Math.exp(driftStep + volStep * z);
        paths[p][m] = current;
      }
    }
  }

  const percentileLevels = [
    ['p05', 5],
    ['p10', 10],
    ['p25', 25],
    ['p50', 50],
    ['p75', 75],
    ['p90', 90],
    ['p95', 95],
    ['p99', 99],
  ] as const;

  const trajectories: WhatIfPercentileTrajectory = {
    p05: [],
    p10: [],
    p25: [],
    p50: [],
    p75: [],
    p90: [],
    p95: [],
    p99: [],
  };

  for (let m = 0; m <= horizonMonths; m += 1) {
    const stepValues = paths.map((path) => path[m]).sort((a, b) => a - b);
    percentileLevels.forEach(([key, level]) => {
      trajectories[key].push(quantile(stepValues, level));
    });
  }

  const finalValues = paths.map((path) => path[horizonMonths]).sort((a, b) => a - b);
  const meanFinal =
    annualVolDec === 0
      ? finalValues[0]
      : finalValues.reduce((acc, v) => acc + v, 0) / finalValues.length;
  const medianFinal = quantile(finalValues, 50);
  const lossCount = finalValues.filter((v) => v < initialValue).length;

  const percentiles: Record<string, number> = {};
  percentileLevels.forEach(([key, level]) => {
    percentiles[key] = quantile(finalValues, level);
  });

  return {
    initialValue,
    meanFinalValue: meanFinal,
    medianFinalValue: medianFinal,
    percentiles,
    probabilityOfLoss: lossCount / numPaths,
    percentileTrajectories: trajectories,
  };
}

/**
 * Deterministic client-side replica of backend TwinService.simulate_what_if (S4-LI04).
 */
export function runDeterministicWhatIf(input: WhatIfScenarioInput): WhatIfScenarioResult {
  const errors = validateWhatIfInput(input);
  if (errors.length > 0) {
    throw new Error(errors[0]);
  }

  const annualReturnDec = input.expectedReturnPct / 100;
  const annualVolDec = input.volatilityPct / 100;
  const currency = input.currency.trim().toUpperCase();

  let adjustment = 0;
  const normalizedEvents: NormalizedLifeEvent[] = input.events.map((evt) => {
    const pv = computePresentValueAdjustment(evt.amount, annualReturnDec, evt.month);
    adjustment += pv;
    return {
      label: evt.label.trim(),
      month: evt.month,
      amount: roundMoney(evt.amount),
      currency,
      presentValueAdjustment: roundMoney(pv),
    };
  });

  const scenarioInitial = input.initialValue + adjustment;
  if (!Number.isFinite(scenarioInitial) || scenarioInitial <= 0) {
    throw new Error('Life events reduce the scenario starting value to zero or below.');
  }

  const baseline = runSeededGbmBranch(
    input.initialValue,
    annualReturnDec,
    annualVolDec,
    input.horizonMonths,
    input.numPaths,
    input.seed
  );
  const scenario = runSeededGbmBranch(
    scenarioInitial,
    annualReturnDec,
    annualVolDec,
    input.horizonMonths,
    input.numPaths,
    input.seed
  );

  return {
    status: 'SIMULATED',
    currency,
    seed: input.seed,
    horizonMonths: input.horizonMonths,
    baseline,
    scenario,
    scenarioMinusBaselineMean: scenario.meanFinalValue - baseline.meanFinalValue,
    events: normalizedEvents,
    assumptions: [
      'Monte Carlo paths use the seeded GBM engine with constant return and volatility.',
      'Each future one-time event is represented by a present-value adjustment to initial value.',
      'This approximation does not model event-specific cash-flow timing along each simulated path.',
      'Outputs are hypothetical and do not constitute financial advice or a guarantee.',
    ],
    disclaimer:
      'Educational simulation prototype only. Projections are hypothetical, mathematically modeled estimates and do not constitute financial advice, investment recommendations, or performance guarantees.',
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

function asAmountText(value: unknown, fallback = '0.00'): string {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value.toFixed(2);
  }
  if (typeof value === 'string' && value.trim().length > 0) {
    return value.trim();
  }
  return fallback;
}

function unwrapEnvelope(payload: unknown): { data: unknown; meta: Record<string, unknown> | null } {
  const rec = asRecord(payload);
  if (rec && 'data' in rec) {
    return {
      data: rec.data,
      meta: asRecord(rec.meta),
    };
  }
  return { data: payload, meta: null };
}

function extractApiError(payload: unknown, fallback: string): string {
  const rec = asRecord(payload);
  if (!rec) {
    return fallback;
  }
  const errObj = asRecord(rec.error);
  return asString(errObj?.message) ?? asString(rec.message) ?? asString(rec.detail) ?? fallback;
}

function mapApiSnapshot(rawData: unknown, meta: Record<string, unknown> | null): TwinSnapshot {
  const rec = asRecord(rawData);
  if (!rec) {
    throw new Error('Malformed digital twin snapshot received from server.');
  }

  const rawFigures = Array.isArray(rec.figures) ? rec.figures : [];
  const figures: TwinFigure[] = rawFigures
    .map((item) => {
      const f = asRecord(item);
      if (!f) return null;
      return {
        label: asString(f.label) ?? 'labelled balance',
        source: asString(f.source) ?? 'unknown_source',
        currency: (asString(f.currency) ?? 'USD').toUpperCase(),
        amount: asAmountText(f.amount, '0.00'),
        kind: asString(f.kind) ?? 'assets',
      };
    })
    .filter((f): f is TwinFigure => f !== null);

  const runwayRec = asRecord(rec.runway) ?? {};
  const estMonthsRaw =
    runwayRec.estimated_months !== undefined
      ? runwayRec.estimated_months
      : runwayRec.estimatedMonths;
  const estimatedMonths =
    estMonthsRaw === null || estMonthsRaw === undefined ? null : String(estMonthsRaw);
  const runwayStatusRaw = (
    asString(runwayRec.status) ??
    (estimatedMonths !== null ? 'ESTIMATE' : 'INSUFFICIENT_SPENDING_HISTORY')
  ).toUpperCase();
  const runwayStatus: TwinRunwayStatus =
    runwayStatusRaw === 'ESTIMATE' ? 'ESTIMATE' : 'INSUFFICIENT_SPENDING_HISTORY';

  const liabRec = asRecord(rec.liabilities) ?? {};
  const rawLiabItems = Array.isArray(liabRec.items) ? liabRec.items : [];
  const liabItems: TwinLiabilityItem[] = rawLiabItems
    .map((item) => {
      const li = asRecord(item);
      if (!li) return null;
      return {
        label: asString(li.label) ?? 'Recorded liability',
        amount: asAmountText(li.amount, '0.00'),
        currency: (asString(li.currency) ?? 'USD').toUpperCase(),
      };
    })
    .filter((item): item is TwinLiabilityItem => item !== null);

  const rawExcluded = Array.isArray(rec.excluded_sources)
    ? rec.excluded_sources
    : Array.isArray(rec.excludedSources)
      ? rec.excludedSources
      : [];
  const excludedSources: TwinExcludedSource[] = rawExcluded
    .map((item) => {
      const ex = asRecord(item);
      if (!ex) return null;
      return {
        source: asString(ex.source) ?? 'excluded_source',
        reason: asString(ex.reason) ?? 'Excluded from owner-scoped snapshot.',
      };
    })
    .filter((ex): ex is TwinExcludedSource => ex !== null);

  const reportedAmountRaw =
    liabRec.reported_amount !== undefined ? liabRec.reported_amount : liabRec.reportedAmount;

  return {
    asOfDate:
      asString(rec.as_of_date) ??
      asString(rec.asOfDate) ??
      DEFAULT_TWIN_SNAPSHOT.asOfDate,
    figures,
    combinedNetWorth:
      rec.combined_net_worth === null || rec.combined_net_worth === undefined
        ? null
        : String(rec.combined_net_worth),
    combinedNetWorthNote:
      asString(rec.combined_net_worth_note) ??
      asString(rec.combinedNetWorthNote) ??
      DEFAULT_TWIN_SNAPSHOT.combinedNetWorthNote,
    runway: {
      cashAmount: asAmountText(runwayRec.cash_amount ?? runwayRec.cashAmount, '0.00'),
      cashLabel:
        asString(runwayRec.cash_label) ??
        asString(runwayRec.cashLabel) ??
        'persistent paper account cash',
      monthlyExpensesEstimate: asAmountText(
        runwayRec.monthly_expenses_estimate ?? runwayRec.monthlyExpensesEstimate,
        '0.00'
      ),
      monthlyExpensesPeriodDays:
        asNumber(runwayRec.monthly_expenses_period_days) ??
        asNumber(runwayRec.monthlyExpensesPeriodDays) ??
        90,
      estimatedMonths,
      asOfDate:
        asString(runwayRec.as_of_date) ??
        asString(runwayRec.asOfDate) ??
        asString(rec.as_of_date) ??
        DEFAULT_TWIN_SNAPSHOT.asOfDate,
      status: runwayStatus,
    },
    liabilities: {
      reportedAmount:
        reportedAmountRaw === null || reportedAmountRaw === undefined
          ? null
          : String(reportedAmountRaw),
      currency: asString(liabRec.currency) ?? null,
      items: liabItems,
      complete: Boolean(liabRec.complete),
      note:
        asString(liabRec.note) ??
        'Liability records are not available in the current data model.',
    },
    excludedSources,
    dataStatus: asString(meta?.dataStatus) ?? 'CACHED',
  };
}

function mapBranchSummary(rawBranch: unknown, fallbackLength: number): WhatIfBranchSummary {
  const rec = asRecord(rawBranch);
  if (!rec) {
    throw new Error('Malformed what-if simulation branch from server.');
  }
  const rawPct = asRecord(rec.percentiles) ?? {};
  const percentiles: Record<string, number> = {};
  Object.entries(rawPct).forEach(([k, v]) => {
    const num = asNumber(v);
    if (num !== undefined) {
      percentiles[k] = num;
    }
  });

  const rawTraj =
    asRecord(rec.percentile_trajectories) ?? asRecord(rec.percentileTrajectories) ?? {};
  const mapSeries = (key: string, fallbackVal: number): number[] => {
    const arr = rawTraj[key];
    if (Array.isArray(arr) && arr.length > 0) {
      return arr.map((v) => asNumber(v) ?? fallbackVal);
    }
    return Array.from({ length: fallbackLength }, () => fallbackVal);
  };

  const initialVal = asNumber(rec.initial_value) ?? asNumber(rec.initialValue) ?? 0;
  const medianVal = asNumber(rec.median_final_value) ?? asNumber(rec.medianFinalValue) ?? initialVal;

  return {
    initialValue: initialVal,
    meanFinalValue: asNumber(rec.mean_final_value) ?? asNumber(rec.meanFinalValue) ?? medianVal,
    medianFinalValue: medianVal,
    percentiles,
    probabilityOfLoss:
      asNumber(rec.probability_of_loss) ?? asNumber(rec.probabilityOfLoss) ?? 0,
    percentileTrajectories: {
      p05: mapSeries('p05', percentiles.p05 ?? medianVal),
      p10: mapSeries('p10', percentiles.p10 ?? medianVal),
      p25: mapSeries('p25', percentiles.p25 ?? medianVal),
      p50: mapSeries('p50', percentiles.p50 ?? medianVal),
      p75: mapSeries('p75', percentiles.p75 ?? medianVal),
      p90: mapSeries('p90', percentiles.p90 ?? medianVal),
      p95: mapSeries('p95', percentiles.p95 ?? medianVal),
      p99: mapSeries('p99', percentiles.p99 ?? medianVal),
    },
  };
}

function mapApiWhatIfResult(rawData: unknown): WhatIfScenarioResult {
  const rec = asRecord(rawData);
  if (!rec) {
    throw new Error('Malformed what-if simulation response from server.');
  }
  const horizonMonths =
    asNumber(rec.horizon_months) ?? asNumber(rec.horizonMonths) ?? 12;
  const fallbackLength = Math.max(2, horizonMonths + 1);
  const baseline = mapBranchSummary(rec.baseline, fallbackLength);
  const scenario = mapBranchSummary(rec.scenario, fallbackLength);

  const rawEvents = Array.isArray(rec.events) ? rec.events : [];
  const events: NormalizedLifeEvent[] = rawEvents
    .map((item) => {
      const ev = asRecord(item);
      if (!ev) return null;
      return {
        label: asString(ev.label) ?? 'Life event',
        month: asNumber(ev.month) ?? 1,
        amount: asNumber(ev.amount) ?? 0,
        currency: (asString(ev.currency) ?? asString(rec.currency) ?? 'USD').toUpperCase(),
        presentValueAdjustment:
          asNumber(ev.present_value_adjustment) ??
          asNumber(ev.presentValueAdjustment) ??
          0,
      };
    })
    .filter((ev): ev is NormalizedLifeEvent => ev !== null);

  const rawAssumptions = Array.isArray(rec.assumptions)
    ? rec.assumptions.filter((a): a is string => typeof a === 'string')
    : [];

  return {
    status: 'SIMULATED',
    currency: (asString(rec.currency) ?? 'USD').toUpperCase(),
    seed: asNumber(rec.seed) ?? 0,
    horizonMonths,
    baseline,
    scenario,
    scenarioMinusBaselineMean:
      asNumber(rec.scenario_minus_baseline_mean) ??
      asNumber(rec.scenarioMinusBaselineMean) ??
      scenario.meanFinalValue - baseline.meanFinalValue,
    events,
    assumptions: rawAssumptions,
    disclaimer:
      asString(rec.disclaimer) ??
      'Educational simulation prototype only. Outputs are hypothetical and do not constitute financial advice.',
  };
}

async function twinApiRequest(
  path: string,
  init: RequestInit = {}
): Promise<{ status: number; ok: boolean; payload: unknown }> {
  const config = getDigitalTwinConfig();
  const fetchFn =
    config.fetchImpl ??
    (typeof globalThis.fetch === 'function' ? globalThis.fetch.bind(globalThis) : undefined);

  if (!fetchFn) {
    throw new Error('Digital Twin API fetch implementation is unavailable.');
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

export const digitalTwinService: DigitalTwinClient = {
  getSnapshot: async (asOfDate?: string, signal?: AbortSignal): Promise<TwinSnapshot> => {
    const config = getDigitalTwinConfig();
    if (config.mode === 'api') {
      const qs =
        asOfDate && asOfDate.trim().length > 0
          ? `?as_of_date=${encodeURIComponent(asOfDate.trim())}`
          : '';
      const { status, ok, payload } = await twinApiRequest(`/api/v1/twin${qs}`, { signal });
      if (status === 401 || status === 403) {
        throw new Error(
          'Authentication required to access your owner-scoped digital twin snapshot.'
        );
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to load digital twin snapshot right now.'));
      }
      const { data, meta } = unwrapEnvelope(payload);
      return mapApiSnapshot(data, meta);
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    if (!fixtureSnapshotStore) {
      return {
        ...DEFAULT_TWIN_SNAPSHOT,
        asOfDate: asOfDate || DEFAULT_TWIN_SNAPSHOT.asOfDate,
        figures: [],
        runway: {
          ...DEFAULT_TWIN_SNAPSHOT.runway,
          cashAmount: '0.00',
          monthlyExpensesEstimate: '0.00',
          estimatedMonths: null,
          asOfDate: asOfDate || DEFAULT_TWIN_SNAPSHOT.asOfDate,
          status: 'INSUFFICIENT_SPENDING_HISTORY',
        },
      };
    }

    return {
      ...fixtureSnapshotStore,
      asOfDate: asOfDate || fixtureSnapshotStore.asOfDate,
      runway: {
        ...fixtureSnapshotStore.runway,
        asOfDate: asOfDate || fixtureSnapshotStore.runway.asOfDate,
      },
    };
  },

  simulateWhatIf: async (input: WhatIfScenarioInput): Promise<WhatIfScenarioResult> => {
    const errors = validateWhatIfInput(input);
    if (errors.length > 0) {
      throw new Error(errors[0]);
    }

    const config = getDigitalTwinConfig();
    if (config.mode === 'api') {
      const { status, ok, payload } = await twinApiRequest('/api/v1/twin/what-if', {
        method: 'POST',
        body: JSON.stringify({
          initial_value: input.initialValue,
          annualized_return: input.expectedReturnPct / 100,
          annualized_volatility: input.volatilityPct / 100,
          horizon_months: input.horizonMonths,
          num_paths: input.numPaths,
          seed: input.seed,
          currency: input.currency.trim().toUpperCase(),
          events: input.events.map((evt) => ({
            label: evt.label.trim(),
            month: evt.month,
            amount: evt.amount,
          })),
        }),
      });
      if (status === 401 || status === 403) {
        throw new Error('Authentication required to run what-if life-event simulations.');
      }
      if (!ok) {
        throw new Error(extractApiError(payload, 'Unable to run what-if simulation right now.'));
      }
      const { data } = unwrapEnvelope(payload);
      return mapApiWhatIfResult(data);
    }

    await new Promise((resolve) => setTimeout(resolve, 40));
    return runDeterministicWhatIf(input);
  },
};

interface WhatIfChartProps {
  result: WhatIfScenarioResult;
  selectedMonth: number;
  onSelectMonth: (month: number) => void;
}

const WhatIfComparisonChart: React.FC<WhatIfChartProps> = ({
  result,
  selectedMonth,
  onSelectMonth,
}) => {
  const width = 680;
  const height = 270;
  const padLeft = 68;
  const padRight = 20;
  const padTop = 20;
  const padBottom = 38;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const totalMonths = result.horizonMonths;
  const baseP50 = result.baseline.percentileTrajectories.p50;
  const scenP10 = result.scenario.percentileTrajectories.p10;
  const scenP25 = result.scenario.percentileTrajectories.p25;
  const scenP50 = result.scenario.percentileTrajectories.p50;
  const scenP75 = result.scenario.percentileTrajectories.p75;
  const scenP90 = result.scenario.percentileTrajectories.p90;

  const allValues = [...baseP50, ...scenP10, ...scenP90, 0];
  const maxVal = Math.max(...allValues, 100);
  const yMax = maxVal * 1.08;

  const xForMonth = (month: number) =>
    totalMonths <= 0 ? padLeft : padLeft + (month / totalMonths) * plotW;
  const yForVal = (val: number) => padTop + plotH - (Math.max(0, val) / yMax) * plotH;

  const linePoints = (series: number[]) =>
    series.map((val, idx) => `${xForMonth(idx).toFixed(1)},${yForVal(val).toFixed(1)}`).join(' ');

  const bandPoints = (lower: number[], upper: number[]) => {
    const top = upper.map((val, idx) => `${xForMonth(idx).toFixed(1)},${yForVal(val).toFixed(1)}`);
    const bottom = [...lower]
      .reverse()
      .map(
        (val, idx) =>
          `${xForMonth(lower.length - 1 - idx).toFixed(1)},${yForVal(val).toFixed(1)}`
      );
    return [...top, ...bottom].join(' ');
  };

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => yMax * f);
  const step = totalMonths <= 12 ? 3 : Math.max(1, Math.ceil(totalMonths / 6));
  const xTicks: number[] = [];
  for (let m = 0; m <= totalMonths; m += step) {
    xTicks.push(m);
  }
  if (xTicks[xTicks.length - 1] !== totalMonths) {
    xTicks.push(totalMonths);
  }

  const safeMonth = Math.max(0, Math.min(totalMonths, selectedMonth));
  const baseVal = baseP50[safeMonth] ?? result.baseline.medianFinalValue;
  const scenLow = scenP10[safeMonth] ?? result.scenario.percentiles.p10 ?? 0;
  const scenMed = scenP50[safeMonth] ?? result.scenario.medianFinalValue;
  const scenHigh = scenP90[safeMonth] ?? result.scenario.percentiles.p90 ?? 0;

  return (
    <div data-testid="whatif-comparison-chart">
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '14px',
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
              style={{ width: '14px', height: '3px', background: '#10b981', borderRadius: '2px' }}
            />
            Scenario p50 (With Events)
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span style={{ width: '14px', height: '2px', borderTop: '2px dashed #6366f1' }} />
            Baseline p50 (No Events)
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: '14px',
                height: '10px',
                background: 'rgba(16, 185, 129, 0.2)',
                borderRadius: '2px',
              }}
            />
            Scenario p10–p90 Band
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span style={{ width: '14px', height: '2px', borderTop: '2px dashed #f59e0b' }} />
            Life Events
          </span>
        </div>
        <span>Scrub month to compare baseline vs event scenario</span>
      </div>

      <div style={{ width: '100%', overflowX: 'auto' }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`What-if trajectory comparison over ${totalMonths} months`}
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
                  {formatCompactCurrency(tick, result.currency)}
                </text>
              </g>
            );
          })}

          {xTicks.map((m) => (
            <text
              key={m}
              x={xForMonth(m)}
              y={height - 14}
              textAnchor="middle"
              fill="#94a3b8"
              fontSize="11"
            >
              M{m}
            </text>
          ))}

          <polygon
            data-testid="whatif-band-p10-p90"
            points={bandPoints(scenP10, scenP90)}
            fill="rgba(16, 185, 129, 0.14)"
          />
          <polygon
            data-testid="whatif-band-p25-p75"
            points={bandPoints(scenP25, scenP75)}
            fill="rgba(16, 185, 129, 0.24)"
          />
          <polyline
            data-testid="whatif-baseline-p50"
            fill="none"
            stroke="#6366f1"
            strokeWidth="2.2"
            strokeDasharray="5 4"
            points={linePoints(baseP50)}
          />
          <polyline
            data-testid="whatif-scenario-p50"
            fill="none"
            stroke="#10b981"
            strokeWidth="3"
            points={linePoints(scenP50)}
          />

          {result.events.map((evt, idx) => (
            <line
              key={`${evt.label}-${evt.month}-${idx}`}
              data-testid="life-event-marker"
              x1={xForMonth(evt.month)}
              y1={padTop}
              x2={xForMonth(evt.month)}
              y2={padTop + plotH}
              stroke="#f59e0b"
              strokeWidth="1.5"
              strokeDasharray="4 4"
            />
          ))}

          <line
            x1={xForMonth(safeMonth)}
            y1={padTop}
            x2={xForMonth(safeMonth)}
            y2={padTop + plotH}
            stroke="rgba(248, 250, 252, 0.4)"
            strokeDasharray="3 3"
          />
          <circle
            cx={xForMonth(safeMonth)}
            cy={yForVal(scenMed)}
            r={5}
            fill="#10b981"
            stroke="#0b0f19"
            strokeWidth="1.5"
          />
          <circle
            cx={xForMonth(safeMonth)}
            cy={yForVal(baseVal)}
            r={4.5}
            fill="#6366f1"
            stroke="#0b0f19"
            strokeWidth="1.5"
          />
        </svg>
      </div>

      <div
        data-testid="whatif-month-inspector"
        style={{
          marginTop: '12px',
          padding: '14px',
          borderRadius: '10px',
          background: 'rgba(255,255,255,0.03)',
          border: '1px solid var(--border-glass)',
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
            htmlFor="twin-month-scrubber"
            style={{ fontSize: '0.85rem', fontWeight: 600, color: '#ffffff' }}
          >
            Inspect Month {safeMonth} of {totalMonths}
          </label>
          <input
            id="twin-month-scrubber"
            type="range"
            min={0}
            max={totalMonths}
            value={safeMonth}
            onChange={(e) => onSelectMonth(Number(e.target.value))}
            style={{ width: '220px', accentColor: '#10b981' }}
          />
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
            gap: '10px',
            fontSize: '0.8rem',
          }}
        >
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>Baseline p50</span>
            <strong style={{ color: '#a5b4fc' }}>
              {formatCurrencyAmount(baseVal, result.currency)}
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>Scenario p50</span>
            <strong style={{ color: '#10b981' }}>
              {formatCurrencyAmount(scenMed, result.currency)}
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>Scenario p10–p90</span>
            <strong style={{ color: '#f8fafc' }}>
              {formatCompactCurrency(scenLow, result.currency)} –{' '}
              {formatCompactCurrency(scenHigh, result.currency)}
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--text-muted)', display: 'block' }}>Delta (p50)</span>
            <strong style={{ color: scenMed - baseVal >= 0 ? '#10b981' : '#f59e0b' }}>
              {scenMed - baseVal >= 0 ? '+' : ''}
              {formatCurrencyAmount(scenMed - baseVal, result.currency)}
            </strong>
          </div>
        </div>
      </div>
    </div>
  );
};

export interface DigitalTwinPageProps {
  client?: DigitalTwinClient;
  initialWhatIfInput?: Partial<WhatIfScenarioInput>;
}

export const DigitalTwinPage: React.FC<DigitalTwinPageProps> = ({
  client = digitalTwinService,
  initialWhatIfInput,
}) => {
  const [snapshot, setSnapshot] = useState<TwinSnapshot | null>(null);
  const [asOfDate, setAsOfDate] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [whatIfInput, setWhatIfInput] = useState<WhatIfScenarioInput>({
    ...DEFAULT_WHAT_IF_INPUT,
    ...initialWhatIfInput,
    events: initialWhatIfInput?.events
      ? initialWhatIfInput.events.map((evt) => ({ ...evt }))
      : DEFAULT_WHAT_IF_INPUT.events.map((evt) => ({ ...evt })),
  });
  const [newEventLabel, setNewEventLabel] = useState<string>('');
  const [newEventMonth, setNewEventMonth] = useState<string>('18');
  const [newEventAmount, setNewEventAmount] = useState<string>('-2500');
  const [whatIfResult, setWhatIfResult] = useState<WhatIfScenarioResult | null>(null);
  const [simulating, setSimulating] = useState<boolean>(false);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [whatIfError, setWhatIfError] = useState<string | null>(null);
  const [selectedMonth, setSelectedMonth] = useState<number>(
    initialWhatIfInput?.horizonMonths ?? DEFAULT_WHAT_IF_INPUT.horizonMonths
  );
  const [showTable, setShowTable] = useState<boolean>(false);
  const snapshotRequestIdRef = useRef(0);
  const snapshotAbortControllerRef = useRef<AbortController | null>(null);

  const config = getDigitalTwinConfig();

  const loadSnapshot = useCallback(
    async (overrideDate?: string) => {
      const requestId = ++snapshotRequestIdRef.current;
      snapshotAbortControllerRef.current?.abort();
      const controller =
        typeof AbortController === 'function' ? new AbortController() : null;
      snapshotAbortControllerRef.current = controller;
      setLoading(true);
      setError(null);
      try {
        const loaded = await client.getSnapshot(overrideDate, controller?.signal);
        if (requestId !== snapshotRequestIdRef.current) {
          return;
        }
        setSnapshot(loaded);

        if (config.mode === 'fixture' && loaded.figures.length > 0) {
          const initialResult = runDeterministicWhatIf({
            ...DEFAULT_WHAT_IF_INPUT,
            ...initialWhatIfInput,
            events: initialWhatIfInput?.events
              ? initialWhatIfInput.events.map((evt) => ({ ...evt }))
              : DEFAULT_WHAT_IF_INPUT.events.map((evt) => ({ ...evt })),
          });
          setWhatIfResult((prev) => prev ?? initialResult);
        }
      } catch (err) {
        if (requestId !== snapshotRequestIdRef.current) {
          return;
        }
        setError(
          err instanceof Error ? err.message : 'Unable to load digital twin snapshot right now.'
        );
        setSnapshot(null);
      } finally {
        if (requestId === snapshotRequestIdRef.current) {
          setLoading(false);
        }
      }
    },
    [client, config.mode, initialWhatIfInput]
  );

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  const handleRefreshSnapshot = (e: React.FormEvent) => {
    e.preventDefault();
    void loadSnapshot(asOfDate.trim() || undefined);
  };

  const handleSeedFromFigure = (figure: TwinFigure) => {
    const parsed = Number(figure.amount);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      return;
    }
    setWhatIfInput((prev) => ({
      ...prev,
      initialValue: parsed,
      currency: figure.currency.toUpperCase(),
    }));
    setValidationErrors([]);
  };

  const handleAddLifeEvent = () => {
    const trimmed = newEventLabel.trim();
    const monthVal = Number(newEventMonth);
    const amountVal = Number(newEventAmount);
    const draftErrors: string[] = [];

    if (!trimmed || trimmed.length > 80) {
      draftErrors.push('Enter a life event label between 1 and 80 characters.');
    }
    if (!Number.isInteger(monthVal) || monthVal < 1 || monthVal > whatIfInput.horizonMonths) {
      draftErrors.push(`Event month must be between 1 and ${whatIfInput.horizonMonths}.`);
    }
    if (!Number.isFinite(amountVal) || amountVal === 0) {
      draftErrors.push('Event cash flow amount must be a non-zero number.');
    }
    if (draftErrors.length > 0) {
      setValidationErrors(draftErrors);
      return;
    }

    setValidationErrors([]);
    setWhatIfInput((prev) => ({
      ...prev,
      events: [
        ...prev.events,
        {
          id: `evt_${Date.now()}_${prev.events.length + 1}`,
          label: trimmed,
          month: monthVal,
          amount: amountVal,
        },
      ],
    }));
    setNewEventLabel('');
  };

  const handleRemoveLifeEvent = (id: string) => {
    setWhatIfInput((prev) => ({
      ...prev,
      events: prev.events.filter((evt) => evt.id !== id),
    }));
  };

  const handleSimulateWhatIf = async (e: React.FormEvent) => {
    e.preventDefault();
    const errors = validateWhatIfInput(whatIfInput);
    if (errors.length > 0) {
      setValidationErrors(errors);
      return;
    }

    setValidationErrors([]);
    setWhatIfError(null);
    setSimulating(true);
    try {
      const result = await client.simulateWhatIf(whatIfInput);
      setWhatIfResult(result);
      setSelectedMonth(result.horizonMonths);
    } catch (err) {
      setWhatIfError(
        err instanceof Error ? err.message : 'Unable to simulate what-if scenario right now.'
      );
    } finally {
      setSimulating(false);
    }
  };

  const updateNumericField = (
    field: 'initialValue' | 'expectedReturnPct' | 'volatilityPct' | 'horizonMonths' | 'numPaths' | 'seed',
    rawValue: string
  ) => {
    const parsed = rawValue.trim() === '' ? NaN : Number(rawValue);
    setWhatIfInput((prev) => ({ ...prev, [field]: parsed }));
  };

  const comparisonRows = useMemo(() => {
    if (!whatIfResult) return [];
    const totalMonths = whatIfResult.horizonMonths;
    const step = totalMonths <= 12 ? 1 : Math.max(1, Math.ceil(totalMonths / 12));
    const indices: number[] = [];
    for (let m = 0; m <= totalMonths; m += step) {
      indices.push(m);
    }
    if (indices[indices.length - 1] !== totalMonths) {
      indices.push(totalMonths);
    }
    return indices.map((month) => {
      const baselineP50 = whatIfResult.baseline.percentileTrajectories.p50[month] ?? 0;
      const scenarioP10 = whatIfResult.scenario.percentileTrajectories.p10[month] ?? 0;
      const scenarioP50 = whatIfResult.scenario.percentileTrajectories.p50[month] ?? 0;
      const scenarioP90 = whatIfResult.scenario.percentileTrajectories.p90[month] ?? 0;
      return {
        month,
        baselineP50,
        scenarioP10,
        scenarioP50,
        scenarioP90,
        deltaP50: scenarioP50 - baselineP50,
      };
    });
  }, [whatIfResult]);

  const isEmptySnapshot = Boolean(snapshot && snapshot.figures.length === 0);

  return (
    <div>
      {/* Header & SIMULATED Badge */}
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
            Digital Twin &amp; What-If Simulator
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            Source-labelled asset snapshot, spending-based cash runway, liabilities status, and seeded life-event scenarios
          </p>
        </div>
        <span
          data-testid="twin-simulated-badge"
          className="badge badge-warning"
          style={{ fontSize: '0.75rem' }}
        >
          SIMULATED · {config.mode === 'api' ? 'Live API' : 'Deterministic Fixture Engine'}
        </span>
      </div>

      {/* Prominent SIMULATED Banner (Required Acceptance Criterion) */}
      <div
        data-testid="twin-simulated-banner"
        role="region"
        aria-label="Simulated workspace notice"
        style={{
          marginBottom: '20px',
          padding: '14px 16px',
          borderRadius: '10px',
          background: 'rgba(245, 158, 11, 0.12)',
          border: '1px solid rgba(245, 158, 11, 0.45)',
          color: '#fef3c7',
          fontSize: '0.84rem',
          display: 'flex',
          alignItems: 'flex-start',
          gap: '10px',
        }}
      >
        <ShieldAlert size={18} color="#f59e0b" style={{ flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong>SIMULATED WORKSPACE:</strong> Paper account equity, cash runway estimates, and what-if life-event projections are hypothetical simulations only (<code>SIMULATED</code>). Manual holdings, simulated paper holdings, and cash balances are always displayed with separate source labels and are never combined into an unlabelled total.
        </div>
      </div>

      {/* Loading State */}
      {loading && (
        <div
          className="glass-card"
          data-testid="twin-loading"
          style={{ padding: '32px', textAlign: 'center', marginBottom: '24px' }}
        >
          <p style={{ color: '#ffffff', fontWeight: 600 }}>
            Loading owner-scoped digital twin snapshot…
          </p>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.84rem', marginTop: '6px' }}>
            Retrieving separate manual portfolio, simulated paper account, and spending runway metrics.
          </p>
        </div>
      )}

      {/* Snapshot Error State */}
      {!loading && error && (
        <div
          data-testid="twin-error"
          role="alert"
          style={{
            padding: '16px',
            borderRadius: '10px',
            background: 'rgba(239, 68, 68, 0.12)',
            border: '1px solid rgba(239, 68, 68, 0.4)',
            color: '#fecaca',
            marginBottom: '24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle size={18} />
            <span>{error}</span>
          </div>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void loadSnapshot(asOfDate.trim() || undefined)}
            style={{ fontSize: '0.8rem', padding: '6px 12px' }}
          >
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      {/* Empty Snapshot State */}
      {!loading && !error && isEmptySnapshot && (
        <div
          className="glass-card"
          data-testid="twin-empty"
          style={{ padding: '28px', marginBottom: '24px', textAlign: 'center' }}
        >
          <h3 style={{ color: '#ffffff', marginBottom: '8px' }}>
            No Labelled Asset Figures Recorded Yet
          </h3>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.88rem', marginBottom: '16px' }}>
            Add manual portfolio holdings or place simulated paper trades to populate source-labelled digital twin figures. You can still run hypothetical what-if life-event scenarios below.
          </p>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void loadSnapshot(asOfDate.trim() || undefined)}
          >
            <RefreshCw size={14} /> Refresh Snapshot
          </button>
        </div>
      )}

      {/* Labelled Financial Snapshot Section */}
      {!loading && !error && snapshot && (
        <section
          data-testid="twin-snapshot-section"
          style={{ marginBottom: '24px', display: 'flex', flexDirection: 'column', gap: '18px' }}
        >
          {/* As-of Date Filter + Refresh */}
          <div
            className="glass-card"
            style={{
              padding: '16px 20px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <Calendar size={16} color="#10b981" />
              <span style={{ fontSize: '0.88rem', color: '#ffffff', fontWeight: 600 }}>
                Snapshot As Of: {snapshot.asOfDate}
              </span>
              <span className="badge badge-info">{snapshot.dataStatus}</span>
            </div>
            <form
              onSubmit={handleRefreshSnapshot}
              style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}
            >
              <label
                htmlFor="twin-as-of-date"
                style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}
              >
                Reference Date
              </label>
              <input
                id="twin-as-of-date"
                type="date"
                value={asOfDate}
                onChange={(e) => setAsOfDate(e.target.value)}
                style={{
                  padding: '6px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                  fontSize: '0.82rem',
                }}
              />
              <button
                type="submit"
                data-testid="refresh-twin-btn"
                className="btn-secondary"
                style={{ fontSize: '0.8rem', padding: '7px 12px' }}
              >
                <RefreshCw size={14} /> Refresh
              </button>
            </form>
          </div>

          {/* Source-Labelled Figures Grid (Never Summed Unlabelled) */}
          {snapshot.figures.length > 0 && (
            <div
              data-testid="twin-figures-list"
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                gap: '16px',
              }}
            >
              {snapshot.figures.map((fig, idx) => {
                const isSimulated = fig.kind === 'simulated_assets';
                return (
                  <article
                    key={`${fig.source}-${fig.currency}-${idx}`}
                    data-testid={`twin-figure-${fig.source}-${fig.currency}`}
                    className="glass-card"
                    style={{
                      padding: '18px',
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                      gap: '10px',
                    }}
                  >
                    <div>
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: '8px',
                          marginBottom: '8px',
                        }}
                      >
                        <span
                          className={`badge ${isSimulated ? 'badge-warning' : 'badge-success'}`}
                        >
                          {isSimulated ? 'SIMULATED ASSETS' : 'MANUAL ASSETS'}
                        </span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                          source: <code>{fig.source}</code>
                        </span>
                      </div>
                      <h3 style={{ fontSize: '0.92rem', color: '#cbd5e1', fontWeight: 500 }}>
                        {fig.label}
                      </h3>
                      <div
                        style={{
                          fontSize: '1.45rem',
                          fontWeight: 700,
                          color: '#ffffff',
                          marginTop: '6px',
                        }}
                      >
                        {formatCurrencyAmount(fig.amount, fig.currency)}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => handleSeedFromFigure(fig)}
                      style={{ fontSize: '0.76rem', padding: '6px 10px', alignSelf: 'flex-start' }}
                    >
                      Use as What-If Starting Capital
                    </button>
                  </article>
                );
              })}
            </div>
          )}

          {/* Uncombined Net Worth Honesty Card */}
          <div
            data-testid="twin-uncombined-notice"
            className="glass-card"
            style={{
              padding: '14px 18px',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '10px',
              fontSize: '0.82rem',
              color: '#cbd5e1',
            }}
          >
            <Info size={16} color="#06b6d4" style={{ flexShrink: 0, marginTop: '2px' }} />
            <div>
              <strong style={{ color: '#ffffff' }}>
                Combined Net Worth:{' '}
                {snapshot.combinedNetWorth === null ? 'Not calculated' : snapshot.combinedNetWorth}
              </strong>{' '}
              — {snapshot.combinedNetWorthNote}
            </div>
          </div>

          {/* Runway, Liabilities & Excluded Sources */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
              gap: '16px',
            }}
          >
            {/* Cash Runway Card */}
            <article className="glass-card" style={{ padding: '20px' }} data-testid="twin-runway-card">
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: '10px',
                }}
              >
                <h3
                  style={{
                    fontSize: '1rem',
                    color: '#ffffff',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                  }}
                >
                  <Clock size={17} color="#06b6d4" /> Cash Runway
                </h3>
                <span
                  className={`badge ${
                    snapshot.runway.status === 'ESTIMATE' ? 'badge-info' : 'badge-warning'
                  }`}
                >
                  {snapshot.runway.status}
                </span>
              </div>
              <div style={{ fontSize: '1.35rem', fontWeight: 700, color: '#ffffff', marginBottom: '8px' }}>
                {snapshot.runway.estimatedMonths !== null
                  ? `${snapshot.runway.estimatedMonths} months`
                  : 'Insufficient spending history'}
              </div>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'grid', gap: '4px' }}>
                <span>
                  Cash Basis ({snapshot.runway.cashLabel}):{' '}
                  <strong style={{ color: '#f8fafc' }}>
                    {formatCurrencyAmount(snapshot.runway.cashAmount, 'USD')}
                  </strong>
                </span>
                <span>
                  Monthly Burn ({snapshot.runway.monthlyExpensesPeriodDays}-day lookback):{' '}
                  <strong style={{ color: '#f8fafc' }}>
                    {formatCurrencyAmount(snapshot.runway.monthlyExpensesEstimate, 'USD')}
                  </strong>
                </span>
              </div>
            </article>

            {/* Liabilities Card */}
            <article className="glass-card" style={{ padding: '20px' }} data-testid="twin-liabilities-card">
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: '10px',
                }}
              >
                <h3
                  style={{
                    fontSize: '1rem',
                    color: '#ffffff',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                  }}
                >
                  <Wallet size={17} color="#f59e0b" /> Liabilities
                </h3>
                <span
                  className={`badge ${
                    snapshot.liabilities.complete ? 'badge-success' : 'badge-warning'
                  }`}
                >
                  {snapshot.liabilities.complete ? 'COMPLETE' : 'INCOMPLETE'}
                </span>
              </div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: '#ffffff', marginBottom: '8px' }}>
                {snapshot.liabilities.reportedAmount !== null
                  ? formatCurrencyAmount(
                      snapshot.liabilities.reportedAmount,
                      snapshot.liabilities.currency ?? 'USD'
                    )
                  : 'Not recorded'}
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                {snapshot.liabilities.note}
              </p>
              {snapshot.liabilities.items.length > 0 && (
                <ul style={{ marginTop: '8px', paddingLeft: '16px', fontSize: '0.78rem', color: '#cbd5e1' }}>
                  {snapshot.liabilities.items.map((item, idx) => (
                    <li key={idx}>
                      {item.label}: {formatCurrencyAmount(item.amount, item.currency)}
                    </li>
                  ))}
                </ul>
              )}
            </article>

            {/* Excluded Sources Card */}
            <article className="glass-card" style={{ padding: '20px' }} data-testid="twin-excluded-sources">
              <h3
                style={{
                  fontSize: '1rem',
                  color: '#ffffff',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  marginBottom: '10px',
                }}
              >
                <Layers size={17} color="#6366f1" /> Excluded Sources
              </h3>
              {snapshot.excludedSources.length > 0 ? (
                <ul style={{ listStyle: 'none', display: 'grid', gap: '8px', fontSize: '0.8rem' }}>
                  {snapshot.excludedSources.map((src, idx) => (
                    <li
                      key={`${src.source}-${idx}`}
                      style={{
                        padding: '8px 10px',
                        borderRadius: '8px',
                        background: 'rgba(255,255,255,0.03)',
                        border: '1px solid var(--border-glass)',
                      }}
                    >
                      <strong style={{ color: '#ffffff' }}>
                        <code>{src.source}</code>
                      </strong>
                      <p style={{ color: 'var(--text-secondary)', marginTop: '2px' }}>{src.reason}</p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                  No excluded data sources reported.
                </p>
              )}
            </article>
          </div>
        </section>
      )}

      {/* What-If & Life Events Section */}
      <div
        data-testid="whatif-simulator-section"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '24px',
          alignItems: 'start',
        }}
      >
        {/* Left: What-If Controls & Life Events Builder */}
        <form
          onSubmit={handleSimulateWhatIf}
          className="glass-card"
          style={{ padding: '24px', display: 'flex', flexDirection: 'column', gap: '16px' }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <h3
              style={{
                fontSize: '1.08rem',
                color: '#ffffff',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <Sliders size={18} color="#10b981" /> What-If &amp; Life Events
            </h3>
            <span className="badge badge-warning">SIMULATED</span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <div>
              <label
                htmlFor="twin-initial-value"
                style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Starting Value
              </label>
              <input
                id="twin-initial-value"
                type="number"
                min={1}
                step="any"
                disabled={simulating}
                value={Number.isFinite(whatIfInput.initialValue) ? whatIfInput.initialValue : ''}
                onChange={(e) => updateNumericField('initialValue', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 11px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="twin-currency"
                style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Currency
              </label>
              <select
                id="twin-currency"
                value={whatIfInput.currency}
                disabled={simulating}
                onChange={(e) => setWhatIfInput((prev) => ({ ...prev, currency: e.target.value }))}
                style={{
                  width: '100%',
                  padding: '9px 11px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: '#0f172a',
                  color: '#ffffff',
                }}
              >
                <option value="USD">USD ($)</option>
                <option value="INR">INR (₹)</option>
                <option value="EUR">EUR (€)</option>
              </select>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <div>
              <label
                htmlFor="twin-expected-return"
                style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Expected Return (% p.a.)
              </label>
              <input
                id="twin-expected-return"
                type="number"
                step="0.5"
                disabled={simulating}
                value={
                  Number.isFinite(whatIfInput.expectedReturnPct)
                    ? whatIfInput.expectedReturnPct
                    : ''
                }
                onChange={(e) => updateNumericField('expectedReturnPct', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 11px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="twin-volatility"
                style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Volatility (% p.a.)
              </label>
              <input
                id="twin-volatility"
                type="number"
                min={0}
                step="0.5"
                disabled={simulating}
                value={Number.isFinite(whatIfInput.volatilityPct) ? whatIfInput.volatilityPct : ''}
                onChange={(e) => updateNumericField('volatilityPct', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 11px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
            <div>
              <label
                htmlFor="twin-horizon-months"
                style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Horizon (Months)
              </label>
              <input
                id="twin-horizon-months"
                type="number"
                min={1}
                max={1200}
                disabled={simulating}
                value={Number.isFinite(whatIfInput.horizonMonths) ? whatIfInput.horizonMonths : ''}
                onChange={(e) => updateNumericField('horizonMonths', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="twin-num-paths"
                style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Paths
              </label>
              <input
                id="twin-num-paths"
                type="number"
                min={1}
                max={50000}
                disabled={simulating}
                value={Number.isFinite(whatIfInput.numPaths) ? whatIfInput.numPaths : ''}
                onChange={(e) => updateNumericField('numPaths', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="twin-seed"
                style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '6px' }}
              >
                Seed
              </label>
              <input
                id="twin-seed"
                type="number"
                min={0}
                disabled={simulating}
                value={Number.isFinite(whatIfInput.seed) ? whatIfInput.seed : ''}
                onChange={(e) => updateNumericField('seed', e.target.value)}
                style={{
                  width: '100%',
                  padding: '9px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-glass)',
                  background: 'var(--bg-input)',
                  color: '#ffffff',
                }}
              />
            </div>
          </div>

          {/* Life Events Panel */}
          <div
            data-testid="life-events-panel"
            style={{
              padding: '14px',
              borderRadius: '10px',
              background: 'rgba(255,255,255,0.03)',
              border: '1px solid var(--border-glass)',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <strong style={{ fontSize: '0.88rem', color: '#ffffff' }}>
                Future One-Time Life Events ({whatIfInput.events.length}/25)
              </strong>
              <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                + Inflow / - Expense
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 0.7fr 0.9fr', gap: '8px' }}>
              <div>
                <label
                  htmlFor="life-event-label"
                  style={{ display: 'block', fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Event Label
                </label>
                <input
                  id="life-event-label"
                  type="text"
                  placeholder="e.g. Tuition or Bonus"
                  disabled={simulating}
                  value={newEventLabel}
                  onChange={(e) => setNewEventLabel(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '7px 9px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-glass)',
                    background: 'var(--bg-input)',
                    color: '#ffffff',
                    fontSize: '0.82rem',
                  }}
                />
              </div>
              <div>
                <label
                  htmlFor="life-event-month"
                  style={{ display: 'block', fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Month
                </label>
                <input
                  id="life-event-month"
                  type="number"
                  min={1}
                  disabled={simulating}
                  value={newEventMonth}
                  onChange={(e) => setNewEventMonth(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '7px 9px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-glass)',
                    background: 'var(--bg-input)',
                    color: '#ffffff',
                    fontSize: '0.82rem',
                  }}
                />
              </div>
              <div>
                <label
                  htmlFor="life-event-amount"
                  style={{ display: 'block', fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '4px' }}
                >
                  Amount
                </label>
                <input
                  id="life-event-amount"
                  type="number"
                  step="any"
                  disabled={simulating}
                  value={newEventAmount}
                  onChange={(e) => setNewEventAmount(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '7px 9px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-glass)',
                    background: 'var(--bg-input)',
                    color: '#ffffff',
                    fontSize: '0.82rem',
                  }}
                />
              </div>
            </div>

            <button
              type="button"
              data-testid="add-life-event-btn"
              className="btn-secondary"
              onClick={handleAddLifeEvent}
              disabled={simulating}
              style={{ fontSize: '0.8rem', padding: '7px 12px', justifyContent: 'center' }}
            >
              <Plus size={14} /> Add Life Event
            </button>

            {whatIfInput.events.length === 0 ? (
              <p style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                No life events added. Scenario will match baseline.
              </p>
            ) : (
              <ul
                data-testid="life-events-list"
                style={{ listStyle: 'none', display: 'flex', flexDirection: 'column', gap: '6px' }}
              >
                {whatIfInput.events.map((evt) => (
                  <li
                    key={evt.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '8px',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      background: 'rgba(15, 23, 42, 0.7)',
                      border: '1px solid var(--border-glass)',
                      fontSize: '0.8rem',
                    }}
                  >
                    <div>
                      <strong style={{ color: '#ffffff' }}>{evt.label}</strong>
                      <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                        Month {evt.month} ·{' '}
                        <span style={{ color: evt.amount >= 0 ? '#10b981' : '#f59e0b' }}>
                          {evt.amount >= 0 ? '+' : ''}
                          {formatCurrencyAmount(evt.amount, whatIfInput.currency)}
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      aria-label={`Remove ${evt.label}`}
                      onClick={() => handleRemoveLifeEvent(evt.id)}
                      disabled={simulating}
                      style={{ padding: '5px 8px', color: '#fca5a5' }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {validationErrors.length > 0 && (
            <div
              data-testid="whatif-validation-error"
              role="alert"
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.14)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                color: '#fecaca',
                fontSize: '0.82rem',
              }}
            >
              {validationErrors.map((err, idx) => (
                <div key={idx}>{err}</div>
              ))}
            </div>
          )}

          {whatIfError && (
            <div
              data-testid="whatif-error"
              role="alert"
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.14)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                color: '#fecaca',
                fontSize: '0.82rem',
              }}
            >
              {whatIfError}
            </div>
          )}

          <button
            type="submit"
            data-testid="run-whatif-btn"
            className="btn-primary"
            disabled={simulating}
            style={{ justifyContent: 'center' }}
          >
            <Play size={16} />
            {simulating ? 'Running What-If Simulation…' : 'Simulate What-If Scenario'}
          </button>
        </form>

        {/* Right: Baseline vs Scenario Output & Chart */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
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
                  fontSize: '1.08rem',
                  color: '#ffffff',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                }}
              >
                <BarChart3 size={18} color="#06b6d4" /> Baseline vs Life-Event Trajectory
              </h3>
              {whatIfResult && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span className="badge badge-warning" data-testid="whatif-result-status">
                    {whatIfResult.status}
                  </span>
                  <button
                    type="button"
                    data-testid="toggle-whatif-table"
                    className="btn-secondary"
                    onClick={() => setShowTable((prev) => !prev)}
                    style={{ fontSize: '0.76rem', padding: '6px 10px' }}
                  >
                    <TableIcon size={14} /> {showTable ? 'Show Chart' : 'Show Table'}
                  </button>
                </div>
              )}
            </div>

            {!whatIfResult ? (
              <div
                data-testid="whatif-empty"
                style={{
                  padding: '28px',
                  borderRadius: '10px',
                  background: 'rgba(255,255,255,0.02)',
                  border: '1px dashed var(--border-glass)',
                  textAlign: 'center',
                  color: 'var(--text-secondary)',
                  fontSize: '0.86rem',
                }}
              >
                Configure starting capital, return assumptions, and future life events on the left, then click <strong>Simulate What-If Scenario</strong> to compare trajectories.
              </div>
            ) : (
              <>
                {/* Summary KPI Cards */}
                <div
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
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid var(--border-glass)',
                    }}
                  >
                    <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)', display: 'block' }}>
                      Baseline Median (M{whatIfResult.horizonMonths})
                    </span>
                    <strong style={{ fontSize: '1.05rem', color: '#a5b4fc' }}>
                      {formatCurrencyAmount(
                        whatIfResult.baseline.medianFinalValue,
                        whatIfResult.currency
                      )}
                    </strong>
                  </div>

                  <div
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid var(--border-glass)',
                    }}
                  >
                    <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)', display: 'block' }}>
                      Scenario Median (M{whatIfResult.horizonMonths})
                    </span>
                    <strong style={{ fontSize: '1.05rem', color: '#10b981' }}>
                      {formatCurrencyAmount(
                        whatIfResult.scenario.medianFinalValue,
                        whatIfResult.currency
                      )}
                    </strong>
                  </div>

                  <div
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid var(--border-glass)',
                    }}
                  >
                    <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)', display: 'block' }}>
                      Mean Impact (Scenario - Base)
                    </span>
                    <strong
                      data-testid="whatif-mean-impact"
                      style={{
                        fontSize: '1.05rem',
                        color: whatIfResult.scenarioMinusBaselineMean >= 0 ? '#10b981' : '#f59e0b',
                      }}
                    >
                      {whatIfResult.scenarioMinusBaselineMean >= 0 ? '+' : ''}
                      {formatCurrencyAmount(
                        whatIfResult.scenarioMinusBaselineMean,
                        whatIfResult.currency
                      )}
                    </strong>
                  </div>

                  <div
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid var(--border-glass)',
                    }}
                  >
                    <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)', display: 'block' }}>
                      Loss Prob. (Base / Event)
                    </span>
                    <strong style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
                      {(whatIfResult.baseline.probabilityOfLoss * 100).toFixed(1)}% /{' '}
                      {(whatIfResult.scenario.probabilityOfLoss * 100).toFixed(1)}%
                    </strong>
                  </div>
                </div>

                {!showTable ? (
                  <WhatIfComparisonChart
                    result={whatIfResult}
                    selectedMonth={selectedMonth}
                    onSelectMonth={setSelectedMonth}
                  />
                ) : (
                  <div style={{ overflowX: 'auto' }}>
                    <table
                      data-testid="whatif-comparison-table"
                      style={{
                        width: '100%',
                        borderCollapse: 'collapse',
                        fontSize: '0.82rem',
                      }}
                    >
                      <thead>
                        <tr style={{ borderBottom: '1px solid var(--border-glass)', color: '#94a3b8' }}>
                          <th style={{ textAlign: 'left', padding: '8px' }}>Month</th>
                          <th style={{ textAlign: 'right', padding: '8px' }}>Baseline p50</th>
                          <th style={{ textAlign: 'right', padding: '8px' }}>Scenario p10</th>
                          <th style={{ textAlign: 'right', padding: '8px' }}>Scenario p50</th>
                          <th style={{ textAlign: 'right', padding: '8px' }}>Scenario p90</th>
                          <th style={{ textAlign: 'right', padding: '8px' }}>Delta p50</th>
                        </tr>
                      </thead>
                      <tbody>
                        {comparisonRows.map((row) => (
                          <tr
                            key={row.month}
                            style={{ borderBottom: '1px solid rgba(255,255,255,0.04)' }}
                          >
                            <td style={{ padding: '8px', color: '#ffffff', fontWeight: 600 }}>
                              Month {row.month}
                            </td>
                            <td style={{ padding: '8px', textAlign: 'right', color: '#a5b4fc' }}>
                              {formatCurrencyAmount(row.baselineP50, whatIfResult.currency)}
                            </td>
                            <td style={{ padding: '8px', textAlign: 'right', color: '#cbd5e1' }}>
                              {formatCurrencyAmount(row.scenarioP10, whatIfResult.currency)}
                            </td>
                            <td style={{ padding: '8px', textAlign: 'right', color: '#10b981', fontWeight: 600 }}>
                              {formatCurrencyAmount(row.scenarioP50, whatIfResult.currency)}
                            </td>
                            <td style={{ padding: '8px', textAlign: 'right', color: '#cbd5e1' }}>
                              {formatCurrencyAmount(row.scenarioP90, whatIfResult.currency)}
                            </td>
                            <td
                              style={{
                                padding: '8px',
                                textAlign: 'right',
                                color: row.deltaP50 >= 0 ? '#10b981' : '#f59e0b',
                              }}
                            >
                              {row.deltaP50 >= 0 ? '+' : ''}
                              {formatCurrencyAmount(row.deltaP50, whatIfResult.currency)}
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

          {/* Life Events PV Breakdown + Model Assumptions */}
          {whatIfResult && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                gap: '16px',
              }}
            >
              <section
                className="glass-card"
                style={{ padding: '20px' }}
                data-testid="whatif-events-breakdown"
              >
                <h3 style={{ fontSize: '0.98rem', color: '#ffffff', marginBottom: '10px' }}>
                  Present-Value Event Adjustments
                </h3>
                {whatIfResult.events.length === 0 ? (
                  <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                    No life events applied to this simulation.
                  </p>
                ) : (
                  <ul style={{ listStyle: 'none', display: 'grid', gap: '8px', fontSize: '0.8rem' }}>
                    {whatIfResult.events.map((evt, idx) => (
                      <li
                        key={`${evt.label}-${idx}`}
                        style={{
                          padding: '8px 10px',
                          borderRadius: '8px',
                          background: 'rgba(255,255,255,0.03)',
                          border: '1px solid var(--border-glass)',
                          display: 'flex',
                          justifyContent: 'space-between',
                          gap: '8px',
                        }}
                      >
                        <div>
                          <strong style={{ color: '#ffffff' }}>{evt.label}</strong>
                          <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                            Month {evt.month} · Face value{' '}
                            {formatCurrencyAmount(evt.amount, evt.currency)}
                          </div>
                        </div>
                        <div style={{ textAlign: 'right' }}>
                          <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', display: 'block' }}>
                            PV Impact
                          </span>
                          <strong
                            style={{
                              color: evt.presentValueAdjustment >= 0 ? '#10b981' : '#f59e0b',
                            }}
                          >
                            {evt.presentValueAdjustment >= 0 ? '+' : ''}
                            {formatCurrencyAmount(evt.presentValueAdjustment, evt.currency)}
                          </strong>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section
                className="glass-card"
                style={{ padding: '20px' }}
                data-testid="whatif-assumptions-panel"
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    marginBottom: '10px',
                  }}
                >
                  <h3 style={{ fontSize: '0.98rem', color: '#ffffff' }}>
                    What-If Model Assumptions
                  </h3>
                  <span className="badge badge-info" data-testid="whatif-seed-badge">
                    Seed: {whatIfResult.seed}
                  </span>
                </div>
                <ul
                  style={{
                    paddingLeft: '18px',
                    display: 'grid',
                    gap: '4px',
                    fontSize: '0.79rem',
                    color: 'var(--text-secondary)',
                  }}
                >
                  {whatIfResult.assumptions.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
                <p style={{ marginTop: '10px', fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                  {whatIfResult.disclaimer}
                </p>
              </section>
            </div>
          )}
        </div>
      </div>

      {/* Capability Footer */}
      <footer
        data-testid="twin-footer"
        style={{
          marginTop: '24px',
          paddingTop: '14px',
          borderTop: '1px solid var(--border-glass)',
          fontSize: '0.78rem',
          color: 'var(--text-muted)',
          textAlign: 'center',
        }}
      >
        SIMULATED · Digital twin and what-if life-event projections are hypothetical simulations only — manual holdings, simulated paper holdings, and cash balances are never combined without labels.
      </footer>
    </div>
  );
};

export default DigitalTwinPage;
