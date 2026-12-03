import { ApiClient, ApiClientError, finexApiClient } from './apiClient';
import { getActiveAuthSession } from './authService';

// Kept in memory only for the active local persona session; never persisted to browser storage.
let activeLocalSessionToken: string | null = null;
let latestUnreadNotificationCount: number | null = null;
const unreadNotificationListeners = new Set<(count: number | null) => void>();

export function getLatestUnreadNotificationCount(): number | null {
  return latestUnreadNotificationCount;
}

export function setLatestUnreadNotificationCount(count: number | null): void {
  const normalized = typeof count === 'number' && Number.isFinite(count) ? Math.max(0, Math.floor(count)) : null;
  if (latestUnreadNotificationCount === normalized) {
    return;
  }
  latestUnreadNotificationCount = normalized;
  unreadNotificationListeners.forEach((listener) => {
    listener(latestUnreadNotificationCount);
  });
}

export function subscribeUnreadNotificationCount(
  listener: (count: number | null) => void
): () => void {
  unreadNotificationListeners.add(listener);
  return () => {
    unreadNotificationListeners.delete(listener);
  };
}

export function setActiveLocalSessionToken(token: string | null): void {
  if (activeLocalSessionToken !== token) {
    setLatestUnreadNotificationCount(null);
  }
  activeLocalSessionToken = token;
}

export function getActivePlatformBearerToken(): string | null {
  return getActiveAuthSession()?.access_token ?? activeLocalSessionToken;
}

export interface GoalProjection {
  year: number;
  projected_balance: string | number;
  contributions_total: string | number;
  growth_total: string | number;
}

export interface GoalRecord {
  goal_id: string;
  title: string;
  target_amount: string | number;
  current_amount: string | number;
  horizon_years: number;
  monthly_contribution: string | number;
  expected_annual_return_pct: string | number;
  projected_final_amount: string | number;
  shortfall_or_surplus: string | number;
  is_on_track: boolean;
  assumptions_statement: string;
  projections: GoalProjection[];
}

export interface GoalCreateInput {
  title: string;
  target_amount: number;
  current_amount: number;
  horizon_years: number;
  monthly_contribution: number;
  expected_annual_return_pct: number;
}

export type AlertConditionType =
  | 'PRICE_THRESHOLD'
  | 'PCT_CHANGE'
  | 'CONCENTRATION_LIMIT'
  | 'GOAL_OFF_TRACK';

export type ComparisonOperator = 'GT' | 'LT' | 'GTE' | 'LTE' | 'EQ';

export interface AlertRuleCreateInput {
  rule_name: string;
  condition_type: AlertConditionType;
  target_symbol_or_goal: string;
  comparison_operator: ComparisonOperator;
  threshold_value: number;
  cooldown_minutes: number;
}

export interface AlertRulePatchInput {
  rule_name?: string;
  condition_type?: AlertConditionType;
  target_symbol_or_goal?: string;
  comparison_operator?: ComparisonOperator;
  threshold_value?: number;
  cooldown_minutes?: number;
  is_active?: boolean;
}

export interface AlertRule {
  rule_id: string;
  rule_name: string;
  condition_type: AlertConditionType | string;
  target_symbol_or_goal: string;
  comparison_operator: ComparisonOperator | string;
  threshold_value: number;
  cooldown_minutes: number;
  is_active: boolean;
  created_at: string;
}

export interface NotificationItem {
  notification_id: string;
  rule_id: string | null;
  title: string;
  body: string;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  created_at: string;
  is_read: boolean;
}

export interface NotificationListResult {
  unread_count: number;
  notifications: NotificationItem[];
}

export interface NotificationPreferences {
  in_app_enabled: boolean;
  push_enabled: boolean;
  email_enabled: boolean;
  updated_at: string;
}

export interface NotificationPreferencesPatchInput {
  in_app_enabled?: boolean;
  push_enabled?: boolean;
  email_enabled?: boolean;
}

export type AlertEventType = 'price' | 'drift' | 'goal' | 'streak';

export interface AlertEvent {
  event_id: string;
  rule_id: string;
  dedupe_key: string;
  event_type: AlertEventType | string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface FeatureFlagStatus {
  flag_key: string;
  description: string;
  enabled: boolean;
  owner: string;
  safe_fallback: string;
}

export interface DependencyHealth {
  name: string;
  status: 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE';
  latency_ms: number;
  message?: string | null;
}

export interface SystemObservabilityReport {
  environment: string;
  app_version: string;
  uptime_seconds: number;
  healthy: boolean;
  active_feature_flags: FeatureFlagStatus[];
  dependencies: DependencyHealth[];
  error_rate_p95_ms: number;
  rollback_target_sha: string;
}

export interface ReleasePreflightCheck {
  release_tag: string;
  commit_sha: string;
  migrations_single_headed: boolean;
  security_scan_clean: boolean;
  ai_safety_eval_passed: boolean;
  accessibility_pass_rate_pct: number;
  anand_uat_approved: boolean;
  ready_for_promotion: boolean;
}

export interface CapabilitiesSummary {
  mounted: boolean;
  capabilities: Record<string, boolean>;
}

export type SentimentLabel = 'positive' | 'negative' | 'neutral';

export interface NewsSentiment {
  label: SentimentLabel;
  model_version: string;
  scored_at: string;
  is_informational: true;
  disclaimer: string;
}

export interface NewsArticleItem {
  article_id: string;
  title: string;
  summary: string | null;
  url: string;
  source: string;
  ticker: string | null;
  published_at: string;
  sentiment: NewsSentiment | null;
}

export interface NewsPageResult {
  items: NewsArticleItem[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface TickerSentimentQueryOptions {
  sentiment?: SentimentLabel;
  page?: number;
  pageSize?: number;
}

export interface NewsQueryOptions extends TickerSentimentQueryOptions {
  ticker?: string;
}

export class PlatformApiError extends Error {
  readonly code: string;
  readonly status?: number;

  constructor(message: string, code = 'API_UNAVAILABLE', status?: number) {
    super(message);
    this.name = 'PlatformApiError';
    this.code = code;
    this.status = status;
  }
}

export interface PlatformApiClient {
  getCapabilities(signal?: AbortSignal): Promise<CapabilitiesSummary>;
  listGoals(signal?: AbortSignal): Promise<GoalRecord[]>;
  createGoal(input: GoalCreateInput, signal?: AbortSignal): Promise<GoalRecord>;
  getGoal(goalId: string, signal?: AbortSignal): Promise<GoalRecord>;
  listAlertRules(signal?: AbortSignal): Promise<AlertRule[]>;
  createAlertRule(input: AlertRuleCreateInput, signal?: AbortSignal): Promise<AlertRule>;
  updateAlertRule?(
    ruleId: string,
    patch: AlertRulePatchInput,
    signal?: AbortSignal
  ): Promise<AlertRule>;
  deleteAlertRule(ruleId: string, signal?: AbortSignal): Promise<{ rule_id: string; deleted: boolean }>;
  listNotifications(signal?: AbortSignal): Promise<NotificationListResult>;
  markNotificationRead(notifId: string, signal?: AbortSignal): Promise<NotificationItem>;
  getNotificationPreferences?(signal?: AbortSignal): Promise<NotificationPreferences>;
  updateNotificationPreferences?(
    patch: NotificationPreferencesPatchInput,
    signal?: AbortSignal
  ): Promise<NotificationPreferences>;
  listAlertEvents?(
    options?: { limit?: number; ruleId?: string },
    signal?: AbortSignal
  ): Promise<AlertEvent[]>;
  getObservability(signal?: AbortSignal): Promise<SystemObservabilityReport>;
  listFlags(signal?: AbortSignal): Promise<FeatureFlagStatus[]>;
  toggleFlag(flagKey: string, enabled: boolean, signal?: AbortSignal): Promise<FeatureFlagStatus>;
  getPreflight(signal?: AbortSignal): Promise<ReleasePreflightCheck>;
  listNews?(options?: NewsQueryOptions, signal?: AbortSignal): Promise<NewsPageResult>;
  listTickerSentiment?(
    ticker: string,
    options?: TickerSentimentQueryOptions,
    signal?: AbortSignal
  ): Promise<NewsPageResult>;
}

export interface PlatformApiConfig {
  apiClient?: ApiClient;
  timeoutMs?: number;
  getAuthToken?: () => string | null;
  syncUnreadIndicator?: boolean;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

const VALID_NEWS_TICKER_RE = /^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$/;
const VALID_SENTIMENT_LABELS: ReadonlySet<string> = new Set<SentimentLabel>([
  'positive',
  'negative',
  'neutral',
]);

export function normalizeNewsTicker(rawTicker: string): string {
  const normalized = rawTicker.trim().toUpperCase();
  if (!VALID_NEWS_TICKER_RE.test(normalized)) {
    throw new PlatformApiError(
      'Enter a valid ticker symbol (letters, numbers, dot, or hyphen; up to 32 characters).',
      'VALIDATION_ERROR'
    );
  }
  return normalized;
}

function parseNonNegativeInt(value: unknown): number | null {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) {
    return null;
  }
  return value;
}

function parseNewsSentiment(raw: unknown): NewsSentiment | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const rec = asRecord(raw);
  if (!rec) {
    throw new PlatformApiError(
      'Received malformed sentiment payload from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }
  const rawLabel = typeof rec.label === 'string' ? rec.label.trim().toLowerCase() : '';
  if (!VALID_SENTIMENT_LABELS.has(rawLabel)) {
    throw new PlatformApiError(
      'Received an unsupported sentiment classification from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }
  if (rec.is_informational !== true) {
    throw new PlatformApiError(
      'News sentiment payload is missing its informational classification flag.',
      'RESPONSE_INVALID'
    );
  }
  if (typeof rec.model_version !== 'string' || !rec.model_version.trim()) {
    throw new PlatformApiError(
      'Received malformed sentiment model metadata from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }
  if (typeof rec.scored_at !== 'string' || !rec.scored_at.trim()) {
    throw new PlatformApiError(
      'Received malformed sentiment timestamp from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }
  const disclaimer =
    typeof rec.disclaimer === 'string' && rec.disclaimer.trim()
      ? rec.disclaimer.trim()
      : 'Informational sentiment classification derived from automated text analysis. Does not constitute investment advice.';

  return {
    label: rawLabel as SentimentLabel,
    model_version: rec.model_version.trim(),
    scored_at: rec.scored_at.trim(),
    is_informational: true,
    disclaimer,
  };
}

export function parseNewsPageResult(raw: unknown): NewsPageResult {
  const rec = asRecord(raw);
  if (!rec || !Array.isArray(rec.items)) {
    throw new PlatformApiError(
      'Received malformed news page data from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }
  const page = parseNonNegativeInt(rec.page);
  const pageSize = parseNonNegativeInt(rec.page_size);
  const total = parseNonNegativeInt(rec.total);
  const totalPages = parseNonNegativeInt(rec.total_pages);
  if (page === null || page < 1 || pageSize === null || pageSize < 1 || total === null || totalPages === null) {
    throw new PlatformApiError(
      'Received malformed news pagination metadata from the FinEx API.',
      'RESPONSE_INVALID'
    );
  }

  const items: NewsArticleItem[] = rec.items.map((rawItem) => {
    const item = asRecord(rawItem);
    if (
      !item ||
      typeof item.article_id !== 'string' ||
      !item.article_id.trim() ||
      typeof item.title !== 'string' ||
      !item.title.trim()
    ) {
      throw new PlatformApiError(
        'Received malformed news article record from the FinEx API.',
        'RESPONSE_INVALID'
      );
    }
    return {
      article_id: item.article_id.trim(),
      title: item.title.trim(),
      summary: typeof item.summary === 'string' ? item.summary : null,
      url: typeof item.url === 'string' ? item.url.trim() : '',
      source: typeof item.source === 'string' ? item.source.trim() : '',
      ticker: typeof item.ticker === 'string' && item.ticker.trim() ? item.ticker.trim() : null,
      published_at: typeof item.published_at === 'string' ? item.published_at.trim() : '',
      sentiment: parseNewsSentiment(item.sentiment),
    };
  });

  return {
    items,
    page,
    page_size: pageSize,
    total,
    total_pages: totalPages,
  };
}

function buildNewsQueryString(options?: NewsQueryOptions): string {
  const params = new URLSearchParams();
  if (options?.ticker !== undefined && options.ticker.trim()) {
    params.set('ticker', normalizeNewsTicker(options.ticker));
  }
  if (options?.sentiment) {
    params.set('sentiment', options.sentiment);
  }
  if (options?.page !== undefined) {
    params.set('page', String(options.page));
  }
  if (options?.pageSize !== undefined) {
    params.set('page_size', String(options.pageSize));
  }
  return params.toString();
}

function mapStatusMessage(status: number, serverMessage?: string): { code: string; message: string } {
  if (status === 401) {
    return {
      code: 'AUTHENTICATION_REQUIRED',
      message: serverMessage || 'Authentication is required to access this data.',
    };
  }
  if (status === 403) {
    return {
      code: 'FORBIDDEN',
      message: serverMessage || 'You do not have permission for this action.',
    };
  }
  if (status === 404) {
    return {
      code: 'NOT_FOUND',
      message: serverMessage || 'The requested resource was not found.',
    };
  }
  if (status === 422) {
    return {
      code: 'VALIDATION_ERROR',
      message: serverMessage || 'Please check the submitted values and try again.',
    };
  }
  return {
    code: 'API_ERROR',
    message: serverMessage || 'The FinEx service could not complete this request.',
  };
}

export function createPlatformApiClient(config: PlatformApiConfig = {}): PlatformApiClient {
  const client = config.apiClient ?? finexApiClient;
  const timeoutMs = config.timeoutMs ?? 8000;

  async function request<T>(
    path: string,
    method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
    body?: unknown,
    signal?: AbortSignal
  ): Promise<T> {
    if (signal?.aborted) {
      throw new PlatformApiError('The request was cancelled.', 'REQUEST_CANCELLED');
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

      const token = config.getAuthToken?.() ?? undefined;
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
          (typeof record?.error_code === 'string' && record.error_code) ||
          (typeof errorDetail?.code === 'string' && errorDetail.code) ||
          undefined;
        const serverMessage =
          (typeof errorDetail?.message === 'string' && errorDetail.message) ||
          (typeof record?.message === 'string' && record.message) ||
          (typeof record?.detail === 'string' && record.detail) ||
          undefined;
        const mapped = mapStatusMessage(response.status, serverMessage);
        throw new PlatformApiError(mapped.message, serverCode || mapped.code, response.status);
      }

      if (!record || record.success !== true || !('data' in record)) {
        throw new PlatformApiError('Received an unexpected response format from the FinEx API.', 'RESPONSE_INVALID');
      }

      return record.data as T;
    } catch (error) {
      if (error instanceof PlatformApiError) {
        throw error;
      }
      if (timedOut) {
        throw new PlatformApiError('The FinEx API request timed out. Please retry.', 'REQUEST_TIMEOUT');
      }
      if (signal?.aborted) {
        throw new PlatformApiError('The request was cancelled.', 'REQUEST_CANCELLED');
      }
      if (error instanceof ApiClientError) {
        throw new PlatformApiError(error.message, error.code);
      }
      throw new PlatformApiError(
        'The FinEx API is currently unreachable. Check that the backend is running and retry.',
        'API_UNAVAILABLE'
      );
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onCallerAbort);
    }
  }

  return {
    async getCapabilities(signal?: AbortSignal): Promise<CapabilitiesSummary> {
      try {
        const data = await request<Record<string, unknown>>('/api/v1/capabilities', 'GET', undefined, signal);
        const capsRecord =
          asRecord(data?.capabilities) ?? asRecord(data?.features) ?? asRecord(data);
        const capabilities: Record<string, boolean> = {};
        if (capsRecord) {
          for (const [key, value] of Object.entries(capsRecord)) {
            if (typeof value === 'boolean') {
              capabilities[key] = value;
            }
          }
        }
        return { mounted: true, capabilities };
      } catch (error) {
        if (error instanceof PlatformApiError && error.code === 'REQUEST_CANCELLED') {
          throw error;
        }
        return { mounted: false, capabilities: {} };
      }
    },

    listGoals: (signal) => request<GoalRecord[]>('/api/v1/goals', 'GET', undefined, signal),
    createGoal: (input, signal) => request<GoalRecord>('/api/v1/goals', 'POST', input, signal),
    getGoal: (goalId, signal) =>
      request<GoalRecord>(`/api/v1/goals/${encodeURIComponent(goalId)}`, 'GET', undefined, signal),

    listAlertRules: (signal) => request<AlertRule[]>('/api/v1/alerts/rules', 'GET', undefined, signal),
    createAlertRule: (input, signal) => request<AlertRule>('/api/v1/alerts/rules', 'POST', input, signal),
    updateAlertRule: (ruleId, patch, signal) =>
      request<AlertRule>(
        `/api/v1/alerts/rules/${encodeURIComponent(ruleId)}`,
        'PATCH',
        patch,
        signal
      ),
    deleteAlertRule: (ruleId, signal) =>
      request<{ rule_id: string; deleted: boolean }>(
        `/api/v1/alerts/rules/${encodeURIComponent(ruleId)}`,
        'DELETE',
        undefined,
        signal
      ),
    listNotifications: async (signal) => {
      const result = await request<NotificationListResult>(
        '/api/v1/alerts/notifications',
        'GET',
        undefined,
        signal
      );
      if (config.syncUnreadIndicator) {
        setLatestUnreadNotificationCount(result.unread_count);
      }
      return result;
    },
    markNotificationRead: (notifId, signal) =>
      request<NotificationItem>(
        `/api/v1/alerts/notifications/${encodeURIComponent(notifId)}/read`,
        'POST',
        undefined,
        signal
      ),
    getNotificationPreferences: (signal) =>
      request<NotificationPreferences>('/api/v1/alerts/preferences', 'GET', undefined, signal),
    updateNotificationPreferences: (patch, signal) =>
      request<NotificationPreferences>(
        '/api/v1/alerts/preferences',
        'PATCH',
        patch,
        signal
      ),
    listAlertEvents: (options, signal) => {
      const params = new URLSearchParams();
      if (options?.limit !== undefined) {
        params.set('limit', String(options.limit));
      }
      if (options?.ruleId) {
        params.set('rule_id', options.ruleId);
      }
      const query = params.toString();
      return request<AlertEvent[]>(
        query ? `/api/v1/alerts/events?${query}` : '/api/v1/alerts/events',
        'GET',
        undefined,
        signal
      );
    },

    getObservability: (signal) =>
      request<SystemObservabilityReport>('/api/v1/ops/observability', 'GET', undefined, signal),
    listFlags: (signal) => request<FeatureFlagStatus[]>('/api/v1/ops/flags', 'GET', undefined, signal),
    toggleFlag: (flagKey, enabled, signal) =>
      request<FeatureFlagStatus>(
        `/api/v1/ops/flags/${encodeURIComponent(flagKey)}/toggle?enabled=${enabled ? 'true' : 'false'}`,
        'POST',
        undefined,
        signal
      ),
    getPreflight: (signal) =>
      request<ReleasePreflightCheck>('/api/v1/ops/preflight', 'GET', undefined, signal),
    listNews: async (options, signal) => {
      const query = buildNewsQueryString(options);
      const raw = await request<unknown>(
        query ? `/api/v1/news?${query}` : '/api/v1/news',
        'GET',
        undefined,
        signal
      );
      return parseNewsPageResult(raw);
    },
    listTickerSentiment: async (ticker, options, signal) => {
      const normalizedTicker = normalizeNewsTicker(ticker);
      const query = buildNewsQueryString(options);
      const basePath = `/api/v1/news/tickers/${encodeURIComponent(normalizedTicker)}/sentiment`;
      const raw = await request<unknown>(
        query ? `${basePath}?${query}` : basePath,
        'GET',
        undefined,
        signal
      );
      return parseNewsPageResult(raw);
    },
  };
}

export const platformApi: PlatformApiClient = createPlatformApiClient({
  getAuthToken: getActivePlatformBearerToken,
  syncUnreadIndicator: true,
});
