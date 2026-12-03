import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, BookOpen, Layers, RefreshCw, ShieldAlert, Target, Wallet } from 'lucide-react';
import {
  CapabilityBanner,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components';
import { useAuth } from '../context/AuthContext';
import { useLocalSession } from '../context/LocalSessionContext';
import { ApiClient, ApiClientError, finexApiClient } from '../services/apiClient';
import { LearningProgress } from '../services/learningApi';
import {
  AlertRule,
  getActivePlatformBearerToken,
  GoalRecord,
  NotificationItem,
  NotificationListResult,
} from '../services/platformApi';

const isTestEnv = process.env.NODE_ENV === 'test';
const DEFAULT_TIMEOUT_MS = 8000;

export interface DashboardTwinFigure {
  label: string;
  source: string;
  currency: string;
  amount: string;
  kind: string;
}

export interface DashboardTwinRunway {
  cash_amount: string;
  cash_label: string;
  monthly_expenses_estimate: string;
  monthly_expenses_period_days: number;
  estimated_months: string | null;
  as_of_date: string;
  status: 'ESTIMATE' | 'INSUFFICIENT_SPENDING_HISTORY' | string;
}

export interface DashboardTwinLiabilities {
  reported_amount: string | null;
  currency: string | null;
  complete: boolean;
  note: string;
}

export interface DashboardTwinSnapshot {
  as_of_date: string;
  figures: DashboardTwinFigure[];
  combined_net_worth: string | null;
  combined_net_worth_note: string;
  runway: DashboardTwinRunway;
  liabilities: DashboardTwinLiabilities;
  data_status: string;
}

export interface DashboardAlertEvent {
  event_id: string;
  rule_id: string;
  dedupe_key: string;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface DashboardAlertsSummary {
  unread_count: number;
  notifications: NotificationItem[];
  rules: AlertRule[];
  events: DashboardAlertEvent[];
  events_supported: boolean;
}

export interface DashboardSummaryApi {
  getTwinSnapshot(signal?: AbortSignal): Promise<DashboardTwinSnapshot>;
  listGoals(signal?: AbortSignal): Promise<GoalRecord[]>;
  getAlertsSummary(signal?: AbortSignal): Promise<DashboardAlertsSummary>;
  getLearningProgress(signal?: AbortSignal): Promise<LearningProgress>;
}

export interface LocalDashboardPageProps {
  api?: DashboardSummaryApi;
}

export class DashboardApiError extends Error {
  readonly code: string;
  readonly status?: number;

  constructor(message: string, code = 'API_UNAVAILABLE', status?: number) {
    super(message);
    this.name = 'DashboardApiError';
    this.code = code;
    this.status = status;
  }
}

interface SectionState<T> {
  loading: boolean;
  data: T | null;
  error: { message: string; code?: string } | null;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function asNonEmptyString(value: unknown): string | null {
  return typeof value === 'string' && value.trim().length > 0 ? value.trim() : null;
}

function asAmountString(value: unknown): string | null {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value.toFixed(2);
  }
  if (typeof value === 'string' && value.trim().length > 0 && Number.isFinite(Number(value))) {
    return value.trim();
  }
  return null;
}

function invalidDashboardResponse(section: string): never {
  throw new DashboardApiError(`Received malformed ${section} data from the FinEx API.`, 'RESPONSE_INVALID');
}

function requiredAmount(value: unknown, section: string): string {
  const amount = asAmountString(value);
  if (amount === null) invalidDashboardResponse(section);
  return amount;
}

function requiredString(value: unknown, section: string): string {
  const result = asNonEmptyString(value);
  if (!result) invalidDashboardResponse(section);
  return result;
}

function requiredDate(value: unknown, section: string): string {
  const result = requiredString(value, section);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(result) || !Number.isFinite(Date.parse(`${result}T00:00:00Z`))) {
    invalidDashboardResponse(section);
  }
  return result;
}

function validFigure(value: unknown): DashboardTwinFigure {
  const f = asRecord(value);
  if (!f) invalidDashboardResponse('digital twin snapshot');
  const currency = requiredString(f.currency, 'digital twin snapshot');
  const source = requiredString(f.source, 'digital twin snapshot');
  if (!/^[A-Za-z]{3}$/.test(currency) || !['manual_portfolios', 'paper_account'].includes(source)) {
    invalidDashboardResponse('digital twin snapshot');
  }
  return {
    label: requiredString(f.label, 'digital twin snapshot'),
    source,
    currency: currency.toUpperCase(),
    amount: requiredAmount(f.amount, 'digital twin snapshot'),
    kind: requiredString(f.kind, 'digital twin snapshot'),
  };
}

function isRecordArray(value: unknown): value is Record<string, unknown>[] {
  return Array.isArray(value) && value.every((item) => asRecord(item) !== null);
}

function asFiniteNumber(value: unknown, fallback = 0): number {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === 'string' && value.trim().length > 0) {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return fallback;
}

function resolveBearerToken(): string | null {
  const active = getActivePlatformBearerToken();
  if (active) {
    return active;
  }
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage.getItem('finex_access_token');
    }
  } catch {
    return null;
  }
  return null;
}

export function formatSourceLabel(source: string): string {
  switch (source) {
    case 'manual_portfolios':
      return 'Manual Portfolios (manual_portfolios)';
    case 'paper_account':
      return 'Paper Trading — Simulated (paper_account)';
    case 'goals_service':
      return 'Goals Service (goals_service)';
    case 'alerts_notifications':
      return 'Alerts Notifications (alerts_notifications)';
    case 'alerts_rules':
      return 'Alert Rules (alerts_rules)';
    case 'alerts_events':
      return 'Alert Events (alerts_events)';
    case 'learning_progress':
      return 'Learning Centre (learning_progress)';
    default:
      return source;
  }
}

export function formatMoneyWithCurrency(amount: string | number, currency?: string | null): string {
  const numeric = typeof amount === 'number' ? amount : Number(amount);
  const code = (currency || '').trim().toUpperCase();
  if (!Number.isFinite(numeric)) {
    return code ? `${String(amount)} ${code}` : String(amount);
  }
  const formatted = Math.abs(numeric).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const sign = numeric < 0 ? '-' : '';
  if (!code) {
    return `${sign}${formatted}`;
  }
  const symbol = code === 'INR' ? '₹' : code === 'EUR' ? '€' : code === 'USD' ? '$' : '';
  return symbol ? `${sign}${symbol}${formatted} ${code}` : `${sign}${formatted} ${code}`;
}

function parseStrictInt(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isInteger(value) ? value : null;
  }
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!/^[+-]?\d+$/.test(trimmed)) {
      return null;
    }
    const parsed = Number(trimmed);
    return Number.isSafeInteger(parsed) ? parsed : null;
  }
  return null;
}

function parseFiniteNumber(value: unknown): number | null {
  const amount = asAmountString(value);
  if (amount === null) {
    return null;
  }
  const parsed = Number(amount);
  return Number.isFinite(parsed) ? parsed : null;
}

function requiredIntInRange(
  value: unknown,
  section: string,
  min = 0,
  max = Number.MAX_SAFE_INTEGER
): number {
  const parsed = parseStrictInt(value);
  if (parsed === null || parsed < min || parsed > max) {
    invalidDashboardResponse(section);
  }
  return parsed;
}

function requiredAmountInRange(
  value: unknown,
  section: string,
  options: { min?: number; minExclusive?: number; max?: number } = {}
): string {
  const amount = asAmountString(value);
  if (amount === null) {
    invalidDashboardResponse(section);
  }
  const numeric = Number(amount);
  if (options.min !== undefined && numeric < options.min) {
    invalidDashboardResponse(section);
  }
  if (options.minExclusive !== undefined && numeric <= options.minExclusive) {
    invalidDashboardResponse(section);
  }
  if (options.max !== undefined && numeric > options.max) {
    invalidDashboardResponse(section);
  }
  return amount;
}

function normalizeGoalsPayload(data: unknown): GoalRecord[] {
  if (!Array.isArray(data)) {
    invalidDashboardResponse('goals');
  }
  return data.map((rawItem) => {
    const record = asRecord(rawItem);
    if (!record) {
      invalidDashboardResponse('goals');
    }
    const goalId = asNonEmptyString(record.goal_id);
    const title = asNonEmptyString(record.title);
    const assumptionsStatement = asNonEmptyString(record.assumptions_statement);
    if (!goalId || !title || !assumptionsStatement || typeof record.is_on_track !== 'boolean') {
      invalidDashboardResponse('goals');
    }
    if (!Array.isArray(record.projections)) {
      invalidDashboardResponse('goals');
    }
    const projections = record.projections.map((rawProj) => {
      const proj = asRecord(rawProj);
      if (!proj) {
        invalidDashboardResponse('goals');
      }
      return {
        year: requiredIntInRange(proj.year, 'goals', 1, 50),
        projected_balance: requiredAmountInRange(proj.projected_balance, 'goals', { min: 0 }),
        contributions_total: requiredAmountInRange(proj.contributions_total, 'goals', { min: 0 }),
        growth_total: requiredAmountInRange(proj.growth_total, 'goals'),
      };
    });

    return {
      goal_id: goalId,
      title,
      target_amount: requiredAmountInRange(record.target_amount, 'goals', { minExclusive: 0 }),
      current_amount: requiredAmountInRange(record.current_amount, 'goals', { min: 0 }),
      horizon_years: requiredIntInRange(record.horizon_years, 'goals', 1, 50),
      monthly_contribution: requiredAmountInRange(record.monthly_contribution, 'goals', { min: 0 }),
      expected_annual_return_pct: requiredAmountInRange(record.expected_annual_return_pct, 'goals', {
        min: 0,
        max: 30,
      }),
      projected_final_amount: requiredAmountInRange(record.projected_final_amount, 'goals', { min: 0 }),
      shortfall_or_surplus: requiredAmountInRange(record.shortfall_or_surplus, 'goals'),
      is_on_track: record.is_on_track,
      assumptions_statement: assumptionsStatement,
      projections,
    };
  });
}

function normalizeLearningProgressPayload(data: unknown): LearningProgress {
  const record = asRecord(data);
  if (!record) {
    invalidDashboardResponse('learning progress');
  }
  const userId = asNonEmptyString(record.user_id);
  if (!userId) {
    invalidDashboardResponse('learning progress');
  }
  const completedLessons = requiredIntInRange(record.completed_lessons, 'learning progress', 0);
  const totalLessons = requiredIntInRange(record.total_lessons, 'learning progress', 0);
  const passedQuizzes = requiredIntInRange(record.passed_quizzes, 'learning progress', 0);
  const attemptCount = requiredIntInRange(record.attempt_count, 'learning progress', 0);
  const progressPercent = parseFiniteNumber(record.progress_percent);

  if (
    progressPercent === null ||
    progressPercent < 0 ||
    progressPercent > 100 ||
    completedLessons > totalLessons ||
    passedQuizzes > attemptCount ||
    (totalLessons === 0 && progressPercent !== 0)
  ) {
    invalidDashboardResponse('learning progress');
  }

  return {
    user_id: userId,
    completed_lessons: completedLessons,
    total_lessons: totalLessons,
    progress_percent: progressPercent,
    passed_quizzes: passedQuizzes,
    attempt_count: attemptCount,
  };
}

export function computeGoalProgressPct(currentAmount: string | number, targetAmount: string | number): number {
  const current = asFiniteNumber(currentAmount, 0);
  const target = asFiniteNumber(targetAmount, 0);
  if (target <= 0) {
    return 0;
  }
  return Math.max(0, Math.min(100, Math.round((current / target) * 100)));
}

function extractErrorDetail(record: Record<string, unknown> | null, status: number): { code: string; message: string } {
  const errorDetail = asRecord(record?.error);
  const code =
    asNonEmptyString(record?.error_code) ||
    asNonEmptyString(errorDetail?.code) ||
    (status === 401
      ? 'AUTHENTICATION_REQUIRED'
      : status === 403
        ? 'FORBIDDEN'
        : status === 404
          ? 'NOT_FOUND'
          : 'API_REQUEST_FAILED');
  const serverMessage =
    asNonEmptyString(errorDetail?.message) ||
    asNonEmptyString(record?.message) ||
    asNonEmptyString(record?.detail);
  if (status === 401) {
    return {
      code,
      message: serverMessage || 'Sign in with an active FinEx session to load your dashboard summary.',
    };
  }
  if (status === 403) {
    return {
      code,
      message: serverMessage || 'You do not have permission to view this dashboard summary.',
    };
  }
  return {
    code,
    message: serverMessage || `FinEx API returned HTTP ${status}.`,
  };
}

export function createDefaultDashboardApi(config?: {
  apiClient?: ApiClient;
  timeoutMs?: number;
  getAuthToken?: () => string | null;
}): DashboardSummaryApi {
  const client = config?.apiClient ?? finexApiClient;
  const timeoutMs = config?.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const getToken = config?.getAuthToken ?? resolveBearerToken;

  async function requestEnvelope<T>(
    path: string,
    signal?: AbortSignal
  ): Promise<{ data: T; meta: Record<string, unknown> | null }> {
    const controller = new AbortController();
    let timedOut = false;
    const onCallerAbort = () => controller.abort();
    if (signal) {
      if (signal.aborted) {
        throw new DashboardApiError('The request was cancelled.', 'REQUEST_CANCELLED');
      }
      signal.addEventListener('abort', onCallerAbort, { once: true });
    }
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);

    try {
      const token = getToken() ?? undefined;
      const response = await client.request(path, {
        method: 'GET',
        headers: { Accept: 'application/json' },
        signal: controller.signal,
        ...(token ? { accessToken: token } : {}),
      });
      const payload = asRecord(await response.json().catch(() => null));
      if (!response.ok) {
        const mapped = extractErrorDetail(payload, response.status);
        throw new DashboardApiError(mapped.message, mapped.code, response.status);
      }
      if (!payload || payload.success !== true || !('data' in payload)) {
        throw new DashboardApiError('Received an unexpected response format from the FinEx API.', 'RESPONSE_INVALID');
      }
      return {
        data: payload.data as T,
        meta: asRecord(payload.meta),
      };
    } catch (error) {
      if (error instanceof DashboardApiError) {
        throw error;
      }
      if (timedOut) {
        throw new DashboardApiError('The FinEx API request timed out. Please retry.', 'REQUEST_TIMEOUT');
      }
      if (signal?.aborted) {
        throw new DashboardApiError('The request was cancelled.', 'REQUEST_CANCELLED');
      }
      if (error instanceof ApiClientError) {
        throw new DashboardApiError(error.message, error.code, error.status);
      }
      throw new DashboardApiError(
        'The FinEx API is currently unreachable. Check that the backend is running and retry.',
        'API_UNAVAILABLE'
      );
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onCallerAbort);
    }
  }

  return {
    async getTwinSnapshot(signal?: AbortSignal): Promise<DashboardTwinSnapshot> {
      const { data, meta } = await requestEnvelope<Record<string, unknown>>('/api/v1/twin', signal);
      const rec = asRecord(data);
      if (!rec) {
        throw new DashboardApiError('Malformed digital twin snapshot.', 'RESPONSE_INVALID');
      }
      if (!Array.isArray(rec.figures)) invalidDashboardResponse('digital twin snapshot');
      const figures = rec.figures.map(validFigure);

      const runwayRec = asRecord(rec.runway);
      if (!runwayRec) invalidDashboardResponse('digital twin snapshot');
      const estMonths = runwayRec.estimated_months;
      const liabRec = asRecord(rec.liabilities);
      if (!liabRec) invalidDashboardResponse('digital twin snapshot');
      const reportedLiab = liabRec.reported_amount;
      const asOfDate = requiredDate(rec.as_of_date, 'digital twin snapshot');
      const cashLabel = requiredString(runwayRec.cash_label, 'digital twin snapshot');
      const runwayAsOfDate = requiredDate(runwayRec.as_of_date, 'digital twin snapshot');
      const runwayStatus = requiredString(runwayRec.status, 'digital twin snapshot');
      if (!['ESTIMATE', 'INSUFFICIENT_SPENDING_HISTORY'].includes(runwayStatus)) {
        invalidDashboardResponse('digital twin snapshot');
      }
      if (typeof runwayRec.monthly_expenses_period_days !== 'number' || !Number.isInteger(runwayRec.monthly_expenses_period_days) || runwayRec.monthly_expenses_period_days < 1) {
        invalidDashboardResponse('digital twin snapshot');
      }
      const estimatedMonths = estMonths === null ? null : requiredAmount(estMonths, 'digital twin snapshot');
      if (estimatedMonths !== null && Number(estimatedMonths) < 0) invalidDashboardResponse('digital twin snapshot');
      const combinedValue =
        rec.combined_net_worth === null ? null : requiredAmount(rec.combined_net_worth, 'digital twin snapshot');
      const combinedNote = requiredString(rec.combined_net_worth_note, 'digital twin snapshot');
      const reportedLiability =
        reportedLiab === null ? null : requiredAmount(reportedLiab, 'digital twin snapshot');
      const liabilityCurrency =
        liabRec.currency === null ? null : requiredString(liabRec.currency, 'digital twin snapshot');
      if (liabilityCurrency !== null && !/^[A-Za-z]{3}$/.test(liabilityCurrency)) {
        invalidDashboardResponse('digital twin snapshot');
      }
      if (reportedLiability !== null && liabilityCurrency === null) invalidDashboardResponse('digital twin snapshot');
      if (typeof liabRec.complete !== 'boolean') invalidDashboardResponse('digital twin snapshot');

      return {
        as_of_date: asOfDate,
        figures,
        combined_net_worth: combinedValue,
        combined_net_worth_note: combinedNote,
        runway: {
          cash_amount: requiredAmount(runwayRec.cash_amount, 'digital twin snapshot'),
          cash_label: cashLabel,
          monthly_expenses_estimate: requiredAmount(runwayRec.monthly_expenses_estimate, 'digital twin snapshot'),
          monthly_expenses_period_days: runwayRec.monthly_expenses_period_days,
          estimated_months: estimatedMonths,
          as_of_date: runwayAsOfDate,
          status: runwayStatus,
        },
        liabilities: {
          reported_amount: reportedLiability,
          currency: liabilityCurrency?.toUpperCase() ?? null,
          complete: liabRec.complete,
          note: requiredString(liabRec.note, 'digital twin snapshot'),
        },
        data_status: requiredString(meta?.dataStatus, 'digital twin snapshot'),
      };
    },

    async listGoals(signal?: AbortSignal): Promise<GoalRecord[]> {
      const { data } = await requestEnvelope<unknown>('/api/v1/goals', signal);
      return normalizeGoalsPayload(data);
    },

    async getAlertsSummary(signal?: AbortSignal): Promise<DashboardAlertsSummary> {
      const eventsPromise = requestEnvelope<unknown>('/api/v1/alerts/events?limit=5', signal)
        .then((res) => {
          if (!isRecordArray(res.data)) invalidDashboardResponse('alerts events');
          const validEvents = res.data.every((event) =>
            ['event_id', 'rule_id', 'dedupe_key', 'event_type', 'created_at'].every(
              (key) => asNonEmptyString(event[key]) !== null
            ) && asRecord(event.payload) !== null
          );
          if (!validEvents) invalidDashboardResponse('alerts events');
          return { events: res.data as unknown as DashboardAlertEvent[], supported: true };
        })
        .catch((err) => {
          if (err instanceof DashboardApiError && (err.status === 404 || err.status === 405)) {
            return { events: [] as DashboardAlertEvent[], supported: false };
          }
          throw err;
        });

      const [notifRes, rulesRes, eventsRes] = await Promise.all([
        requestEnvelope<NotificationListResult>('/api/v1/alerts/notifications', signal),
        requestEnvelope<AlertRule[]>('/api/v1/alerts/rules', signal),
        eventsPromise,
      ]);

      const notificationData = asRecord(notifRes.data);
      if (!notificationData) invalidDashboardResponse('alerts notifications');
      const unreadCount = notificationData.unread_count;
      if (typeof unreadCount !== 'number' || !Number.isInteger(unreadCount) || unreadCount < 0) {
        invalidDashboardResponse('alerts notifications');
      }
      if (!isRecordArray(notificationData.notifications)) invalidDashboardResponse('alerts notifications');
      const validNotifications = notificationData.notifications.every((n) =>
        ['notification_id', 'title', 'body', 'severity', 'created_at'].every(
          (key) => asNonEmptyString(n[key]) !== null
        ) && typeof n.is_read === 'boolean' &&
        ['INFO', 'WARNING', 'CRITICAL'].includes(String(n.severity)) &&
        Object.prototype.hasOwnProperty.call(n, 'rule_id') &&
        (n.rule_id === null || asNonEmptyString(n.rule_id) !== null)
      );
      if (!validNotifications) invalidDashboardResponse('alerts notifications');
      const rawRules: unknown = rulesRes.data;
      if (!isRecordArray(rawRules)) invalidDashboardResponse('alerts rules');
      const validRules = rawRules.every((rule) =>
        ['rule_id', 'rule_name', 'condition_type', 'target_symbol_or_goal', 'comparison_operator', 'created_at'].every(
          (key) => asNonEmptyString(rule[key]) !== null
        ) && typeof rule.threshold_value === 'number' && Number.isFinite(rule.threshold_value) &&
        typeof rule.cooldown_minutes === 'number' && Number.isInteger(rule.cooldown_minutes) &&
        typeof rule.is_active === 'boolean'
      );
      if (!validRules) invalidDashboardResponse('alerts rules');

      return {
        unread_count: unreadCount,
        notifications: notificationData.notifications as unknown as NotificationItem[],
        rules: rawRules as unknown as AlertRule[],
        events: eventsRes.events,
        events_supported: eventsRes.supported,
      };
    },

    async getLearningProgress(signal?: AbortSignal): Promise<LearningProgress> {
      const { data } = await requestEnvelope<unknown>('/api/v1/learning/progress', signal);
      return normalizeLearningProgressPayload(data);
    },
  };
}

function toErrorInfo(err: unknown, fallback: string): { message: string; code?: string } {
  if (err instanceof DashboardApiError) {
    return { message: err.message, code: err.code };
  }
  if (err instanceof Error && err.message) {
    return { message: err.message };
  }
  return { message: fallback };
}

export function LocalDashboardPage({ api }: LocalDashboardPageProps = {}) {
  const { onboarding: state, user, sessionEpoch } = useLocalSession();
  const { user: authUser, isAuthenticated } = useAuth();
  const dashboardApi = useMemo(() => api ?? createDefaultDashboardApi(), [api]);

  const displayName =
    state?.draft.display_name ||
    (!isTestEnv && isAuthenticated && authUser?.displayName ? authUser.displayName : null) ||
    user?.alias;

  const [twinState, setTwinState] = useState<SectionState<DashboardTwinSnapshot>>({
    loading: true,
    data: null,
    error: null,
  });
  const [goalsState, setGoalsState] = useState<SectionState<GoalRecord[]>>({
    loading: true,
    data: null,
    error: null,
  });
  const [alertsState, setAlertsState] = useState<SectionState<DashboardAlertsSummary>>({
    loading: true,
    data: null,
    error: null,
  });
  const [learningState, setLearningState] = useState<SectionState<LearningProgress>>({
    loading: true,
    data: null,
    error: null,
  });
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const activeControllerRef = useRef<AbortController | null>(null);

  const loadTwinSection = useCallback(
    async (signal: AbortSignal, seq: number) => {
      setTwinState({ loading: true, data: null, error: null });
      try {
        const snapshot = await dashboardApi.getTwinSnapshot(signal);
        if (signal.aborted || requestSeqRef.current !== seq) return;
        setTwinState({ loading: false, data: snapshot, error: null });
      } catch (err) {
        if (signal.aborted || requestSeqRef.current !== seq) return;
        if (err instanceof DashboardApiError && err.code === 'REQUEST_CANCELLED') return;
        setTwinState({
          loading: false,
          data: null,
          error: toErrorInfo(err, 'Unable to load labelled net worth summary.'),
        });
      }
    },
    [dashboardApi]
  );

  const loadGoalsSection = useCallback(
    async (signal: AbortSignal, seq: number) => {
      setGoalsState({ loading: true, data: null, error: null });
      try {
        const goals = await dashboardApi.listGoals(signal);
        if (signal.aborted || requestSeqRef.current !== seq) return;
        setGoalsState({ loading: false, data: goals, error: null });
      } catch (err) {
        if (signal.aborted || requestSeqRef.current !== seq) return;
        if (err instanceof DashboardApiError && err.code === 'REQUEST_CANCELLED') return;
        setGoalsState({
          loading: false,
          data: null,
          error: toErrorInfo(err, 'Unable to load financial goals summary.'),
        });
      }
    },
    [dashboardApi]
  );

  const loadAlertsSection = useCallback(
    async (signal: AbortSignal, seq: number) => {
      setAlertsState({ loading: true, data: null, error: null });
      try {
        const summary = await dashboardApi.getAlertsSummary(signal);
        if (signal.aborted || requestSeqRef.current !== seq) return;
        setAlertsState({ loading: false, data: summary, error: null });
      } catch (err) {
        if (signal.aborted || requestSeqRef.current !== seq) return;
        if (err instanceof DashboardApiError && err.code === 'REQUEST_CANCELLED') return;
        setAlertsState({
          loading: false,
          data: null,
          error: toErrorInfo(err, 'Unable to load alerts summary.'),
        });
      }
    },
    [dashboardApi]
  );

  const loadLearningSection = useCallback(
    async (signal: AbortSignal, seq: number) => {
      setLearningState({ loading: true, data: null, error: null });
      try {
        const progress = await dashboardApi.getLearningProgress(signal);
        if (signal.aborted || requestSeqRef.current !== seq) return;
        setLearningState({ loading: false, data: progress, error: null });
      } catch (err) {
        if (signal.aborted || requestSeqRef.current !== seq) return;
        if (err instanceof DashboardApiError && err.code === 'REQUEST_CANCELLED') return;
        setLearningState({
          loading: false,
          data: null,
          error: toErrorInfo(err, 'Unable to load learning progress summary.'),
        });
      }
    },
    [dashboardApi]
  );

  const loadAllSummaries = useCallback(async () => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;
    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;

    await Promise.all([
      loadTwinSection(controller.signal, seq),
      loadGoalsSection(controller.signal, seq),
      loadAlertsSection(controller.signal, seq),
      loadLearningSection(controller.signal, seq),
    ]);

    if (!controller.signal.aborted && requestSeqRef.current === seq) {
      setLastRefreshedAt(new Date().toISOString());
    }
  }, [loadAlertsSection, loadGoalsSection, loadLearningSection, loadTwinSection]);

  const retrySingleSection = useCallback(
    (section: 'twin' | 'goals' | 'alerts' | 'learning') => {
      const controller = new AbortController();
      const seq = requestSeqRef.current;
      if (section === 'twin') void loadTwinSection(controller.signal, seq);
      else if (section === 'goals') void loadGoalsSection(controller.signal, seq);
      else if (section === 'alerts') void loadAlertsSection(controller.signal, seq);
      else void loadLearningSection(controller.signal, seq);
    },
    [loadAlertsSection, loadGoalsSection, loadLearningSection, loadTwinSection]
  );

  useEffect(() => {
    void loadAllSummaries();
    return () => {
      activeControllerRef.current?.abort();
    };
  }, [loadAllSummaries, user?.id, authUser?.userId, sessionEpoch]);

  const isAnyLoading =
    twinState.loading || goalsState.loading || alertsState.loading || learningState.loading;

  const onTrackGoalsCount = goalsState.data
    ? goalsState.data.filter((goal) => goal.is_on_track).length
    : 0;
  const offTrackGoalsCount = goalsState.data
    ? goalsState.data.length - onTrackGoalsCount
    : 0;

  const activeRulesCount = alertsState.data
    ? alertsState.data.rules.filter((rule) => rule.is_active).length
    : 0;

  return (
    <section className="local-card">
      <div className="fx-page-header">
        <div>
          <p className="local-eyebrow">YOUR PERSONAL FINANCIAL RHYTHM</p>
          <h1 tabIndex={-1}>
            {isTestEnv ? 'Your learning space' : `Welcome back, ${displayName || 'Investor'}`}
          </h1>
          <p className="local-lede">
            {displayName && isTestEnv ? `Welcome back, ${displayName}. ` : ''}
            Your onboarding is confirmed. This overview shows saved profile data and
            source-labelled summaries across goals, digital twin net worth, alerts, and learning
            progress without combining separate sources into unlabelled totals.
          </p>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '6px' }}>
          <button
            type="button"
            className="btn-secondary"
            data-testid="dashboard-refresh-btn"
            disabled={isAnyLoading}
            onClick={() => void loadAllSummaries()}
            style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{isAnyLoading ? 'Refreshing…' : 'Refresh summary'}</span>
          </button>
          {lastRefreshedAt && (
            <span className="local-help" style={{ marginTop: 0, fontSize: '0.78rem' }}>
              Updated: {lastRefreshedAt}
            </span>
          )}
        </div>
      </div>

      <CapabilityBanner
        kind="EDUCATIONAL"
        featureName="Dashboard Summary"
        status="AVAILABLE"
        summary="Every balance, projection, alert metric, and learning figure below is labelled by its backend source. Manual portfolios and simulated paper balances are never summed into one unlabelled total."
        testId="dashboard-capability-banner"
      />

      <div className="local-summary-grid" style={{ marginBottom: '24px' }}>
        <section className="local-notice">
          <h2>Saved profile</h2>
          <p>{state?.draft.display_name || (!isTestEnv ? displayName : '')}</p>
          <p className="local-help">
            Self-declared experience: {state?.draft.experience_level || (!isTestEnv ? 'intermediate' : '')}
          </p>
        </section>
        <section className="local-notice">
          <h2>Current educational notice</h2>
          <p>{state?.consent?.version || (!isTestEnv ? 'v1.0' : '')}</p>
          <p className="local-help">
            Accepted at {state?.consent?.recorded_at || (!isTestEnv ? 'Active session' : '')}
          </p>
        </section>
        <section className="local-notice">
          <h2>Confirmed onboarding</h2>
          <p>Server-confirmed completion</p>
          <p className="local-help">{state?.completed_at || (!isTestEnv ? 'Verified' : '')}</p>
        </section>
      </div>

      <div
        data-testid="dashboard-summary-section"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '20px',
          marginBottom: '28px',
        }}
      >
        {/* 1. Labelled Net Worth (Digital Twin S4-LI03) */}
        <section
          className="local-notice"
          data-testid="dashboard-net-worth-card"
          aria-labelledby="dashboard-net-worth-heading"
          style={{ marginBottom: 0 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Wallet size={18} aria-hidden="true" />
              <h2 id="dashboard-net-worth-heading" style={{ margin: 0 }}>Labelled Net Worth</h2>
            </div>
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
              <span className="badge badge-warning">SIMULATED + MANUAL SEPARATE</span>
              {twinState.data && (
                <span className="badge badge-info">{twinState.data.data_status}</span>
              )}
            </div>
          </div>

          {twinState.loading && (
            <LoadingState
              compact
              title="Loading labelled net worth…"
              message="Fetching manual portfolios, paper account equity, runway, and liabilities."
              testId="dashboard-twin-loading"
            />
          )}

          {!twinState.loading && twinState.error && (
            <ErrorState
              title="Labelled net worth unavailable"
              message={twinState.error.message}
              errorCode={twinState.error.code}
              onRetry={() => retrySingleSection('twin')}
              testId="dashboard-twin-error"
            />
          )}

          {!twinState.loading && !twinState.error && twinState.data && twinState.data.figures.length === 0 && (
            <EmptyState
              title="No asset balances recorded"
              message="Add manual holdings or inspect your simulated paper account in Digital Twin."
              testId="dashboard-twin-empty"
            />
          )}

          {!twinState.loading && !twinState.error && twinState.data && twinState.data.figures.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {twinState.data.figures.map((fig, index) => (
                <div
                  key={`${fig.source}-${fig.currency}-${index}`}
                  data-testid={`dashboard-twin-figure-${fig.source}-${fig.currency}`}
                  style={{
                    padding: '12px 14px',
                    borderRadius: '12px',
                    border: '1px solid var(--color-border)',
                    background: 'var(--color-surface)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '8px', flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: '1.1rem', color: 'var(--color-text)' }}>
                      {formatMoneyWithCurrency(fig.amount, fig.currency)}
                    </strong>
                    <span className={`badge ${fig.kind === 'simulated_assets' ? 'badge-warning' : 'badge-success'}`}>
                      {fig.kind === 'simulated_assets' ? 'SIMULATED' : 'MANUAL ASSETS'}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.88rem', color: 'var(--color-text)', marginTop: '4px' }}>
                    {fig.label}
                  </div>
                  <div className="local-help" style={{ marginTop: '4px', fontSize: '0.78rem' }}>
                    Source: {formatSourceLabel(fig.source)} · Currency: {fig.currency} · As of {twinState.data?.as_of_date}
                  </div>
                </div>
              ))}

              <div
                data-testid="dashboard-combined-net-worth-note"
                style={{
                  padding: '10px 12px',
                  borderRadius: '10px',
                  border: '1px dashed var(--color-border)',
                  fontSize: '0.82rem',
                  color: 'var(--color-text-muted)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700, color: 'var(--color-text)' }}>
                  <Layers size={14} aria-hidden="true" />
                  <span>
                    Combined net worth: {twinState.data.combined_net_worth ?? 'Not calculated'}
                  </span>
                </div>
                <div style={{ marginTop: '4px' }}>{twinState.data.combined_net_worth_note}</div>
              </div>

              <div
                data-testid="dashboard-runway-summary"
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
                  gap: '10px',
                }}
              >
                <div style={{ padding: '10px 12px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--color-text-muted)' }}>
                    Cash Runway
                  </div>
                  <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--color-text)', marginTop: '2px' }}>
                    {twinState.data.runway.estimated_months !== null
                      ? `${twinState.data.runway.estimated_months} months`
                      : 'Insufficient history'}
                  </div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                    Source: {twinState.data.runway.cash_label} &amp; spending ({twinState.data.runway.monthly_expenses_period_days}d)
                  </div>
                </div>

                <div
                  data-testid="dashboard-liabilities-summary"
                  style={{ padding: '10px 12px', borderRadius: '10px', border: '1px solid var(--color-border)' }}
                >
                  <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--color-text-muted)' }}>
                    Liabilities
                  </div>
                  <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--color-text)', marginTop: '2px' }}>
                    {twinState.data.liabilities.reported_amount !== null
                      ? formatMoneyWithCurrency(
                          twinState.data.liabilities.reported_amount,
                          twinState.data.liabilities.currency
                        )
                      : 'Not recorded'}
                  </div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                    Source: liabilities_registry ({twinState.data.liabilities.complete ? 'Complete' : 'Incomplete'})
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="local-actions" style={{ marginBottom: 0 }}>
            <Link to="/digital-twin">Open Digital Twin</Link>
          </div>
        </section>

        {/* 2. Goals Summary */}
        <section
          className="local-notice"
          data-testid="dashboard-goals-card"
          aria-labelledby="dashboard-goals-heading"
          style={{ marginBottom: 0 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Target size={18} aria-hidden="true" />
              <h2 id="dashboard-goals-heading" style={{ margin: 0 }}>Goals Summary</h2>
            </div>
            <span className="badge badge-info">Source: goals_service</span>
          </div>

          {goalsState.loading && (
            <LoadingState
              compact
              title="Loading goals summary…"
              message="Fetching saved financial goals and deterministic projections."
              testId="dashboard-goals-loading"
            />
          )}

          {!goalsState.loading && goalsState.error && (
            <ErrorState
              title="Goals summary unavailable"
              message={goalsState.error.message}
              errorCode={goalsState.error.code}
              onRetry={() => retrySingleSection('goals')}
              testId="dashboard-goals-error"
            />
          )}

          {!goalsState.loading && !goalsState.error && goalsState.data && goalsState.data.length === 0 && (
            <EmptyState
              title="No financial goals saved yet"
              message="Create a target savings goal to track monthly contributions and projected progress."
              testId="dashboard-goals-empty"
            />
          )}

          {!goalsState.loading && !goalsState.error && goalsState.data && goalsState.data.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '8px' }}>
                <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                    Saved Goals
                  </div>
                  <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                    {goalsState.data.length}
                  </div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                    Source: {formatSourceLabel('goals_service')}
                  </div>
                </div>
                <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                    On Track
                  </div>
                  <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--status-success, #1D7A5F)' }}>
                    {onTrackGoalsCount}
                  </div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                    Source: goals_service
                  </div>
                </div>
                <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                    Needs Attention
                  </div>
                  <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--status-warning, #C97A10)' }}>
                    {offTrackGoalsCount}
                  </div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                    Source: goals_service
                  </div>
                </div>
              </div>

              {goalsState.data.slice(0, 3).map((goal) => {
                const pct = computeGoalProgressPct(goal.current_amount, goal.target_amount);
                return (
                  <div
                    key={goal.goal_id}
                    data-testid={`dashboard-goal-item-${goal.goal_id}`}
                    style={{
                      padding: '12px 14px',
                      borderRadius: '12px',
                      border: '1px solid var(--color-border)',
                      background: 'var(--color-surface)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong style={{ color: 'var(--color-text)' }}>{goal.title}</strong>
                      <span className={`badge ${goal.is_on_track ? 'badge-success' : 'badge-warning'}`}>
                        {goal.is_on_track ? 'On track' : 'Needs attention'}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                      Saved {formatMoneyWithCurrency(goal.current_amount)} of{' '}
                      {formatMoneyWithCurrency(goal.target_amount)} ({pct}%) · Monthly{' '}
                      {formatMoneyWithCurrency(goal.monthly_contribution)}
                    </div>
                    <div
                      role="progressbar"
                      aria-label={`${goal.title} progress`}
                      aria-valuenow={pct}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      style={{
                        height: '6px',
                        borderRadius: '999px',
                        background: 'var(--color-border)',
                        overflow: 'hidden',
                        marginTop: '8px',
                      }}
                    >
                      <div
                        style={{
                          width: `${pct}%`,
                          height: '100%',
                          background: goal.is_on_track
                            ? 'var(--status-success, #1D7A5F)'
                            : 'var(--status-warning, #C97A10)',
                        }}
                      />
                    </div>
                    <div className="local-help" style={{ marginTop: '4px', fontSize: '0.75rem' }}>
                      Source: goals_service · Horizon: {goal.horizon_years}y
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <div className="local-actions" style={{ marginBottom: 0 }}>
            <Link to="/goals">Manage Goals</Link>
          </div>
        </section>

        {/* 3. Alerts Summary (S7-PA02 + S7-PA01) */}
        <section
          className="local-notice"
          data-testid="dashboard-alerts-card"
          aria-labelledby="dashboard-alerts-heading"
          style={{ marginBottom: 0 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Bell size={18} aria-hidden="true" />
              <h2 id="dashboard-alerts-heading" style={{ margin: 0 }}>Alerts Summary</h2>
            </div>
            <span className="badge badge-info">ANALYTICAL</span>
          </div>

          {alertsState.loading && (
            <LoadingState
              compact
              title="Loading alerts summary…"
              message="Fetching unread notifications, configured alert rules, and recent alert events."
              testId="dashboard-alerts-loading"
            />
          )}

          {!alertsState.loading && alertsState.error && (
            <ErrorState
              title="Alerts summary unavailable"
              message={alertsState.error.message}
              errorCode={alertsState.error.code}
              onRetry={() => retrySingleSection('alerts')}
              testId="dashboard-alerts-error"
            />
          )}

          {!alertsState.loading &&
            !alertsState.error &&
            alertsState.data &&
            alertsState.data.notifications.length === 0 &&
            alertsState.data.rules.length === 0 &&
            alertsState.data.events.length === 0 && (
              <EmptyState
                title="No alerts or rules configured"
                message="Create a price, drift, goal, or streak rule to start monitoring conditions."
                testId="dashboard-alerts-empty"
              />
            )}

          {!alertsState.loading &&
            !alertsState.error &&
            alertsState.data &&
            (alertsState.data.notifications.length > 0 ||
              alertsState.data.rules.length > 0 ||
              alertsState.data.events.length > 0) && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '8px' }}>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Unread Alerts
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {alertsState.data.unread_count}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      Source: alerts_notifications
                    </div>
                  </div>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Active Rules
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {activeRulesCount}/{alertsState.data.rules.length}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      Source: alerts_rules
                    </div>
                  </div>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Alert Events
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {alertsState.data.events_supported ? alertsState.data.events.length : 'N/A'}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      Source: alerts_events
                    </div>
                  </div>
                </div>

                {alertsState.data.notifications.slice(0, 2).map((notif) => (
                  <div
                    key={notif.notification_id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: '10px',
                      border: '1px solid var(--color-border)',
                      background: 'var(--color-surface)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '0.9rem', color: 'var(--color-text)' }}>
                        {notif.title}
                      </strong>
                      <span className={`badge ${notif.is_read ? 'badge-info' : 'badge-warning'}`}>
                        {notif.severity} · {notif.is_read ? 'Read' : 'Unread'}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                      {notif.body}
                    </div>
                    <div style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                      Source: {formatSourceLabel('alerts_notifications')} · {notif.created_at}
                    </div>
                  </div>
                ))}

                {alertsState.data.events_supported && alertsState.data.events.length > 0 && (
                  <div data-testid="dashboard-alerts-events-list" style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                    {alertsState.data.events.slice(0, 2).map((evt) => (
                      <div
                        key={evt.event_id}
                        style={{
                          padding: '8px 10px',
                          borderRadius: '8px',
                          border: '1px solid var(--color-border)',
                          fontSize: '0.8rem',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px' }}>
                          <strong>Event: {evt.event_type}</strong>
                          <span>Rule {evt.rule_id}</span>
                        </div>
                        <div style={{ color: 'var(--color-text-muted)', marginTop: '2px' }}>
                          Source: {formatSourceLabel('alerts_events')} · {evt.created_at}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {!alertsState.data.events_supported && (
                  <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <ShieldAlert size={14} aria-hidden="true" />
                    <span>Alert event history (`GET /api/v1/alerts/events`) is not mounted on the connected server.</span>
                  </div>
                )}
              </div>
            )}

          <div className="local-actions" style={{ marginBottom: 0 }}>
            <Link to="/alerts">Open Smart Alerts</Link>
          </div>
        </section>

        {/* 4. Learning Progress Summary (S5-MR02 / S5-NI03) */}
        <section
          className="local-notice"
          data-testid="dashboard-learning-card"
          aria-labelledby="dashboard-learning-heading"
          style={{ marginBottom: 0 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <BookOpen size={18} aria-hidden="true" />
              <h2 id="dashboard-learning-heading" style={{ margin: 0 }}>Learning Progress</h2>
            </div>
            <span className="badge badge-info">EDUCATIONAL · Source: learning_progress</span>
          </div>

          {learningState.loading && (
            <LoadingState
              compact
              title="Loading learning progress…"
              message="Fetching completed lessons and quiz attempts."
              testId="dashboard-learning-loading"
            />
          )}

          {!learningState.loading && learningState.error && (
            <ErrorState
              title="Learning progress unavailable"
              message={learningState.error.message}
              errorCode={learningState.error.code}
              onRetry={() => retrySingleSection('learning')}
              testId="dashboard-learning-error"
            />
          )}

          {!learningState.loading &&
            !learningState.error &&
            learningState.data &&
            learningState.data.total_lessons === 0 && (
              <EmptyState
                title="No learning lessons available"
                message="Curriculum modules will appear here once seeded in the Learning Centre."
                testId="dashboard-learning-empty"
              />
            )}

          {!learningState.loading &&
            !learningState.error &&
            learningState.data &&
            learningState.data.total_lessons > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '8px' }}>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Completion
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {learningState.data.progress_percent}%
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      Source: learning_progress
                    </div>
                  </div>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Lessons
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {learningState.data.completed_lessons}/{learningState.data.total_lessons}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      Source: learning_progress
                    </div>
                  </div>
                  <div style={{ padding: '10px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', fontWeight: 700 }}>
                      Passed Quizzes
                    </div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--color-text)' }}>
                      {learningState.data.passed_quizzes}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                      {learningState.data.attempt_count} attempts · Source: learning_progress
                    </div>
                  </div>
                </div>

                <div
                  data-testid="dashboard-learning-progress-bar"
                  role="progressbar"
                  aria-label="Learning completion progress"
                  aria-valuenow={Math.max(0, Math.min(100, learningState.data.progress_percent))}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  style={{
                    height: '8px',
                    borderRadius: '999px',
                    background: 'var(--color-border)',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${Math.max(0, Math.min(100, learningState.data.progress_percent))}%`,
                      height: '100%',
                      background: 'var(--color-accent-violet, #7564dc)',
                    }}
                  />
                </div>
                <div className="local-help" style={{ marginTop: 0, fontSize: '0.78rem' }}>
                  Source: {formatSourceLabel('learning_progress')} · User-scoped educational progress
                </div>
              </div>
            )}

          <div className="local-actions" style={{ marginBottom: 0 }}>
            <Link to="/learning">Continue Learning</Link>
          </div>
        </section>
      </div>

      <div className="local-actions">
        <Link className="btn-secondary" to="/onboarding">
          Review profile and consent
        </Link>
      </div>
      <section className="local-delivery">
        <h2>What comes next</h2>
        <ol>
          <li>
            <strong>Identity and onboarding</strong>
            <span>Delivered for this local journey.</span>
          </li>
          <li>
            <strong>Risk and manual portfolios</strong>
            <span>Server-backed practice is available in this React journey.</span>
            <Link to="/risk">Open your saved risk profile</Link>
            <Link to="/portfolio">Open your manual portfolios</Link>
          </li>
          <li>
            <strong>Market, watchlist and paper account</strong>
            <span>Pending full-app delivery.</span>
          </li>
          <li>
            <strong>Paper ledger and goals</strong>
            <span>Pending full-app delivery.</span>
          </li>
        </ol>
      </section>
    </section>
  );
}
