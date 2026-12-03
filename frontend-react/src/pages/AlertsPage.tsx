import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  Check,
  Edit3,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Trash2,
} from 'lucide-react';
import {
  CapabilityBanner,
  CapabilityStatus,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components';
import {
  AlertConditionType,
  AlertEvent,
  AlertRule,
  AlertRuleCreateInput,
  AlertRulePatchInput,
  CapabilitiesSummary,
  ComparisonOperator,
  NotificationItem,
  NotificationPreferences,
  NotificationPreferencesPatchInput,
  PlatformApiClient,
  PlatformApiError,
  platformApi,
  setLatestUnreadNotificationCount,
} from '../services/platformApi';

export interface AlertsPageProps {
  api?: PlatformApiClient;
}

type NotificationFilter = 'ALL' | 'UNREAD';

interface RuleFormState {
  rule_name: string;
  condition_type: AlertConditionType;
  target_symbol_or_goal: string;
  comparison_operator: ComparisonOperator;
  threshold_value: string;
  cooldown_minutes: string;
}

interface RuleEditState {
  rule_id: string;
  rule_name: string;
  comparison_operator: ComparisonOperator;
  threshold_value: string;
  cooldown_minutes: string;
}

const DEFAULT_RULE_FORM: RuleFormState = {
  rule_name: '',
  condition_type: 'PRICE_THRESHOLD',
  target_symbol_or_goal: 'AAPL',
  comparison_operator: 'GT',
  threshold_value: '200',
  cooldown_minutes: '60',
};

const OPERATOR_OPTIONS: Array<{ value: ComparisonOperator; label: string }> = [
  { value: 'GT', label: 'GT (>)' },
  { value: 'GTE', label: 'GTE (>=)' },
  { value: 'LT', label: 'LT (<)' },
  { value: 'LTE', label: 'LTE (<=)' },
  { value: 'EQ', label: 'EQ (=)' },
];

const PREFERENCE_CHANNELS: Array<{
  key: keyof NotificationPreferencesPatchInput;
  label: string;
  hint: string;
}> = [
  {
    key: 'in_app_enabled',
    label: 'In-app notifications',
    hint: 'Authoritative alert feed on this page',
  },
  {
    key: 'push_enabled',
    label: 'Push notifications',
    hint: 'Best-effort push channel preference',
  },
  {
    key: 'email_enabled',
    label: 'Email notifications',
    hint: 'Digest email delivery preference',
  },
];

function isEndpointUnsupportedError(err: unknown): boolean {
  return (
    err instanceof PlatformApiError &&
    (err.status === 404 || err.status === 405 || err.code === 'NOT_FOUND')
  );
}

function isValidNotificationPreferences(value: unknown): value is NotificationPreferences {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.in_app_enabled === 'boolean' &&
    typeof candidate.push_enabled === 'boolean' &&
    typeof candidate.email_enabled === 'boolean'
  );
}

function validateRuleNumbersAndName(input: {
  ruleName: string;
  target?: string;
  requireTarget: boolean;
  thresholdRaw: string;
  cooldownRaw: string;
}):
  | { ok: true; ruleName: string; target: string; threshold: number; cooldown: number }
  | { ok: false; message: string } {
  const ruleName = input.ruleName.trim();
  const target = (input.target ?? '').trim();
  const threshold = Number(input.thresholdRaw);
  const cooldown = Number(input.cooldownRaw);

  if (ruleName.length < 2 || ruleName.length > 80) {
    return { ok: false, message: 'Rule name must be between 2 and 80 characters.' };
  }
  if (input.requireTarget && (!target || target.length > 40)) {
    return {
      ok: false,
      message: 'Enter a target symbol or goal identifier (up to 40 characters).',
    };
  }
  if (!Number.isFinite(threshold)) {
    return { ok: false, message: 'Enter a valid numeric threshold.' };
  }
  if (!Number.isInteger(cooldown) || cooldown < 5 || cooldown > 1440) {
    return { ok: false, message: 'Cooldown must be between 5 and 1440 minutes.' };
  }
  return { ok: true, ruleName, target, threshold, cooldown };
}

function formatEventPayloadSummary(event: AlertEvent): string {
  const payload = event.payload ?? {};
  const target =
    typeof payload.target === 'string'
      ? payload.target
      : typeof payload.symbol === 'string'
        ? payload.symbol
        : null;
  const observed =
    payload.observed_value !== undefined
      ? payload.observed_value
      : payload.price !== undefined
        ? payload.price
        : null;
  const threshold = payload.threshold !== undefined ? payload.threshold : null;
  const operator = typeof payload.operator === 'string' ? payload.operator : null;

  const parts: string[] = [];
  if (target) parts.push(`Target: ${target}`);
  if (operator && threshold !== null) parts.push(`Rule: ${operator} ${String(threshold)}`);
  if (observed !== null) parts.push(`Observed: ${String(observed)}`);
  if (parts.length > 0) {
    return parts.join(' · ');
  }
  const fallbackPairs = Object.entries(payload)
    .slice(0, 3)
    .map(([key, value]) => `${key}: ${String(value)}`);
  return fallbackPairs.length > 0 ? fallbackPairs.join(' · ') : 'Condition triggered';
}

export const AlertsPage: React.FC<AlertsPageProps> = ({ api = platformApi }) => {
  const [capabilities, setCapabilities] = useState<CapabilitiesSummary | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[] | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notificationFilter, setNotificationFilter] = useState<NotificationFilter>('ALL');
  const [rules, setRules] = useState<AlertRule[] | null>(null);
  const [preferences, setPreferences] = useState<NotificationPreferences | null>(null);
  const [preferencesUnavailable, setPreferencesUnavailable] = useState(false);
  const [events, setEvents] = useState<AlertEvent[] | null>(null);
  const [eventsUnavailable, setEventsUnavailable] = useState(false);
  const [eventRuleFilter, setEventRuleFilter] = useState<string>('');
  const eventRuleFilterRef = useRef<string>('');
  const [loadingEvents, setLoadingEvents] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; code?: string } | null>(null);
  const [actionError, setActionError] = useState<{ message: string; code?: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState(false);
  const [savingPrefKey, setSavingPrefKey] = useState<keyof NotificationPreferencesPatchInput | null>(
    null
  );

  const [showRuleForm, setShowRuleForm] = useState(false);
  const [ruleForm, setRuleForm] = useState(DEFAULT_RULE_FORM);
  const [creatingRule, setCreatingRule] = useState(false);

  const [editingRule, setEditingRule] = useState<RuleEditState | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [rulePatchUnavailable, setRulePatchUnavailable] = useState(false);

  const updateUnreadState = useCallback((nextNotifications: NotificationItem[], nextCount?: number) => {
    const computed =
      typeof nextCount === 'number'
        ? nextCount
        : nextNotifications.filter((item) => !item.is_read).length;
    setNotifications(nextNotifications);
    setUnreadCount(computed);
  }, []);

  const loadOptionalPreferences = useCallback(
    async (signal?: AbortSignal) => {
      if (!api.getNotificationPreferences) {
        setPreferences(null);
        setPreferencesUnavailable(false);
        return;
      }
      try {
        const prefs = await api.getNotificationPreferences(signal);
        if (signal?.aborted) return;
        if (isValidNotificationPreferences(prefs)) {
          setPreferences(prefs);
          setPreferencesUnavailable(false);
        } else {
          setPreferences(null);
          setPreferencesUnavailable(true);
        }
      } catch (err) {
        if (signal?.aborted) return;
        if (err instanceof PlatformApiError && err.code === 'REQUEST_CANCELLED') return;
        if (isEndpointUnsupportedError(err)) {
          setPreferences(null);
          setPreferencesUnavailable(true);
          return;
        }
        throw err;
      }
    },
    [api]
  );

  const loadOptionalEvents = useCallback(
    async (ruleId: string, signal?: AbortSignal) => {
      if (!api.listAlertEvents) {
        setEvents(null);
        setEventsUnavailable(false);
        return;
      }
      try {
        const eventList = await api.listAlertEvents(
          { limit: 50, ruleId: ruleId || undefined },
          signal
        );
        if (signal?.aborted) return;
        setEvents(Array.isArray(eventList) ? eventList : []);
        setEventsUnavailable(false);
      } catch (err) {
        if (signal?.aborted) return;
        if (err instanceof PlatformApiError && err.code === 'REQUEST_CANCELLED') return;
        if (isEndpointUnsupportedError(err)) {
          setEvents(null);
          setEventsUnavailable(true);
          return;
        }
        throw err;
      }
    },
    [api]
  );

  const loadAlerts = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      setActionError(null);
      setRulePatchUnavailable(false);
      try {
        const [caps, notifData, ruleList] = await Promise.all([
          api.getCapabilities(signal),
          api.listNotifications(signal),
          api.listAlertRules(signal),
          loadOptionalPreferences(signal),
          loadOptionalEvents(eventRuleFilterRef.current, signal),
        ]);
        if (signal?.aborted) return;
        setCapabilities(caps);
        updateUnreadState(notifData.notifications, notifData.unread_count);
        setRules(ruleList);
      } catch (err) {
        if (signal?.aborted) return;
        if (err instanceof PlatformApiError && err.code === 'REQUEST_CANCELLED') return;
        setError({
          message: err instanceof Error ? err.message : 'Unable to load alerts and rules.',
          code: err instanceof PlatformApiError ? err.code : undefined,
        });
        setNotifications(null);
        setRules(null);
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [api, loadOptionalEvents, loadOptionalPreferences, updateUnreadState]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadAlerts(controller.signal);
    return () => controller.abort();
  }, [loadAlerts]);

  useEffect(() => {
    if (!loading && !error && notifications !== null) {
      setLatestUnreadNotificationCount(unreadCount);
    }
  }, [loading, error, notifications, unreadCount]);

  const capabilityLimited =
    capabilities?.mounted === true && capabilities.capabilities.alerts === false;
  const bannerStatus: CapabilityStatus = error
    ? 'UNAVAILABLE'
    : capabilityLimited
      ? 'LIMITED'
      : 'AVAILABLE';

  const visibleNotifications = useMemo(() => {
    if (!notifications) return null;
    if (notificationFilter === 'UNREAD') {
      return notifications.filter((item) => !item.is_read);
    }
    return notifications;
  }, [notificationFilter, notifications]);

  const ruleNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const rule of rules ?? []) {
      map.set(rule.rule_id, rule.rule_name);
    }
    return map;
  }, [rules]);

  const handleMarkRead = async (notifId: string) => {
    setActionError(null);
    setBusyId(notifId);
    try {
      const updated = await api.markNotificationRead(notifId);
      setNotifications((prev) => {
        if (!prev) return prev;
        const next = prev.map((item) => (item.notification_id === notifId ? updated : item));
        setUnreadCount(next.filter((item) => !item.is_read).length);
        return next;
      });
    } catch (err) {
      setActionError({
        message: err instanceof Error ? err.message : 'Could not mark notification as read.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkAllRead = async () => {
    if (!notifications) return;
    const unread = notifications.filter((item) => !item.is_read);
    if (unread.length === 0) return;

    setActionError(null);
    setMarkingAll(true);
    try {
      const updatedItems = await Promise.all(
        unread.map((item) => api.markNotificationRead(item.notification_id))
      );
      const updatedMap = new Map(updatedItems.map((item) => [item.notification_id, item]));
      setNotifications((prev) => {
        if (!prev) return prev;
        const next = prev.map((item) => updatedMap.get(item.notification_id) ?? item);
        setUnreadCount(next.filter((item) => !item.is_read).length);
        return next;
      });
    } catch (err) {
      setActionError({
        message: err instanceof Error ? err.message : 'Could not mark all notifications as read.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setMarkingAll(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionError(null);

    const validated = validateRuleNumbersAndName({
      ruleName: ruleForm.rule_name,
      target: ruleForm.target_symbol_or_goal,
      requireTarget: true,
      thresholdRaw: ruleForm.threshold_value,
      cooldownRaw: ruleForm.cooldown_minutes,
    });
    if (!validated.ok) {
      setActionError({ message: validated.message, code: 'VALIDATION_ERROR' });
      return;
    }

    const payload: AlertRuleCreateInput = {
      rule_name: validated.ruleName,
      condition_type: ruleForm.condition_type,
      target_symbol_or_goal: validated.target,
      comparison_operator: ruleForm.comparison_operator,
      threshold_value: validated.threshold,
      cooldown_minutes: validated.cooldown,
    };

    setCreatingRule(true);
    try {
      const created = await api.createAlertRule(payload);
      setRules((prev) => (prev ? [...prev, created] : [created]));
      setRuleForm(DEFAULT_RULE_FORM);
      setShowRuleForm(false);
    } catch (err) {
      setActionError({
        message: err instanceof Error ? err.message : 'Could not create alert rule.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setCreatingRule(false);
    }
  };

  const handleToggleRuleActive = async (rule: AlertRule) => {
    if (!api.updateAlertRule || rulePatchUnavailable) return;
    setActionError(null);
    setBusyId(rule.rule_id);
    try {
      const updated = await api.updateAlertRule(rule.rule_id, { is_active: !rule.is_active });
      setRules((prev) =>
        prev ? prev.map((item) => (item.rule_id === rule.rule_id ? updated : item)) : prev
      );
    } catch (err) {
      if (isEndpointUnsupportedError(err)) {
        setRulePatchUnavailable(true);
        setEditingRule(null);
        return;
      }
      setActionError({
        message: err instanceof Error ? err.message : 'Could not update alert rule status.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setBusyId(null);
    }
  };

  const startEditingRule = (rule: AlertRule) => {
    if (rulePatchUnavailable) return;
    setActionError(null);
    setEditingRule({
      rule_id: rule.rule_id,
      rule_name: rule.rule_name,
      comparison_operator: (['GT', 'LT', 'GTE', 'LTE', 'EQ'].includes(rule.comparison_operator)
        ? rule.comparison_operator
        : 'GT') as ComparisonOperator,
      threshold_value: String(rule.threshold_value),
      cooldown_minutes: String(rule.cooldown_minutes),
    });
  };

  const handleSaveRuleEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRule || !api.updateAlertRule || rulePatchUnavailable) return;
    setActionError(null);

    const validated = validateRuleNumbersAndName({
      ruleName: editingRule.rule_name,
      requireTarget: false,
      thresholdRaw: editingRule.threshold_value,
      cooldownRaw: editingRule.cooldown_minutes,
    });
    if (!validated.ok) {
      setActionError({ message: validated.message, code: 'VALIDATION_ERROR' });
      return;
    }

    const patch: AlertRulePatchInput = {
      rule_name: validated.ruleName,
      comparison_operator: editingRule.comparison_operator,
      threshold_value: validated.threshold,
      cooldown_minutes: validated.cooldown,
    };

    setSavingEdit(true);
    try {
      const updated = await api.updateAlertRule(editingRule.rule_id, patch);
      setRules((prev) =>
        prev ? prev.map((item) => (item.rule_id === editingRule.rule_id ? updated : item)) : prev
      );
      setEditingRule(null);
    } catch (err) {
      if (isEndpointUnsupportedError(err)) {
        setRulePatchUnavailable(true);
        setEditingRule(null);
        return;
      }
      setActionError({
        message: err instanceof Error ? err.message : 'Could not update alert rule.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDeleteRule = async (ruleId: string) => {
    setActionError(null);
    setBusyId(ruleId);
    try {
      await api.deleteAlertRule(ruleId);
      setRules((prev) => (prev ? prev.filter((r) => r.rule_id !== ruleId) : prev));
      if (editingRule?.rule_id === ruleId) {
        setEditingRule(null);
      }
      if (eventRuleFilter === ruleId) {
        eventRuleFilterRef.current = '';
        setEventRuleFilter('');
        void loadOptionalEvents('');
      }
    } catch (err) {
      setActionError({
        message: err instanceof Error ? err.message : 'Could not delete alert rule.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setBusyId(null);
    }
  };

  const handlePreferenceToggle = async (
    channel: keyof NotificationPreferencesPatchInput,
    nextValue: boolean
  ) => {
    if (!api.updateNotificationPreferences) return;
    setActionError(null);
    setSavingPrefKey(channel);
    try {
      const updated = await api.updateNotificationPreferences({ [channel]: nextValue });
      if (isValidNotificationPreferences(updated)) {
        setPreferences(updated);
      }
    } catch (err) {
      setActionError({
        message:
          err instanceof Error ? err.message : 'Could not update notification preferences.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setSavingPrefKey(null);
    }
  };

  const handleEventFilterChange = async (nextRuleId: string) => {
    eventRuleFilterRef.current = nextRuleId;
    setEventRuleFilter(nextRuleId);
    if (!api.listAlertEvents) return;
    setActionError(null);
    setLoadingEvents(true);
    try {
      await loadOptionalEvents(nextRuleId);
    } catch (err) {
      setActionError({
        message: err instanceof Error ? err.message : 'Could not filter alert events.',
        code: err instanceof PlatformApiError ? err.code : undefined,
      });
    } finally {
      setLoadingEvents(false);
    }
  };

  const activeRulesCount = rules ? rules.filter((r) => r.is_active).length : 0;

  return (
    <div>
      <div className="fx-page-header" style={{ marginBottom: '24px' }}>
        <div>
          <p className="local-eyebrow">STAY IN ORBIT</p>
          <h2 style={{ fontSize: '1.9rem', color: 'var(--color-text)' }}>
            Smart Alerts &amp; Notification Center
          </h2>
          <p style={{ color: 'var(--color-text-muted)', fontSize: '0.95rem' }}>
            Deduplicated notifications, alert rules, channel preferences, and event history persisted
            on the backend
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          {!loading && !error && (
            <span
              className={`badge ${unreadCount > 0 ? 'badge-warning' : 'badge-info'}`}
              data-testid="alerts-unread-count"
              aria-live="polite"
            >
              {unreadCount} unread
            </span>
          )}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void loadAlerts()}
            disabled={loading}
            style={{ fontSize: '0.88rem' }}
          >
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void handleMarkAllRead()}
            disabled={loading || markingAll || unreadCount === 0}
            style={{ fontSize: '0.88rem' }}
          >
            <Check size={14} aria-hidden="true" />
            {markingAll ? 'Updating…' : 'Mark All as Read'}
          </button>
        </div>
      </div>

      <CapabilityBanner
        kind="ANALYTICAL"
        featureName="Smart Alerts & Rule Evaluation"
        status={bannerStatus}
        summary={
          error
            ? 'Alert endpoints could not confirm saved rules or notifications. Retry to reconnect.'
            : capabilityLimited
              ? 'In-app notifications provide informational monitoring, not trade execution. Full-sprint capability flag is pending acceptance.'
              : 'In-app notifications are the authoritative alert record. Alerts provide informational monitoring, not trade execution.'
        }
        sourceNote={capabilities?.mounted ? 'Capabilities checked' : undefined}
        testId="alerts-capability-banner"
      />

      {actionError && (
        <div style={{ marginBottom: '20px' }}>
          <ErrorState
            title="Alert action failed"
            message={actionError.message}
            errorCode={actionError.code}
            testId="alerts-action-error"
          />
        </div>
      )}

      {loading && (
        <LoadingState
          title="Loading alerts and rules…"
          message="Fetching your in-app notifications, alert rules, delivery preferences, and recent events."
          testId="alerts-loading"
        />
      )}

      {!loading && error && (
        <ErrorState
          title="Failed to load alerts"
          message={error.message}
          errorCode={error.code}
          onRetry={() => void loadAlerts()}
          testId="alerts-error"
        />
      )}

      {!loading && !error && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '28px' }}>
          <section aria-label="In-app notifications">
            <div className="fx-page-header" style={{ marginBottom: '14px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h3 style={{ fontSize: '1.15rem', color: 'var(--color-text)', margin: 0 }}>
                  Notifications
                </h3>
                <span
                  className={`badge ${unreadCount > 0 ? 'badge-success' : 'badge-info'}`}
                  data-testid="alerts-indicator-status"
                >
                  {unreadCount > 0 ? `${unreadCount} active` : 'All caught up'}
                </span>
              </div>
              <div
                role="group"
                aria-label="Filter notifications"
                style={{ display: 'flex', gap: '8px' }}
              >
                <button
                  type="button"
                  className={notificationFilter === 'ALL' ? 'btn-primary' : 'btn-secondary'}
                  style={{ fontSize: '0.8rem', padding: '6px 12px' }}
                  aria-pressed={notificationFilter === 'ALL'}
                  onClick={() => setNotificationFilter('ALL')}
                >
                  All ({notifications?.length ?? 0})
                </button>
                <button
                  type="button"
                  className={notificationFilter === 'UNREAD' ? 'btn-primary' : 'btn-secondary'}
                  style={{ fontSize: '0.8rem', padding: '6px 12px' }}
                  aria-pressed={notificationFilter === 'UNREAD'}
                  onClick={() => setNotificationFilter('UNREAD')}
                >
                  Unread only ({unreadCount})
                </button>
              </div>
            </div>

            {notifications && notifications.length === 0 ? (
              <EmptyState
                icon={<Bell size={28} />}
                title="No notifications yet"
                message="Triggered price, concentration, and goal alerts will appear here."
                testId="alerts-notifications-empty"
              />
            ) : visibleNotifications && visibleNotifications.length === 0 ? (
              <EmptyState
                icon={<Check size={28} />}
                title="No unread notifications"
                message="All in-app notifications have been read."
                actionLabel="Show all notifications"
                onAction={() => setNotificationFilter('ALL')}
                testId="alerts-notifications-unread-empty"
              />
            ) : (
              <div
                data-testid="alerts-notifications-list"
                style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}
              >
                {visibleNotifications?.map((a) => (
                  <div
                    key={a.notification_id}
                    className="glass-card"
                    style={{
                      padding: '20px 24px',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '16px',
                      flexWrap: 'wrap',
                      borderLeft: a.is_read
                        ? '1px solid var(--color-surface-divider)'
                        : '5px solid var(--color-accent-coral)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                      <div
                        style={{
                          padding: '12px',
                          borderRadius: '14px',
                          background: a.is_read
                            ? 'var(--color-surface-elevated)'
                            : 'rgba(255, 114, 94, 0.14)',
                        }}
                      >
                        {a.severity === 'WARNING' || a.severity === 'CRITICAL' ? (
                          <ShieldAlert
                            size={20}
                            color="var(--color-accent-violet)"
                            aria-hidden="true"
                          />
                        ) : (
                          <Bell size={20} color="var(--color-accent-coral)" aria-hidden="true" />
                        )}
                      </div>
                      <div>
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            marginBottom: '4px',
                            flexWrap: 'wrap',
                          }}
                        >
                          <h4 style={{ color: 'var(--color-text)', margin: 0, fontSize: '1.05rem' }}>
                            {a.title}
                          </h4>
                          <span className={`badge ${a.is_read ? 'badge-info' : 'badge-success'}`}>
                            {a.is_read ? 'Read' : 'Unread'}
                          </span>
                          <span className="badge badge-info">{a.severity}</span>
                        </div>
                        <p style={{ color: 'var(--color-text-muted)', fontSize: '0.9rem', margin: 0 }}>
                          {a.body}
                        </p>
                      </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                      <span
                        style={{
                          fontSize: '0.78rem',
                          color: 'var(--color-text-muted)',
                          fontWeight: 600,
                        }}
                      >
                        {a.created_at}
                      </span>
                      {!a.is_read && (
                        <button
                          type="button"
                          className="btn-secondary"
                          style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                          disabled={busyId === a.notification_id || markingAll}
                          onClick={() => void handleMarkRead(a.notification_id)}
                        >
                          {busyId === a.notification_id ? 'Saving…' : 'Mark Read'}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section aria-label="Configured alert rules">
            <div className="fx-page-header" style={{ marginBottom: '14px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h3 style={{ fontSize: '1.15rem', color: 'var(--color-text)', margin: 0 }}>
                  Alert Rules
                </h3>
                {rules && (
                  <span className="badge badge-info" data-testid="alerts-active-rules-count">
                    {activeRulesCount} active / {rules.length} total
                  </span>
                )}
              </div>
              <button
                type="button"
                className="btn-primary"
                style={{ fontSize: '0.84rem', padding: '8px 14px' }}
                onClick={() => setShowRuleForm((prev) => !prev)}
              >
                <Plus size={14} aria-hidden="true" />
                {showRuleForm ? 'Cancel Rule' : 'New Alert Rule'}
              </button>
            </div>

            {showRuleForm && (
              <form
                onSubmit={handleCreateRule}
                className="glass-card"
                style={{
                  padding: '20px',
                  marginBottom: '16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '14px',
                }}
              >
                <div className="fx-form-grid">
                  <div>
                    <label htmlFor="alert-rule-name" className="fx-label">
                      Rule Name
                    </label>
                    <input
                      id="alert-rule-name"
                      type="text"
                      className="fx-input"
                      placeholder="e.g. AAPL above 225"
                      value={ruleForm.rule_name}
                      onChange={(e) => setRuleForm((f) => ({ ...f, rule_name: e.target.value }))}
                      required
                    />
                  </div>
                  <div>
                    <label htmlFor="alert-condition-type" className="fx-label">
                      Condition Type
                    </label>
                    <select
                      id="alert-condition-type"
                      className="fx-input"
                      value={ruleForm.condition_type}
                      onChange={(e) =>
                        setRuleForm((f) => ({
                          ...f,
                          condition_type: e.target.value as AlertConditionType,
                        }))
                      }
                    >
                      <option value="PRICE_THRESHOLD">PRICE_THRESHOLD</option>
                      <option value="PCT_CHANGE">PCT_CHANGE</option>
                      <option value="CONCENTRATION_LIMIT">CONCENTRATION_LIMIT</option>
                      <option value="GOAL_OFF_TRACK">GOAL_OFF_TRACK</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="alert-target" className="fx-label">
                      Target Symbol or Goal
                    </label>
                    <input
                      id="alert-target"
                      type="text"
                      className="fx-input"
                      value={ruleForm.target_symbol_or_goal}
                      onChange={(e) =>
                        setRuleForm((f) => ({ ...f, target_symbol_or_goal: e.target.value }))
                      }
                      required
                    />
                  </div>
                  <div>
                    <label htmlFor="alert-operator" className="fx-label">
                      Operator
                    </label>
                    <select
                      id="alert-operator"
                      className="fx-input"
                      value={ruleForm.comparison_operator}
                      onChange={(e) =>
                        setRuleForm((f) => ({
                          ...f,
                          comparison_operator: e.target.value as ComparisonOperator,
                        }))
                      }
                    >
                      {OPERATOR_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="alert-threshold" className="fx-label">
                      Threshold Value
                    </label>
                    <input
                      id="alert-threshold"
                      type="number"
                      step="0.01"
                      className="fx-input"
                      value={ruleForm.threshold_value}
                      onChange={(e) =>
                        setRuleForm((f) => ({ ...f, threshold_value: e.target.value }))
                      }
                      required
                    />
                  </div>
                  <div>
                    <label htmlFor="alert-cooldown" className="fx-label">
                      Cooldown (Minutes)
                    </label>
                    <input
                      id="alert-cooldown"
                      type="number"
                      min="5"
                      max="1440"
                      className="fx-input"
                      value={ruleForm.cooldown_minutes}
                      onChange={(e) =>
                        setRuleForm((f) => ({ ...f, cooldown_minutes: e.target.value }))
                      }
                      required
                    />
                  </div>
                </div>
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
                  <button type="submit" className="btn-primary" disabled={creatingRule}>
                    {creatingRule ? 'Saving Rule…' : 'Create Alert Rule'}
                  </button>
                </div>
              </form>
            )}

            {rulePatchUnavailable && (
              <div
                className="glass-card"
                role="status"
                aria-live="polite"
                data-testid="alerts-rule-patch-unavailable"
                style={{ padding: '14px 18px', marginBottom: '14px' }}
              >
                <p style={{ margin: 0, color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>
                  Alert rule update endpoint unavailable on this backend instance. Pause/Resume and
                  Edit actions are disabled until rule PATCH updates are supported.
                </p>
              </div>
            )}

            {rules && rules.length === 0 ? (
              <EmptyState
                icon={<ShieldAlert size={28} />}
                title="No alert rules configured"
                message="Add a rule to monitor price thresholds, portfolio concentration, or goal drift."
                actionLabel="New Alert Rule"
                onAction={() => setShowRuleForm(true)}
                testId="alerts-rules-empty"
              />
            ) : (
              <div
                data-testid="alerts-rules-list"
                style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}
              >
                {rules?.map((rule) => {
                  const isEditing = editingRule?.rule_id === rule.rule_id;
                  return (
                    <div
                      key={rule.rule_id}
                      className="glass-card"
                      style={{
                        padding: '16px 20px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '12px',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: '16px',
                          flexWrap: 'wrap',
                        }}
                      >
                        <div>
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: '8px',
                              flexWrap: 'wrap',
                            }}
                          >
                            <span style={{ fontWeight: 700, color: 'var(--color-text)' }}>
                              {rule.rule_name}
                            </span>
                            <span
                              className={`badge ${rule.is_active ? 'badge-success' : 'badge-warning'}`}
                              data-testid={`alert-rule-status-${rule.rule_id}`}
                            >
                              {rule.is_active ? 'Active' : 'Paused'}
                            </span>
                          </div>
                          <div style={{ fontSize: '0.84rem', color: 'var(--color-text-muted)' }}>
                            {rule.condition_type} · {rule.target_symbol_or_goal}{' '}
                            {rule.comparison_operator} {rule.threshold_value} · Cooldown{' '}
                            {rule.cooldown_minutes}m
                          </div>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                          {api.updateAlertRule && (
                            <>
                              <button
                                type="button"
                                className="btn-secondary"
                                aria-label={`${rule.is_active ? 'Pause' : 'Resume'} rule ${rule.rule_name}`}
                                disabled={busyId === rule.rule_id || rulePatchUnavailable}
                                aria-disabled={rulePatchUnavailable || undefined}
                                title={
                                  rulePatchUnavailable
                                    ? 'Rule update endpoint unavailable'
                                    : undefined
                                }
                                onClick={() => void handleToggleRuleActive(rule)}
                                style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                              >
                                {rule.is_active ? (
                                  <Pause size={14} aria-hidden="true" />
                                ) : (
                                  <Play size={14} aria-hidden="true" />
                                )}
                                {rule.is_active ? 'Pause' : 'Resume'}
                              </button>
                              <button
                                type="button"
                                className="btn-secondary"
                                aria-label={`Edit rule ${rule.rule_name}`}
                                disabled={busyId === rule.rule_id || rulePatchUnavailable}
                                aria-disabled={rulePatchUnavailable || undefined}
                                title={
                                  rulePatchUnavailable
                                    ? 'Rule update endpoint unavailable'
                                    : undefined
                                }
                                onClick={() =>
                                  isEditing ? setEditingRule(null) : startEditingRule(rule)
                                }
                                style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                              >
                                <Edit3 size={14} aria-hidden="true" />
                                {isEditing ? 'Close Edit' : 'Edit'}
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            className="btn-secondary"
                            aria-label={`Delete rule ${rule.rule_name}`}
                            disabled={busyId === rule.rule_id}
                            onClick={() => void handleDeleteRule(rule.rule_id)}
                            style={{ fontSize: '0.78rem', padding: '6px 12px' }}
                          >
                            <Trash2 size={14} aria-hidden="true" />
                            {busyId === rule.rule_id ? 'Deleting…' : 'Delete'}
                          </button>
                        </div>
                      </div>

                      {isEditing && editingRule && (
                        <form
                          onSubmit={handleSaveRuleEdit}
                          data-testid={`alert-rule-edit-form-${rule.rule_id}`}
                          style={{
                            borderTop: '1px solid var(--color-surface-divider)',
                            paddingTop: '12px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '12px',
                          }}
                        >
                          <div className="fx-form-grid">
                            <div>
                              <label htmlFor={`edit-name-${rule.rule_id}`} className="fx-label">
                                Edit Rule Name
                              </label>
                              <input
                                id={`edit-name-${rule.rule_id}`}
                                type="text"
                                className="fx-input"
                                value={editingRule.rule_name}
                                onChange={(e) =>
                                  setEditingRule((curr) =>
                                    curr ? { ...curr, rule_name: e.target.value } : curr
                                  )
                                }
                                required
                              />
                            </div>
                            <div>
                              <label htmlFor={`edit-operator-${rule.rule_id}`} className="fx-label">
                                Edit Operator
                              </label>
                              <select
                                id={`edit-operator-${rule.rule_id}`}
                                className="fx-input"
                                value={editingRule.comparison_operator}
                                onChange={(e) =>
                                  setEditingRule((curr) =>
                                    curr
                                      ? {
                                          ...curr,
                                          comparison_operator: e.target
                                            .value as ComparisonOperator,
                                        }
                                      : curr
                                  )
                                }
                              >
                                {OPERATOR_OPTIONS.map((option) => (
                                  <option key={option.value} value={option.value}>
                                    {option.label}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <div>
                              <label htmlFor={`edit-threshold-${rule.rule_id}`} className="fx-label">
                                Edit Threshold
                              </label>
                              <input
                                id={`edit-threshold-${rule.rule_id}`}
                                type="number"
                                step="0.01"
                                className="fx-input"
                                value={editingRule.threshold_value}
                                onChange={(e) =>
                                  setEditingRule((curr) =>
                                    curr ? { ...curr, threshold_value: e.target.value } : curr
                                  )
                                }
                                required
                              />
                            </div>
                            <div>
                              <label htmlFor={`edit-cooldown-${rule.rule_id}`} className="fx-label">
                                Edit Cooldown (Minutes)
                              </label>
                              <input
                                id={`edit-cooldown-${rule.rule_id}`}
                                type="number"
                                min="5"
                                max="1440"
                                className="fx-input"
                                value={editingRule.cooldown_minutes}
                                onChange={(e) =>
                                  setEditingRule((curr) =>
                                    curr ? { ...curr, cooldown_minutes: e.target.value } : curr
                                  )
                                }
                                required
                              />
                            </div>
                          </div>
                          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                            <button
                              type="button"
                              className="btn-secondary"
                              onClick={() => setEditingRule(null)}
                            >
                              Cancel
                            </button>
                            <button type="submit" className="btn-primary" disabled={savingEdit}>
                              {savingEdit ? 'Saving Changes…' : 'Save Rule Changes'}
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {(preferences !== null || preferencesUnavailable) && (
            <section
              aria-label="Notification delivery preferences"
              data-testid="alerts-preferences-section"
            >
              <div className="fx-page-header" style={{ marginBottom: '14px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Sliders size={18} color="var(--color-accent-violet)" aria-hidden="true" />
                  <h3 style={{ fontSize: '1.15rem', color: 'var(--color-text)', margin: 0 }}>
                    Delivery Preferences
                  </h3>
                </div>
                {preferences?.updated_at && (
                  <span style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>
                    Updated {preferences.updated_at}
                  </span>
                )}
              </div>

              {preferencesUnavailable ? (
                <div className="glass-card" style={{ padding: '16px 20px' }}>
                  <p style={{ margin: 0, color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>
                    Delivery preferences endpoint is unavailable on this backend instance.
                  </p>
                </div>
              ) : (
                preferences && (
                  <div
                    className="glass-card"
                    style={{
                      padding: '18px 22px',
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                      gap: '16px',
                    }}
                  >
                    {PREFERENCE_CHANNELS.map((channel) => (
                      <label
                        key={channel.key}
                        style={{
                          display: 'flex',
                          alignItems: 'flex-start',
                          gap: '10px',
                          cursor: 'pointer',
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={Boolean(preferences[channel.key])}
                          disabled={savingPrefKey !== null}
                          onChange={(e) =>
                            void handlePreferenceToggle(channel.key, e.target.checked)
                          }
                        />
                        <span>
                          <strong style={{ display: 'block', color: 'var(--color-text)' }}>
                            {channel.label}
                          </strong>
                          <span style={{ fontSize: '0.82rem', color: 'var(--color-text-muted)' }}>
                            {channel.hint}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                )
              )}
            </section>
          )}

          {(events !== null || eventsUnavailable) && (
            <section aria-label="Evaluated alert events" data-testid="alerts-events-section">
              <div className="fx-page-header" style={{ marginBottom: '14px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Activity size={18} color="var(--color-accent-coral)" aria-hidden="true" />
                  <h3 style={{ fontSize: '1.15rem', color: 'var(--color-text)', margin: 0 }}>
                    Evaluated Alert Events
                  </h3>
                </div>
                {!eventsUnavailable && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <label htmlFor="alert-events-rule-filter" className="fx-label" style={{ margin: 0 }}>
                      Rule filter
                    </label>
                    <select
                      id="alert-events-rule-filter"
                      className="fx-input"
                      style={{ width: 'auto', minWidth: '180px', padding: '6px 10px' }}
                      value={eventRuleFilter}
                      disabled={loadingEvents}
                      onChange={(e) => void handleEventFilterChange(e.target.value)}
                    >
                      <option value="">All rules</option>
                      {rules?.map((rule) => (
                        <option key={rule.rule_id} value={rule.rule_id}>
                          {rule.rule_name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>

              {eventsUnavailable ? (
                <div className="glass-card" style={{ padding: '16px 20px' }}>
                  <p style={{ margin: 0, color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>
                    Alert event history endpoint is unavailable on this backend instance.
                  </p>
                </div>
              ) : events && events.length === 0 ? (
                <EmptyState
                  icon={<Activity size={28} />}
                  title="No evaluated alert events"
                  message="Deduplicated rule evaluations will appear here once an active rule triggers."
                  testId="alerts-events-empty"
                />
              ) : (
                <div
                  data-testid="alerts-events-list"
                  style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}
                >
                  {events?.map((ev) => {
                    const ruleLabel =
                      ruleNameById.get(ev.rule_id) ??
                      (typeof ev.payload?.rule_name === 'string' ? ev.payload.rule_name : ev.rule_id);
                    return (
                      <div
                        key={ev.event_id}
                        className="glass-card"
                        style={{
                          padding: '14px 18px',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: '14px',
                          flexWrap: 'wrap',
                        }}
                      >
                        <div>
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: '8px',
                              marginBottom: '4px',
                              flexWrap: 'wrap',
                            }}
                          >
                            <span className="badge badge-info">{ev.event_type}</span>
                            <strong style={{ color: 'var(--color-text)' }}>{ruleLabel}</strong>
                          </div>
                          <div style={{ fontSize: '0.84rem', color: 'var(--color-text-muted)' }}>
                            {formatEventPayloadSummary(ev)}
                          </div>
                        </div>
                        <div style={{ textAlign: 'right' }}>
                          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', fontWeight: 600 }}>
                            {ev.created_at}
                          </div>
                          <div
                            style={{
                              fontSize: '0.72rem',
                              color: 'var(--color-text-muted)',
                              fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                            }}
                          >
                            {ev.dedupe_key}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
};
