import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  History,
  Play,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Table as TableIcon,
  Trash2,
} from 'lucide-react';
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  CapabilityBanner,
  CapabilityStatus,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components';
import { ApiClient, ApiClientError, finexApiClient } from '../services/apiClient';
import {
  CapabilitiesSummary,
  getActivePlatformBearerToken,
  platformApi,
} from '../services/platformApi';

export type CompoundingConvention = 'continuous' | 'annual_discrete';

export interface SimulationRunRequest {
  initial_value: number;
  annualized_return: number;
  annualized_volatility: number;
  time_horizon_years: number;
  num_paths: number;
  steps_per_year: number;
  seed: number | null;
  periodic_contribution: number;
  compounding: CompoundingConvention;
}

export interface SimulationSummaryMetrics {
  mean_final_value: number;
  median_final_value: number;
  std_final_value: number;
  min_final_value: number;
  max_final_value: number;
  theoretical_expected_value: number;
  theoretical_variance: number | null;
  percentiles: Record<string, number>;
  probability_of_loss: number;
  expected_shortfall_p05: number;
  max_drawdown_stats: Record<string, number>;
}

export interface SimulationRunSummary {
  run_id: string;
  created_at: string;
  actual_seed: number;
  config: SimulationRunRequest;
  summary: SimulationSummaryMetrics;
}

export interface SimulationResult extends SimulationSummaryMetrics {
  config: SimulationRunRequest;
  actual_seed: number;
  total_steps: number;
  dt: number;
  percentile_trajectories: Record<string, number[]>;
  sample_paths?: number[][];
  final_values?: number[];
  assumptions: string[];
  limitations: string[];
  disclaimer: string;
}

export interface SimulationRunDetail extends SimulationRunSummary {
  result: SimulationResult;
}

export interface SimulationFormValues {
  initialValue: string;
  annualizedReturnPct: string;
  annualizedVolatilityPct: string;
  timeHorizonYears: string;
  numPaths: string;
  stepsPerYear: string;
  seed: string;
  periodicContribution: string;
  compounding: CompoundingConvention;
}

export interface FanChartPoint {
  step: number;
  year: number;
  yearLabel: string;
  p10: number;
  p25: number;
  p50: number;
  p75: number;
  p90: number;
  outerBand: [number, number];
  innerBand: [number, number];
  theoretical: number;
}

export class SimulationsApiError extends Error {
  readonly code: string;
  readonly status?: number;
  readonly retryable: boolean;

  constructor(
    message: string,
    code = 'SIMULATIONS_API_ERROR',
    options?: { status?: number; retryable?: boolean },
  ) {
    super(message);
    this.name = 'SimulationsApiError';
    this.code = code;
    this.status = options?.status;
    this.retryable = options?.retryable ?? false;
  }
}

export interface SimulationsApi {
  getCapabilities(signal?: AbortSignal): Promise<CapabilitiesSummary>;
  listRuns(limit?: number, signal?: AbortSignal): Promise<SimulationRunSummary[]>;
  createRun(request: SimulationRunRequest, signal?: AbortSignal): Promise<SimulationRunDetail>;
  getRun(runId: string, signal?: AbortSignal): Promise<SimulationRunDetail>;
  deleteRun(runId: string, signal?: AbortSignal): Promise<{ run_id: string; deleted: boolean }>;
}

export interface SimulationsApiConfig {
  apiClient?: ApiClient;
  timeoutMs?: number;
  getAuthToken?: () => string | null;
  getCapabilitiesFn?: (signal?: AbortSignal) => Promise<CapabilitiesSummary>;
}

export const MAX_SIMULATION_ELEMENTS = 10_000_000;
export const MAX_NUM_PATHS = 50_000;
export const MAX_HORIZON_YEARS = 100;
export const MAX_STEPS_PER_YEAR = 1000;
export const MIN_INITIAL_VALUE = 0.01;

// Mirrors canonical DOCUMENTED_ASSUMPTIONS / DOCUMENTED_LIMITATIONS / DISCLAIMER_TEXT in ai/simulation/monte_carlo.py
export const CANONICAL_ASSUMPTIONS: readonly string[] = [
  'Geometric Brownian Motion (GBM) dynamics with log-normal asset price distributions.',
  'Constant annualized drift rate (mu) and constant annualized volatility (sigma).',
  'Independent and identically distributed (i.i.d.) normal return increments per time step.',
  'Frictionless market conditions: no transaction costs, slippage, exchange fees, or taxes.',
  'Continuous liquidity and instantaneous execution at continuous market prices.',
];

export const CANONICAL_LIMITATIONS: readonly string[] = [
  'Fat-tailed risk (kurtosis) and extreme market tail events are underestimated by standard normal increments.',
  'Volatility clustering, leverage effects, and macroeconomic regime shifts are not modeled.',
  'Fixed parameters cannot predict forward-looking monetary policy, inflation spikes, or structural shifts.',
  'Historical or assumed parameters are not indicative of future investment returns.',
];

export const CANONICAL_DISCLAIMER =
  'Educational simulation prototype only. Projections are hypothetical, mathematically modeled estimates and do not constitute financial advice, investment recommendations, or performance guarantees.';

export const DEFAULT_FORM_VALUES: SimulationFormValues = {
  initialValue: '25000',
  annualizedReturnPct: '8',
  annualizedVolatilityPct: '15',
  timeHorizonYears: '10',
  numPaths: '500',
  stepsPerYear: '12',
  seed: '42',
  periodicContribution: '0',
  compounding: 'continuous',
};

const PRESET_SCENARIOS: Array<{
  id: string;
  label: string;
  patch: Partial<SimulationFormValues>;
}> = [
  {
    id: 'baseline',
    label: 'Balanced Baseline (8% / 15%)',
    patch: {
      annualizedReturnPct: '8',
      annualizedVolatilityPct: '15',
      periodicContribution: '0',
      compounding: 'continuous',
    },
  },
  {
    id: 'zero-vol',
    label: 'Zero-Volatility Closed Form (0% vol)',
    patch: {
      annualizedReturnPct: '8',
      annualizedVolatilityPct: '0',
      periodicContribution: '0',
      compounding: 'continuous',
    },
  },
  {
    id: 'stress',
    label: 'High-Volatility Stress (4% / 28%)',
    patch: {
      annualizedReturnPct: '4',
      annualizedVolatilityPct: '28',
      periodicContribution: '0',
      compounding: 'continuous',
    },
  },
  {
    id: 'contributions',
    label: 'Monthly Saver (+$500/step)',
    patch: {
      annualizedReturnPct: '7',
      annualizedVolatilityPct: '12',
      stepsPerYear: '12',
      periodicContribution: '500',
      compounding: 'continuous',
    },
  },
];

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return null;
}

export function createSimulationsApi(config: SimulationsApiConfig = {}): SimulationsApi {
  const client = config.apiClient ?? finexApiClient;
  const timeoutMs = config.timeoutMs ?? 15000;
  const getAuthToken = config.getAuthToken ?? getActivePlatformBearerToken;
  const getCapabilitiesFn = config.getCapabilitiesFn ?? platformApi.getCapabilities;

  async function sendRequest<T>(
    path: string,
    method: 'GET' | 'POST' | 'DELETE',
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    if (signal?.aborted) {
      throw new SimulationsApiError('The request was cancelled.', 'REQUEST_CANCELLED', {
        retryable: true,
      });
    }

    const controller = new AbortController();
    let timedOut = false;
    const onCallerAbort = () => controller.abort();
    signal?.addEventListener('abort', onCallerAbort, { once: true });
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);

    try {
      const headers: Record<string, string> = { Accept: 'application/json' };
      if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
      }
      const token = getAuthToken();
      const response = await client.request(path, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: controller.signal,
        ...(token ? { accessToken: token } : {}),
      });

      const payload = await response.json().catch(() => null);
      const record = asRecord(payload);

      if (!response.ok) {
        const errorDetail = asRecord(record?.error);
        const serverCode =
          (typeof errorDetail?.code === 'string' && errorDetail.code) ||
          (typeof record?.error_code === 'string' && record.error_code) ||
          (response.status === 401
            ? 'AUTHENTICATION_REQUIRED'
            : response.status === 403
              ? 'FORBIDDEN'
              : response.status === 404
                ? 'SIMULATION_NOT_FOUND'
                : response.status === 422
                  ? 'VALIDATION_ERROR'
                  : response.status === 503
                    ? 'SIMULATION_STORE_UNAVAILABLE'
                    : 'SIMULATIONS_API_ERROR');
        const serverMessage =
          (typeof errorDetail?.message === 'string' && errorDetail.message) ||
          (typeof record?.message === 'string' && record.message) ||
          (typeof record?.detail === 'string' && record.detail) ||
          (response.status === 401
            ? 'Authentication is required to run or inspect saved simulations.'
            : response.status === 404
              ? 'Simulation run not found for the current user.'
              : 'Simulation service request failed.');
        throw new SimulationsApiError(serverMessage, serverCode, {
          status: response.status,
          retryable: response.status >= 500,
        });
      }

      if (!record || record.success !== true || !('data' in record)) {
        throw new SimulationsApiError(
          'Malformed simulation response envelope from server.',
          'MALFORMED_RESPONSE',
        );
      }

      return record.data as T;
    } catch (err) {
      if (err instanceof SimulationsApiError) {
        throw err;
      }
      if (timedOut) {
        throw new SimulationsApiError('The simulation request timed out. Please retry.', 'REQUEST_TIMEOUT', {
          retryable: true,
        });
      }
      if (signal?.aborted) {
        throw new SimulationsApiError('The request was cancelled.', 'REQUEST_CANCELLED', {
          retryable: true,
        });
      }
      if (err instanceof ApiClientError) {
        throw new SimulationsApiError(err.message, err.code, { retryable: true });
      }
      throw new SimulationsApiError(
        err instanceof Error ? err.message : 'Unable to reach simulation service.',
        'API_UNAVAILABLE',
        { retryable: true },
      );
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onCallerAbort);
    }
  }

  return {
    getCapabilities: (signal?: AbortSignal) => getCapabilitiesFn(signal),
    listRuns: (limit = 20, signal?: AbortSignal) =>
      sendRequest<SimulationRunSummary[]>(
        `/api/v1/simulations?limit=${encodeURIComponent(String(limit))}`,
        'GET',
        undefined,
        signal,
      ),
    createRun: (request: SimulationRunRequest, signal?: AbortSignal) =>
      sendRequest<SimulationRunDetail>('/api/v1/simulations', 'POST', request, signal),
    getRun: (runId: string, signal?: AbortSignal) =>
      sendRequest<SimulationRunDetail>(
        `/api/v1/simulations/${encodeURIComponent(runId)}`,
        'GET',
        undefined,
        signal,
      ),
    deleteRun: (runId: string, signal?: AbortSignal) =>
      sendRequest<{ run_id: string; deleted: boolean }>(
        `/api/v1/simulations/${encodeURIComponent(runId)}`,
        'DELETE',
        undefined,
        signal,
      ),
  };
}

export const simulationsService: SimulationsApi = createSimulationsApi();

export function parseAndValidateForm(values: SimulationFormValues): {
  request: SimulationRunRequest | null;
  errors: string[];
} {
  const errors: string[] = [];

  const initialValue = Number(values.initialValue);
  const returnPct = Number(values.annualizedReturnPct);
  const volatilityPct = Number(values.annualizedVolatilityPct);
  const horizonYears = Number(values.timeHorizonYears);
  const numPaths = Number(values.numPaths);
  const stepsPerYear = Number(values.stepsPerYear);
  const periodicContribution = Number(values.periodicContribution);
  const rawSeed = values.seed.trim();

  if (!Number.isFinite(initialValue) || initialValue < MIN_INITIAL_VALUE) {
    errors.push(`Initial portfolio value must be at least ${MIN_INITIAL_VALUE}.`);
  }
  if (!Number.isFinite(returnPct) || Math.abs(returnPct / 100) > 20) {
    errors.push('Expected annualized return must be finite and within ±2000%.');
  }
  if (!Number.isFinite(volatilityPct) || volatilityPct < 0 || volatilityPct / 100 > 20) {
    errors.push('Annualized volatility must be 0% or greater (max 2000%).');
  }
  if (!Number.isFinite(horizonYears) || horizonYears <= 0 || horizonYears > MAX_HORIZON_YEARS) {
    errors.push(`Time horizon must be greater than 0 and at most ${MAX_HORIZON_YEARS} years.`);
  }
  if (!Number.isInteger(numPaths) || numPaths < 1 || numPaths > MAX_NUM_PATHS) {
    errors.push(`Number of paths must be a whole integer between 1 and ${MAX_NUM_PATHS}.`);
  }
  if (!Number.isInteger(stepsPerYear) || stepsPerYear < 1 || stepsPerYear > MAX_STEPS_PER_YEAR) {
    errors.push(`Steps per year must be a whole integer between 1 and ${MAX_STEPS_PER_YEAR}.`);
  }
  if (!Number.isFinite(periodicContribution)) {
    errors.push('Periodic contribution must be a finite number.');
  }

  let seed: number | null = null;
  if (rawSeed !== '') {
    const parsedSeed = Number(rawSeed);
    if (!Number.isInteger(parsedSeed) || parsedSeed < 0 || parsedSeed > 2147483647) {
      errors.push('Seed must be a non-negative integer or left blank.');
    } else {
      seed = parsedSeed;
    }
  }

  if (errors.length === 0) {
    const totalSteps = Math.max(1, Math.round(horizonYears * stepsPerYear));
    const totalElements = numPaths * (totalSteps + 1);
    if (totalElements > MAX_SIMULATION_ELEMENTS) {
      errors.push(
        `Workload (${numPaths.toLocaleString()} paths × ${(totalSteps + 1).toLocaleString()} steps) exceeds the ${MAX_SIMULATION_ELEMENTS.toLocaleString()} matrix-element limit. Reduce paths, horizon, or steps per year.`,
      );
    }
  }

  if (errors.length > 0) {
    return { request: null, errors };
  }

  return {
    request: {
      initial_value: initialValue,
      annualized_return: returnPct / 100,
      annualized_volatility: volatilityPct / 100,
      time_horizon_years: horizonYears,
      num_paths: numPaths,
      steps_per_year: stepsPerYear,
      seed,
      periodic_contribution: periodicContribution,
      compounding: values.compounding,
    },
    errors: [],
  };
}

/**
 * Closed-form theoretical value at elapsed time t (sigma = 0 oracle matching ai/simulation/monte_carlo.py).
 */
export function computeTheoreticalAtTime(
  config: SimulationRunRequest,
  elapsedYears: number,
): number {
  const mu =
    config.compounding === 'annual_discrete'
      ? Math.log(Math.max(1e-12, 1 + config.annualized_return))
      : config.annualized_return;

  if (config.periodic_contribution === 0) {
    return config.initial_value * Math.exp(mu * elapsedYears);
  }

  // Exact zero-volatility step-by-step recurrence matching S_{k+1} = (S_k + C) * exp(mu * dt)
  const steps = Math.round(elapsedYears * config.steps_per_year);
  const dt = 1 / config.steps_per_year;
  const growth = Math.exp(mu * dt);
  let balance = config.initial_value;
  for (let i = 0; i < steps; i += 1) {
    balance = Math.max(0, (balance + config.periodic_contribution) * growth);
  }
  return balance;
}

export function buildFanChartData(detail: SimulationRunDetail): FanChartPoint[] {
  const trajectories = detail.result?.percentile_trajectories ?? {};
  const p10 = trajectories.p10 ?? [];
  const p25 = trajectories.p25 ?? [];
  const p50 = trajectories.p50 ?? [];
  const p75 = trajectories.p75 ?? [];
  const p90 = trajectories.p90 ?? [];
  const totalCount = p50.length;

  if (totalCount === 0) {
    return [];
  }

  const maxPoints = 60;
  const stride = totalCount > maxPoints ? Math.ceil((totalCount - 1) / (maxPoints - 1)) : 1;
  const indices: number[] = [];
  for (let i = 0; i < totalCount; i += stride) {
    indices.push(i);
  }
  if (indices[indices.length - 1] !== totalCount - 1) {
    indices.push(totalCount - 1);
  }

  const dt =
    typeof detail.result.dt === 'number' && detail.result.dt > 0
      ? detail.result.dt
      : detail.config.time_horizon_years / Math.max(1, totalCount - 1);

  return indices.map((stepIdx) => {
    const year = Math.round(stepIdx * dt * 100) / 100;
    const v10 = roundAnalytics(p10[stepIdx] ?? p50[stepIdx] ?? 0);
    const v25 = roundAnalytics(p25[stepIdx] ?? p50[stepIdx] ?? 0);
    const v50 = roundAnalytics(p50[stepIdx] ?? 0);
    const v75 = roundAnalytics(p75[stepIdx] ?? p50[stepIdx] ?? 0);
    const v90 = roundAnalytics(p90[stepIdx] ?? p50[stepIdx] ?? 0);
    const theoretical = roundAnalytics(computeTheoreticalAtTime(detail.config, stepIdx * dt));

    return {
      step: stepIdx,
      year,
      yearLabel: stepIdx === 0 ? 'Yr 0' : `Yr ${year % 1 === 0 ? year.toFixed(0) : year.toFixed(1)}`,
      p10: v10,
      p25: v25,
      p50: v50,
      p75: v75,
      p90: v90,
      outerBand: [v10, v90],
      innerBand: [v25, v75],
      theoretical,
    };
  });
}

export function roundAnalytics(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function formatUsd(value: number): string {
  if (!Number.isFinite(value)) return '—';
  return value.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 2,
  });
}

export function formatCompactUsd(value: number): string {
  if (!Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `$${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `$${(value / 1_000).toFixed(1)}k`;
  return `$${value.toFixed(0)}`;
}

export interface SimulationsPageProps {
  api?: SimulationsApi;
  initialFormValues?: Partial<SimulationFormValues>;
}

export const SimulationsPage: React.FC<SimulationsPageProps> = ({
  api,
  initialFormValues,
}) => {
  const service = useMemo(() => api ?? simulationsService, [api]);
  const headingId = useId();

  const [formValues, setFormValues] = useState<SimulationFormValues>({
    ...DEFAULT_FORM_VALUES,
    ...initialFormValues,
  });
  const [capabilities, setCapabilities] = useState<CapabilitiesSummary | null>(null);
  const [savedRuns, setSavedRuns] = useState<SimulationRunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<SimulationRunDetail | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [running, setRunning] = useState<boolean>(false);
  const [loadingDetailId, setLoadingDetailId] = useState<string | null>(null);
  const [deletingRunId, setDeletingRunId] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; code?: string } | null>(null);
  const [warning, setWarning] = useState<{ message: string; code?: string } | null>(null);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [chartView, setChartView] = useState<'chart' | 'table'>('chart');
  const activeRunRequestSeqRef = useRef<number>(0);

  const formValidation = useMemo(() => parseAndValidateForm(formValues), [formValues]);

  const applyRunDetailToForm = useCallback((detail: SimulationRunDetail) => {
    setFormValues({
      initialValue: String(detail.config.initial_value),
      annualizedReturnPct: String(roundAnalytics(detail.config.annualized_return * 100)),
      annualizedVolatilityPct: String(
        roundAnalytics(detail.config.annualized_volatility * 100),
      ),
      timeHorizonYears: String(detail.config.time_horizon_years),
      numPaths: String(detail.config.num_paths),
      stepsPerYear: String(detail.config.steps_per_year),
      seed: String(detail.actual_seed),
      periodicContribution: String(detail.config.periodic_contribution),
      compounding: detail.config.compounding,
    });
  }, []);

  const loadInitialData = useCallback(
    async (signal?: AbortSignal) => {
      const seq = ++activeRunRequestSeqRef.current;
      setLoading(true);
      setError(null);
      setWarning(null);
      try {
        const [caps, runs] = await Promise.all([
          service.getCapabilities(signal),
          service.listRuns(20, signal),
        ]);
        if (signal?.aborted || seq !== activeRunRequestSeqRef.current) return;
        setCapabilities(caps);
        setSavedRuns(runs);

        if (runs.length > 0) {
          const firstDetail = await service.getRun(runs[0].run_id, signal);
          if (signal?.aborted || seq !== activeRunRequestSeqRef.current) return;
          setActiveRun(firstDetail);
        } else {
          setActiveRun(null);
        }
      } catch (err) {
        if (
          signal?.aborted ||
          seq !== activeRunRequestSeqRef.current ||
          (err instanceof SimulationsApiError && err.code === 'REQUEST_CANCELLED')
        ) {
          return;
        }
        if (err instanceof SimulationsApiError) {
          setError({ message: err.message, code: err.code });
        } else {
          setError({
            message:
              err instanceof Error
                ? err.message
                : 'Unable to load saved simulations right now.',
          });
        }
      } finally {
        if (!signal?.aborted && seq === activeRunRequestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [service],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadInitialData(controller.signal);
    return () => controller.abort();
  }, [loadInitialData]);

  const handleRunSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = parseAndValidateForm(formValues);
    if (!parsed.request) {
      setValidationErrors(parsed.errors);
      return;
    }
    const seq = ++activeRunRequestSeqRef.current;
    setValidationErrors([]);
    setError(null);
    setWarning(null);
    setRunning(true);

    try {
      const created = await service.createRun(parsed.request);
      const summaryItem: SimulationRunSummary = {
        run_id: created.run_id,
        created_at: created.created_at,
        actual_seed: created.actual_seed,
        config: created.config,
        summary: created.summary,
      };
      setSavedRuns((prev) => [
        summaryItem,
        ...prev.filter((item) => item.run_id !== created.run_id),
      ]);
      if (seq === activeRunRequestSeqRef.current) {
        setActiveRun(created);
      }
    } catch (err) {
      if (seq !== activeRunRequestSeqRef.current) return;
      if (err instanceof SimulationsApiError) {
        setError({ message: err.message, code: err.code });
      } else {
        setError({
          message: err instanceof Error ? err.message : 'Simulation execution failed.',
        });
      }
    } finally {
      setRunning(false);
    }
  };

  const handleLoadRun = async (runId: string) => {
    const seq = ++activeRunRequestSeqRef.current;
    setError(null);
    setWarning(null);
    setLoadingDetailId(runId);
    try {
      const detail = await service.getRun(runId);
      if (seq !== activeRunRequestSeqRef.current) return;
      setActiveRun(detail);
      applyRunDetailToForm(detail);
    } catch (err) {
      if (seq !== activeRunRequestSeqRef.current) return;
      if (err instanceof SimulationsApiError) {
        setError({ message: err.message, code: err.code });
      } else {
        setError({
          message: err instanceof Error ? err.message : 'Unable to load saved simulation.',
        });
      }
    } finally {
      if (seq === activeRunRequestSeqRef.current) {
        setLoadingDetailId(null);
      }
    }
  };

  const handleDeleteRun = async (runId: string) => {
    setError(null);
    setWarning(null);
    setDeletingRunId(runId);
    try {
      await service.deleteRun(runId);
    } catch (err) {
      if (err instanceof SimulationsApiError) {
        setError({ message: err.message, code: err.code });
      } else {
        setError({
          message: err instanceof Error ? err.message : 'Unable to delete simulation run.',
        });
      }
      setDeletingRunId(null);
      return;
    }

    const remaining = savedRuns.filter((item) => item.run_id !== runId);
    setSavedRuns(remaining);
    setDeletingRunId(null);

    if (activeRun?.run_id !== runId) {
      return;
    }

    const seq = ++activeRunRequestSeqRef.current;
    setActiveRun(null);

    if (remaining.length === 0) {
      return;
    }

    const nextRunId = remaining[0].run_id;
    setLoadingDetailId(nextRunId);
    try {
      const nextDetail = await service.getRun(nextRunId);
      if (seq !== activeRunRequestSeqRef.current) return;
      setActiveRun(nextDetail);
      applyRunDetailToForm(nextDetail);
    } catch (err) {
      if (seq !== activeRunRequestSeqRef.current) return;
      const reason =
        err instanceof Error ? err.message : 'Unable to load the next saved simulation.';
      const code = err instanceof SimulationsApiError ? err.code : undefined;
      setWarning({
        message: `Simulation run was deleted, but loading the next saved run failed: ${reason}`,
        code,
      });
    } finally {
      if (seq === activeRunRequestSeqRef.current) {
        setLoadingDetailId(null);
      }
    }
  };

  const fanChartData = useMemo(
    () => (activeRun ? buildFanChartData(activeRun) : []),
    [activeRun],
  );

  const capabilityStatus: CapabilityStatus = error?.code === 'API_UNAVAILABLE' ||
    error?.code === 'SIMULATION_STORE_UNAVAILABLE'
    ? 'UNAVAILABLE'
    : capabilities?.mounted === false
      ? 'LIMITED'
      : 'AVAILABLE';

  // Displayed assumptions always reflect the active backend run or live form assumptions
  const displayedAssumptions = useMemo(() => {
    if (activeRun) {
      return {
        modelLabel: `Seeded GBM (${activeRun.config.compounding})`,
        seedDisplay: String(activeRun.actual_seed),
        numPaths: activeRun.config.num_paths,
        stepsPerYear: activeRun.config.steps_per_year,
        horizonYears: activeRun.config.time_horizon_years,
        initialValue: activeRun.config.initial_value,
        returnPct: roundAnalytics(activeRun.config.annualized_return * 100),
        volatilityPct: roundAnalytics(activeRun.config.annualized_volatility * 100),
        periodicContribution: activeRun.config.periodic_contribution,
        compounding: activeRun.config.compounding,
        assumptionsList:
          activeRun.result.assumptions?.length > 0
            ? activeRun.result.assumptions
            : [...CANONICAL_ASSUMPTIONS],
        limitationsList:
          activeRun.result.limitations?.length > 0
            ? activeRun.result.limitations
            : [...CANONICAL_LIMITATIONS],
        disclaimer: activeRun.result.disclaimer || CANONICAL_DISCLAIMER,
      };
    }

    const req = formValidation.request;
    return {
      modelLabel: `Seeded GBM (${formValues.compounding})`,
      seedDisplay: formValues.seed.trim() !== '' ? formValues.seed.trim() : 'Auto (server-assigned)',
      numPaths: req?.num_paths ?? (Number(formValues.numPaths) || 0),
      stepsPerYear: req?.steps_per_year ?? (Number(formValues.stepsPerYear) || 0),
      horizonYears: req?.time_horizon_years ?? (Number(formValues.timeHorizonYears) || 0),
      initialValue: req?.initial_value ?? (Number(formValues.initialValue) || 0),
      returnPct: Number.isFinite(Number(formValues.annualizedReturnPct))
        ? Number(formValues.annualizedReturnPct)
        : 0,
      volatilityPct: Number.isFinite(Number(formValues.annualizedVolatilityPct))
        ? Number(formValues.annualizedVolatilityPct)
        : 0,
      periodicContribution: Number.isFinite(Number(formValues.periodicContribution))
        ? Number(formValues.periodicContribution)
        : 0,
      compounding: formValues.compounding,
      assumptionsList: [...CANONICAL_ASSUMPTIONS],
      limitationsList: [...CANONICAL_LIMITATIONS],
      disclaimer: CANONICAL_DISCLAIMER,
    };
  }, [activeRun, formValidation.request, formValues]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Header */}
      <header
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '12px',
        }}
      >
        <div>
          <h1
            id={headingId}
            tabIndex={-1}
            style={{ fontSize: '1.75rem', color: 'var(--color-text, #182C31)', margin: 0 }}
          >
            Monte Carlo Wealth Simulations
          </h1>
          <p style={{ color: 'var(--color-text-muted, #496368)', fontSize: '0.92rem', marginTop: '4px' }}>
            Reproducible seeded Geometric Brownian Motion fan chart, risk metrics, and transparent assumptions
          </p>
        </div>
        <span data-testid="simulations-capability-badge" className="badge badge-info">
          ANALYTICAL · Seeded GBM
        </span>
      </header>

      {/* Capability Banner */}
      <CapabilityBanner
        kind="ANALYTICAL"
        featureName="Predictive Risk & Monte Carlo Simulations"
        status={capabilityStatus}
        summary={displayedAssumptions.disclaimer}
        sourceNote="S4-PA01 /api/v1/simulations"
        testId="simulations-capability-banner"
      />

      {/* ALWAYS-VISIBLE ASSUMPTIONS PANEL (Acceptance Criterion: S4-NI01) */}
      <section
        aria-label="Model assumptions and scope"
        data-testid="assumptions-panel"
        className="glass-card"
        style={{
          padding: '20px 24px',
          borderLeft: '4px solid var(--color-accent-violet, #7564DC)',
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
          <h2
            style={{
              fontSize: '1.08rem',
              color: 'var(--color-text, #182C31)',
              margin: 0,
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <ShieldAlert size={18} color="var(--color-accent-violet, #7564DC)" aria-hidden="true" />
            Model Assumptions &amp; Scope (Always Visible)
          </h2>
          <span data-testid="assumptions-seed-badge" className="badge badge-success">
            Seed: {displayedAssumptions.seedDisplay} · {displayedAssumptions.numPaths} paths ·{' '}
            {displayedAssumptions.stepsPerYear} steps/yr
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: '12px',
            marginBottom: '14px',
            fontSize: '0.84rem',
          }}
        >
          <div>
            <span style={{ color: 'var(--color-text-muted, #496368)', display: 'block' }}>
              Stochastic Model
            </span>
            <strong style={{ color: 'var(--color-text, #182C31)' }}>
              {displayedAssumptions.modelLabel}
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--color-text-muted, #496368)', display: 'block' }}>
              Expected Return / Volatility
            </span>
            <strong style={{ color: 'var(--color-text, #182C31)' }}>
              {displayedAssumptions.returnPct}% drift / {displayedAssumptions.volatilityPct}% vol
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--color-text-muted, #496368)', display: 'block' }}>
              Initial Capital &amp; Step Flow
            </span>
            <strong style={{ color: 'var(--color-text, #182C31)' }}>
              {formatUsd(displayedAssumptions.initialValue)} +{' '}
              {formatUsd(displayedAssumptions.periodicContribution)}/step
            </strong>
          </div>
          <div>
            <span style={{ color: 'var(--color-text-muted, #496368)', display: 'block' }}>
              Fees, Taxes &amp; Inflation
            </span>
            <strong style={{ color: 'var(--status-warning, #C97A10)' }}>
              Nominal · Frictionless (not modelled)
            </strong>
          </div>
        </div>

        <div
          style={{
            paddingTop: '12px',
            borderTop: '1px solid var(--color-surface-divider, #E1E8E3)',
            fontSize: '0.82rem',
            color: 'var(--color-text-muted, #496368)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: '16px',
          }}
        >
          <div>
            <strong style={{ color: 'var(--color-text, #182C31)', display: 'block', marginBottom: '6px' }}>
              Core Mathematical Assumptions
            </strong>
            <ul style={{ paddingLeft: '18px', margin: 0, display: 'grid', gap: '4px' }}>
              {displayedAssumptions.assumptionsList.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
            <p style={{ marginTop: '8px', marginBottom: 0 }}>
              <strong>Zero-volatility closed-form oracle:</strong>{' '}
              {displayedAssumptions.compounding === 'annual_discrete'
                ? 'S(T) = S(0) × (1 + r)^T'
                : 'S(T) = S(0) × exp(μ × T)'}{' '}
              when σ = 0% and periodic flows = $0.
            </p>
          </div>
          <div>
            <strong style={{ color: 'var(--color-text, #182C31)', display: 'block', marginBottom: '6px' }}>
              Known Limitations
            </strong>
            <ul style={{ paddingLeft: '18px', margin: 0, display: 'grid', gap: '4px' }}>
              {displayedAssumptions.limitationsList.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* Main Content Grid: Form + Fan Chart */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(290px, 360px) 1fr',
          gap: '20px',
          alignItems: 'start',
        }}
      >
        {/* Left: Parameter Controls */}
        <section className="glass-card" style={{ padding: '22px' }}>
          <h2
            style={{
              fontSize: '1.08rem',
              color: 'var(--color-text, #182C31)',
              marginTop: 0,
              marginBottom: '12px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <Sliders size={18} color="var(--color-coral, #FF725E)" aria-hidden="true" />
            Simulation Parameters
          </h2>

          <div
            aria-label="Scenario presets"
            style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '14px' }}
          >
            {PRESET_SCENARIOS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                className="btn-secondary"
                data-testid={`preset-${preset.id}`}
                onClick={() => setFormValues((prev) => ({ ...prev, ...preset.patch }))}
                style={{ fontSize: '0.73rem', padding: '5px 9px' }}
              >
                {preset.label}
              </button>
            ))}
          </div>

          <form
            data-testid="simulation-form"
            onSubmit={handleRunSimulation}
            style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}
          >
            <div>
              <label
                htmlFor="sim-initial-value"
                style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
              >
                Initial Capital (USD)
              </label>
              <input
                id="sim-initial-value"
                type="number"
                step="100"
                value={formValues.initialValue}
                onChange={(e) =>
                  setFormValues((prev) => ({ ...prev, initialValue: e.target.value }))
                }
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  borderRadius: '10px',
                  background: 'var(--bg-input, #F6FAF8)',
                  border: '1px solid var(--color-border, #E1E8E3)',
                  color: 'var(--color-text, #182C31)',
                }}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div>
                <label
                  htmlFor="sim-return-pct"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Expected Return (% p.a.)
                </label>
                <input
                  id="sim-return-pct"
                  type="number"
                  step="0.5"
                  value={formValues.annualizedReturnPct}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, annualizedReturnPct: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-volatility-pct"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Volatility (% p.a.)
                </label>
                <input
                  id="sim-volatility-pct"
                  type="number"
                  step="0.5"
                  value={formValues.annualizedVolatilityPct}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, annualizedVolatilityPct: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div>
                <label
                  htmlFor="sim-horizon-years"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Horizon (Years)
                </label>
                <input
                  id="sim-horizon-years"
                  type="number"
                  step="1"
                  value={formValues.timeHorizonYears}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, timeHorizonYears: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-periodic-contribution"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Step Contribution ($)
                </label>
                <input
                  id="sim-periodic-contribution"
                  type="number"
                  step="50"
                  value={formValues.periodicContribution}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, periodicContribution: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div>
                <label
                  htmlFor="sim-num-paths"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Simulation Paths
                </label>
                <input
                  id="sim-num-paths"
                  type="number"
                  step="50"
                  value={formValues.numPaths}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, numPaths: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-steps-per-year"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Steps / Year
                </label>
                <input
                  id="sim-steps-per-year"
                  type="number"
                  step="1"
                  value={formValues.stepsPerYear}
                  onChange={(e) =>
                    setFormValues((prev) => ({ ...prev, stepsPerYear: e.target.value }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div>
                <label
                  htmlFor="sim-seed"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Seed (optional)
                </label>
                <input
                  id="sim-seed"
                  type="number"
                  placeholder="Auto"
                  value={formValues.seed}
                  onChange={(e) => setFormValues((prev) => ({ ...prev, seed: e.target.value }))}
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                />
              </div>

              <div>
                <label
                  htmlFor="sim-compounding"
                  style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '4px' }}
                >
                  Compounding
                </label>
                <select
                  id="sim-compounding"
                  value={formValues.compounding}
                  onChange={(e) =>
                    setFormValues((prev) => ({
                      ...prev,
                      compounding:
                        e.target.value === 'annual_discrete' ? 'annual_discrete' : 'continuous',
                    }))
                  }
                  style={{
                    width: '100%',
                    padding: '9px 12px',
                    borderRadius: '10px',
                    background: 'var(--bg-input, #F6FAF8)',
                    border: '1px solid var(--color-border, #E1E8E3)',
                    color: 'var(--color-text, #182C31)',
                  }}
                >
                  <option value="continuous">Continuous</option>
                  <option value="annual_discrete">Annual Discrete</option>
                </select>
              </div>
            </div>

            {validationErrors.length > 0 && (
              <div
                role="alert"
                data-testid="simulation-validation-error"
                style={{
                  padding: '10px 12px',
                  borderRadius: '10px',
                  background: 'rgba(217, 72, 59, 0.1)',
                  border: '1px solid rgba(217, 72, 59, 0.35)',
                  color: 'var(--status-error, #D9483B)',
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
              <Play size={16} aria-hidden="true" />
              {running ? 'Running simulation…' : 'Run Simulation'}
            </button>
          </form>
        </section>

        {/* Right: Fan Chart, KPIs, and Table Toggle */}
        <section className="glass-card" style={{ padding: '22px' }}>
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
            <h2
              style={{
                fontSize: '1.08rem',
                color: 'var(--color-text, #182C31)',
                margin: 0,
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <BarChart3 size={18} color="var(--color-overview-gain, #1D7A5F)" aria-hidden="true" />
              Percentile Fan Chart
            </h2>

            {activeRun && (
              <button
                type="button"
                className="btn-secondary"
                data-testid="toggle-fan-view"
                onClick={() => setChartView((prev) => (prev === 'chart' ? 'table' : 'chart'))}
                style={{ fontSize: '0.78rem', padding: '6px 12px' }}
              >
                <TableIcon size={14} aria-hidden="true" />
                {chartView === 'chart' ? 'Table View' : 'Chart View'}
              </button>
            )}
          </div>

          {loading && (
            <LoadingState
              title="Loading saved simulations…"
              message="Retrieving your saved Monte Carlo simulation runs from the FinEx backend."
              testId="simulations-loading"
            />
          )}

          {!loading && error && (
            <ErrorState
              title="Simulation service error"
              message={error.message}
              errorCode={error.code}
              onRetry={() => void loadInitialData()}
              testId="simulations-error"
            />
          )}

          {!loading && warning && (
            <div
              role="alert"
              data-testid="simulations-warning"
              style={{
                marginBottom: '14px',
                padding: '12px 14px',
                borderRadius: '10px',
                background: 'rgba(201, 122, 16, 0.12)',
                border: '1px solid rgba(201, 122, 16, 0.35)',
                color: 'var(--status-warning, #C97A10)',
                fontSize: '0.84rem',
                display: 'flex',
                alignItems: 'flex-start',
                gap: '8px',
              }}
            >
              <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: '2px' }} />
              <div>
                <strong>Fallback load warning:</strong> {warning.message}
                {warning.code ? ` (${warning.code})` : ''}
              </div>
            </div>
          )}

          {!loading && !error && !activeRun && (
            <EmptyState
              title="No saved simulations yet"
              message="Configure your initial capital, drift, volatility, and seed, then click Run Simulation to generate a reproducible fan chart."
              icon={<Activity size={28} />}
              testId="simulations-empty"
            />
          )}

          {!loading && !error && activeRun && (
            <>
              {/* Outcome KPI Cards */}
              <div
                data-testid="simulation-summary"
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
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: '1px solid var(--color-surface-divider, #E1E8E3)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted, #496368)' }}>
                    Median Final (p50)
                  </div>
                  <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--color-overview-gain, #1D7A5F)' }}>
                    {formatUsd(activeRun.summary.median_final_value)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: '1px solid var(--color-surface-divider, #E1E8E3)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted, #496368)' }}>
                    p10 – p90 Band
                  </div>
                  <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--color-text, #182C31)' }}>
                    {formatCompactUsd(activeRun.summary.percentiles.p10 ?? 0)} –{' '}
                    {formatCompactUsd(activeRun.summary.percentiles.p90 ?? 0)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: '1px solid var(--color-surface-divider, #E1E8E3)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted, #496368)' }}>
                    Closed-Form Expected
                  </div>
                  <div style={{ fontSize: '0.95rem', fontWeight: 600, color: 'var(--color-accent-violet, #7564DC)' }}>
                    {formatUsd(activeRun.summary.theoretical_expected_value)}
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: '1px solid var(--color-surface-divider, #E1E8E3)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted, #496368)' }}>
                    Loss Prob / Med MDD
                  </div>
                  <div style={{ fontSize: '0.92rem', fontWeight: 600, color: 'var(--color-text, #182C31)' }}>
                    {roundAnalytics(activeRun.summary.probability_of_loss * 100)}% /{' '}
                    {roundAnalytics((activeRun.summary.max_drawdown_stats.median_mdd ?? 0) * 100)}%
                  </div>
                </div>

                <div
                  style={{
                    padding: '12px',
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: '1px solid var(--color-surface-divider, #E1E8E3)',
                  }}
                >
                  <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted, #496368)' }}>
                    Expected Shortfall (p05)
                  </div>
                  <div style={{ fontSize: '0.92rem', fontWeight: 600, color: 'var(--color-text, #182C31)' }}>
                    {formatUsd(activeRun.summary.expected_shortfall_p05)}
                  </div>
                </div>
              </div>

              {chartView === 'chart' ? (
                <div data-testid="simulation-fan-chart" style={{ width: '100%', height: '330px' }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={fanChartData} margin={{ top: 10, right: 20, left: 12, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.35} />
                      <XAxis dataKey="yearLabel" tick={{ fontSize: 12 }} />
                      <YAxis
                        tickFormatter={(val: number) => formatCompactUsd(val)}
                        tick={{ fontSize: 12 }}
                        width={68}
                      />
                      <Tooltip
                        formatter={(val: unknown, name: unknown) => {
                          if (Array.isArray(val) && val.length === 2) {
                            return [
                              `${formatUsd(Number(val[0]))} – ${formatUsd(Number(val[1]))}`,
                              String(name),
                            ];
                          }
                          return [formatUsd(Number(val)), String(name)];
                        }}
                      />
                      <Legend />
                      <Area
                        type="monotone"
                        dataKey="outerBand"
                        name="p10–p90 Band"
                        stroke="#7564DC"
                        strokeWidth={1}
                        fill="#7564DC"
                        fillOpacity={0.18}
                        isAnimationActive={false}
                      />
                      <Area
                        type="monotone"
                        dataKey="innerBand"
                        name="p25–p75 Band"
                        stroke="#1D7A5F"
                        strokeWidth={1}
                        fill="#1D7A5F"
                        fillOpacity={0.28}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="p50"
                        name="p50 Median"
                        stroke="#1D7A5F"
                        strokeWidth={3}
                        dot={false}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="theoretical"
                        name="Closed-Form Oracle"
                        stroke="#FF725E"
                        strokeWidth={2}
                        strokeDasharray="5 4"
                        dot={false}
                        isAnimationActive={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div style={{ overflowX: 'auto' }} data-testid="simulation-percentile-table">
                  <table
                    style={{
                      width: '100%',
                      borderCollapse: 'collapse',
                      fontSize: '0.82rem',
                      textAlign: 'right',
                    }}
                  >
                    <caption style={{ textAlign: 'left', marginBottom: '8px', fontWeight: 600 }}>
                      Simulated percentile trajectory values (USD)
                    </caption>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--color-surface-divider, #E1E8E3)' }}>
                        <th scope="col" style={{ padding: '8px', textAlign: 'left' }}>Horizon</th>
                        <th scope="col" style={{ padding: '8px' }}>p10</th>
                        <th scope="col" style={{ padding: '8px' }}>p25</th>
                        <th scope="col" style={{ padding: '8px' }}>p50 (Median)</th>
                        <th scope="col" style={{ padding: '8px' }}>p75</th>
                        <th scope="col" style={{ padding: '8px' }}>p90</th>
                        <th scope="col" style={{ padding: '8px' }}>Closed-Form</th>
                      </tr>
                    </thead>
                    <tbody>
                      {fanChartData.map((pt) => (
                        <tr
                          key={pt.step}
                          style={{ borderBottom: '1px solid var(--color-surface-divider, #E1E8E3)' }}
                        >
                          <th scope="row" style={{ padding: '8px', textAlign: 'left', fontWeight: 600 }}>
                            {pt.yearLabel}
                          </th>
                          <td style={{ padding: '8px' }}>{formatUsd(pt.p10)}</td>
                          <td style={{ padding: '8px' }}>{formatUsd(pt.p25)}</td>
                          <td style={{ padding: '8px', fontWeight: 700, color: 'var(--color-overview-gain, #1D7A5F)' }}>
                            {formatUsd(pt.p50)}
                          </td>
                          <td style={{ padding: '8px' }}>{formatUsd(pt.p75)}</td>
                          <td style={{ padding: '8px' }}>{formatUsd(pt.p90)}</td>
                          <td style={{ padding: '8px', color: 'var(--color-accent-violet, #7564DC)' }}>
                            {formatUsd(pt.theoretical)}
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

      {/* Saved Simulation Runs */}
      <section className="glass-card" style={{ padding: '22px' }} data-testid="saved-runs-panel">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: '14px',
          }}
        >
          <h2
            style={{
              fontSize: '1.08rem',
              color: 'var(--color-text, #182C31)',
              margin: 0,
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <History size={18} color="var(--color-accent-violet, #7564DC)" aria-hidden="true" />
            Saved Simulation Runs
          </h2>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void loadInitialData()}
            disabled={loading}
            style={{ fontSize: '0.78rem', padding: '6px 10px' }}
          >
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
        </div>

        {!loading && savedRuns.length === 0 && (
          <p
            data-testid="saved-runs-empty"
            style={{ color: 'var(--color-text-muted, #496368)', fontSize: '0.86rem', margin: 0 }}
          >
            No saved simulation runs for your account yet.
          </p>
        )}

        {savedRuns.length > 0 && (
          <div data-testid="saved-runs-list" style={{ display: 'grid', gap: '10px' }}>
            {savedRuns.map((run) => {
              const isSelected = activeRun?.run_id === run.run_id;
              return (
                <div
                  key={run.run_id}
                  style={{
                    padding: '12px 14px',
                    borderRadius: '12px',
                    background: 'var(--color-surface-elevated, #F6FAF7)',
                    border: isSelected
                      ? '1px solid var(--color-overview-gain, #1D7A5F)'
                      : '1px solid var(--color-surface-divider, #E1E8E3)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                    gap: '10px',
                  }}
                >
                  <div>
                    <div
                      style={{
                        fontWeight: 600,
                        fontSize: '0.9rem',
                        color: 'var(--color-text, #182C31)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                      }}
                    >
                      {isSelected && <CheckCircle2 size={14} color="var(--color-overview-gain, #1D7A5F)" />}
                      {formatUsd(run.config.initial_value)} · {run.config.time_horizon_years}y @{' '}
                      {roundAnalytics(run.config.annualized_return * 100)}% /{' '}
                      {roundAnalytics(run.config.annualized_volatility * 100)}% vol
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted, #496368)' }}>
                      Seed {run.actual_seed} · {run.config.num_paths} paths · Median{' '}
                      {formatUsd(run.summary.median_final_value)} · {run.created_at}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={loadingDetailId === run.run_id}
                      onClick={() => void handleLoadRun(run.run_id)}
                      style={{ fontSize: '0.78rem', padding: '6px 10px' }}
                    >
                      {loadingDetailId === run.run_id ? 'Loading…' : 'Load Run'}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      aria-label={`Delete run ${run.run_id}`}
                      disabled={deletingRunId === run.run_id}
                      onClick={() => void handleDeleteRun(run.run_id)}
                      style={{ fontSize: '0.78rem', padding: '6px 10px' }}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Capability Footer */}
      <footer
        data-testid="simulations-footer"
        style={{
          paddingTop: '12px',
          borderTop: '1px solid var(--color-surface-divider, #E1E8E3)',
          fontSize: '0.8rem',
          color: 'var(--color-text-muted, #496368)',
          textAlign: 'center',
        }}
      >
        ANALYTICAL · Educational simulation prototype only — no real money, brokerage execution, or investment advice.
      </footer>
    </div>
  );
};

export default SimulationsPage;
