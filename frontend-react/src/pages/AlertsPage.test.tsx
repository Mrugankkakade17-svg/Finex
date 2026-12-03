import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AlertsPage } from './AlertsPage';
import { LocalApplicationShell } from '../components/LocalApplicationShell';
import { LocalSessionProvider, useLocalSession } from '../context/LocalSessionContext';
import { AuthProvider } from '../context/AuthContext';
import { clearActiveAuthSession, realAuthService } from '../services/authService';
import {
  AlertEvent,
  AlertRule,
  AlertRuleCreateInput,
  AlertRulePatchInput,
  NotificationItem,
  NotificationPreferences,
  NotificationPreferencesPatchInput,
  PlatformApiClient,
  PlatformApiError,
  setActiveLocalSessionToken,
  setLatestUnreadNotificationCount,
} from '../services/platformApi';
import { completedState, journeyClientMock } from '../testHelpers/localApplication';

function makeApi(overrides: Partial<PlatformApiClient> = {}): PlatformApiClient {
  return {
    getCapabilities: jest.fn(async () => ({ mounted: false, capabilities: {} })),
    listGoals: jest.fn(async () => []),
    createGoal: jest.fn(),
    getGoal: jest.fn(),
    listAlertRules: jest.fn(async () => []),
    createAlertRule: jest.fn(),
    updateAlertRule: jest.fn(),
    deleteAlertRule: jest.fn(),
    listNotifications: jest.fn(async () => ({ unread_count: 0, notifications: [] })),
    markNotificationRead: jest.fn(),
    getNotificationPreferences: jest.fn(async () => ({
      in_app_enabled: true,
      push_enabled: false,
      email_enabled: false,
      updated_at: '2026-12-01T10:00:00Z',
    })),
    updateNotificationPreferences: jest.fn(),
    listAlertEvents: jest.fn(async () => []),
    getObservability: jest.fn(),
    listFlags: jest.fn(async () => []),
    toggleFlag: jest.fn(),
    getPreflight: jest.fn(),
    ...overrides,
  };
}

describe('AlertsPage', () => {
  afterEach(() => {
    cleanup();
    act(() => {
      setLatestUnreadNotificationCount(null);
    });
  });

  test('shows loading then empty states when no notifications, rules, or events exist', async () => {
    let resolveNotifs!: (v: { unread_count: number; notifications: NotificationItem[] }) => void;
    const api = makeApi({
      listNotifications: jest.fn(
        () =>
          new Promise((resolve) => {
            resolveNotifs = resolve;
          })
      ),
    });

    render(<AlertsPage api={api} />);
    expect(screen.getByTestId('alerts-loading')).toBeInTheDocument();
    expect(screen.getByTestId('alerts-capability-banner')).toHaveTextContent('ANALYTICAL');

    resolveNotifs({ unread_count: 0, notifications: [] });
    expect(await screen.findByTestId('alerts-notifications-empty')).toBeInTheDocument();
    expect(screen.getByTestId('alerts-rules-empty')).toBeInTheDocument();
    expect(screen.getByTestId('alerts-events-empty')).toBeInTheDocument();
    expect(screen.getByTestId('alerts-preferences-section')).toBeInTheDocument();
  });

  test('shows error state and retries cleanly', async () => {
    const listNotifications = jest
      .fn()
      .mockRejectedValueOnce(new PlatformApiError('Auth required', 'AUTHENTICATION_REQUIRED', 401))
      .mockResolvedValueOnce({ unread_count: 0, notifications: [] });
    const api = makeApi({ listNotifications });

    render(<AlertsPage api={api} />);
    expect(await screen.findByTestId('alerts-error')).toHaveTextContent('Auth required');

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('alerts-notifications-empty')).toBeInTheDocument();
  });

  test('mark read and rule creation/deletion persist across reload', async () => {
    let notifications: NotificationItem[] = [
      {
        notification_id: 'n-1',
        rule_id: 'r-1',
        title: 'AAPL Threshold Hit',
        body: 'AAPL moved above 200',
        severity: 'INFO',
        created_at: '2026-11-26T10:00:00Z',
        is_read: false,
      },
      {
        notification_id: 'n-2',
        rule_id: 'r-1',
        title: 'Portfolio Drift Notice',
        body: 'Drift stayed within bounds',
        severity: 'WARNING',
        created_at: '2026-11-26T08:00:00Z',
        is_read: true,
      },
    ];
    let rules: AlertRule[] = [
      {
        rule_id: 'r-1',
        rule_name: 'AAPL > 200',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'AAPL',
        comparison_operator: 'GT',
        threshold_value: 200,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-11-26T09:00:00Z',
      },
    ];

    const api = makeApi({
      listNotifications: jest.fn(async () => ({
        unread_count: notifications.filter((n) => !n.is_read).length,
        notifications: notifications.map((n) => ({ ...n })),
      })),
      markNotificationRead: jest.fn(async (id: string) => {
        notifications = notifications.map((n) =>
          n.notification_id === id ? { ...n, is_read: true } : n
        );
        return notifications.find((n) => n.notification_id === id)!;
      }),
      listAlertRules: jest.fn(async () => rules.map((r) => ({ ...r }))),
      createAlertRule: jest.fn(async (input: AlertRuleCreateInput) => {
        const created: AlertRule = {
          rule_id: `r-${rules.length + 1}`,
          ...input,
          is_active: true,
          created_at: '2026-11-26T10:05:00Z',
        };
        rules = [...rules, created];
        return created;
      }),
      deleteAlertRule: jest.fn(async (id: string) => {
        rules = rules.filter((r) => r.rule_id !== id);
        return { rule_id: id, deleted: true };
      }),
    });

    const { unmount } = render(<AlertsPage api={api} />);
    await screen.findByText('AAPL Threshold Hit');
    expect(screen.getByTestId('alerts-unread-count')).toHaveTextContent('1 unread');
    expect(screen.getByTestId('alerts-indicator-status')).toHaveTextContent('1 active');

    fireEvent.click(screen.getByRole('button', { name: /Unread only/i }));
    expect(screen.getByText('AAPL Threshold Hit')).toBeInTheDocument();
    expect(screen.queryByText('Portfolio Drift Notice')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Mark All as Read' }));
    await waitFor(() => {
      expect(screen.getByTestId('alerts-unread-count')).toHaveTextContent('0 unread');
    });
    expect(screen.getByTestId('alerts-indicator-status')).toHaveTextContent('All caught up');
    expect(screen.getByTestId('alerts-notifications-unread-empty')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /New Alert Rule/i }));
    fireEvent.change(screen.getByLabelText('Rule Name'), { target: { value: 'NVDA Drop' } });
    fireEvent.change(screen.getByLabelText('Target Symbol or Goal'), { target: { value: 'NVDA' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create Alert Rule' }));

    expect(
      await within(screen.getByTestId('alerts-rules-list')).findByText('NVDA Drop')
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Delete rule AAPL > 200' }));
    await waitFor(() => {
      expect(
        within(screen.getByTestId('alerts-rules-list')).queryByText('AAPL > 200')
      ).not.toBeInTheDocument();
    });

    unmount();
    render(<AlertsPage api={api} />);

    const reloadedRules = await screen.findByTestId('alerts-rules-list');
    expect(within(reloadedRules).getByText('NVDA Drop')).toBeInTheDocument();
    expect(screen.getByTestId('alerts-unread-count')).toHaveTextContent('0 unread');
    expect(within(reloadedRules).queryByText('AAPL > 200')).not.toBeInTheDocument();
  });

  test('rule pause/edit, delivery preferences, and alert event filtering persist across reload', async () => {
    let rules: AlertRule[] = [
      {
        rule_id: 'r-1',
        rule_name: 'AAPL > 200',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'AAPL',
        comparison_operator: 'GT',
        threshold_value: 200,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-11-26T09:00:00Z',
      },
      {
        rule_id: 'r-2',
        rule_name: 'NVDA Drop',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'NVDA',
        comparison_operator: 'LT',
        threshold_value: 120,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-11-26T09:30:00Z',
      },
    ];
    let preferences: NotificationPreferences = {
      in_app_enabled: true,
      push_enabled: false,
      email_enabled: false,
      updated_at: '2026-11-26T09:00:00Z',
    };
    const events: AlertEvent[] = [
      {
        event_id: 'ev-1',
        rule_id: 'r-1',
        dedupe_key: 'price:AAPL:initial',
        event_type: 'price',
        payload: {
          rule_name: 'AAPL > 200',
          target: 'AAPL',
          operator: 'GT',
          threshold: 200,
          observed_value: 204.5,
        },
        created_at: '2026-11-26T10:00:00Z',
      },
    ];

    const api = makeApi({
      listAlertRules: jest.fn(async () => rules.map((r) => ({ ...r }))),
      updateAlertRule: jest.fn(async (id: string, patch: AlertRulePatchInput) => {
        rules = rules.map((r) => (r.rule_id === id ? { ...r, ...patch } : r));
        return rules.find((r) => r.rule_id === id)!;
      }),
      getNotificationPreferences: jest.fn(async () => ({ ...preferences })),
      updateNotificationPreferences: jest.fn(async (patch: NotificationPreferencesPatchInput) => {
        preferences = {
          ...preferences,
          ...patch,
          updated_at: '2026-11-26T10:15:00Z',
        };
        return { ...preferences };
      }),
      listAlertEvents: jest.fn(async (opts) =>
        events.filter((ev) => !opts?.ruleId || ev.rule_id === opts.ruleId)
      ),
    });

    const { unmount } = render(<AlertsPage api={api} />);
    const rulesList = await screen.findByTestId('alerts-rules-list');
    expect(within(rulesList).getByText('NVDA Drop')).toBeInTheDocument();
    expect(screen.getByTestId('alert-rule-status-r-2')).toHaveTextContent('Active');

    fireEvent.click(screen.getByRole('button', { name: 'Pause rule NVDA Drop' }));
    await waitFor(() => {
      expect(screen.getByTestId('alert-rule-status-r-2')).toHaveTextContent('Paused');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Edit rule NVDA Drop' }));
    const editForm = screen.getByTestId('alert-rule-edit-form-r-2');
    fireEvent.change(within(editForm).getByLabelText('Edit Rule Name'), {
      target: { value: 'NVDA Drop Adjusted' },
    });
    fireEvent.change(within(editForm).getByLabelText('Edit Threshold'), {
      target: { value: '185' },
    });
    fireEvent.click(within(editForm).getByRole('button', { name: 'Save Rule Changes' }));
    expect(
      await within(screen.getByTestId('alerts-rules-list')).findByText('NVDA Drop Adjusted')
    ).toBeInTheDocument();

    const pushCheckbox = screen.getByRole('checkbox', { name: /Push notifications/i });
    expect(pushCheckbox).not.toBeChecked();
    fireEvent.click(pushCheckbox);
    await waitFor(() => {
      expect(screen.getByRole('checkbox', { name: /Push notifications/i })).toBeChecked();
    });

    expect(screen.getByTestId('alerts-events-list')).toHaveTextContent('Observed: 204.5');
    fireEvent.change(screen.getByLabelText('Rule filter'), { target: { value: 'r-2' } });
    expect(await screen.findByTestId('alerts-events-empty')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Rule filter'), { target: { value: '' } });
    expect(await screen.findByTestId('alerts-events-list')).toBeInTheDocument();

    unmount();
    render(<AlertsPage api={api} />);

    const reloadedRules = await screen.findByTestId('alerts-rules-list');
    expect(within(reloadedRules).getByText('NVDA Drop Adjusted')).toBeInTheDocument();
    expect(screen.getByTestId('alert-rule-status-r-2')).toHaveTextContent('Paused');
    expect(screen.getByRole('checkbox', { name: /Push notifications/i })).toBeChecked();
    expect(screen.getByTestId('alerts-events-list')).toHaveTextContent('Observed: 204.5');
  });

  test('validates rule edit fields and shows graceful fallback if S7-PA02 endpoints return 404', async () => {
    const api = makeApi({
      listAlertRules: jest.fn(async () => [
        {
          rule_id: 'r-1',
          rule_name: 'AAPL > 200',
          condition_type: 'PRICE_THRESHOLD',
          target_symbol_or_goal: 'AAPL',
          comparison_operator: 'GT',
          threshold_value: 200,
          cooldown_minutes: 60,
          is_active: true,
          created_at: '2026-11-26T09:00:00Z',
        },
      ]),
      getNotificationPreferences: jest
        .fn()
        .mockRejectedValue(new PlatformApiError('Not found', 'NOT_FOUND', 404)),
      listAlertEvents: jest
        .fn()
        .mockRejectedValue(new PlatformApiError('Not found', 'NOT_FOUND', 404)),
    });

    render(<AlertsPage api={api} />);
    await screen.findByText('AAPL > 200');
    expect(screen.getByTestId('alerts-preferences-section')).toHaveTextContent(
      'Delivery preferences endpoint is unavailable'
    );
    expect(screen.getByTestId('alerts-events-section')).toHaveTextContent(
      'Alert event history endpoint is unavailable'
    );

    fireEvent.click(screen.getByRole('button', { name: 'Edit rule AAPL > 200' }));
    const editForm = screen.getByTestId('alert-rule-edit-form-r-1');
    fireEvent.change(within(editForm).getByLabelText('Edit Rule Name'), { target: { value: 'A' } });
    fireEvent.click(within(editForm).getByRole('button', { name: 'Save Rule Changes' }));

    expect(await screen.findByTestId('alerts-action-error')).toHaveTextContent(
      'Rule name must be between 2 and 80 characters.'
    );
    expect(api.updateAlertRule).not.toHaveBeenCalled();
  });

  test('surfaces preference update error without fabricating saved toggle state', async () => {
    const api = makeApi({
      updateNotificationPreferences: jest
        .fn()
        .mockRejectedValue(new PlatformApiError('Permission denied', 'FORBIDDEN', 403)),
    });

    render(<AlertsPage api={api} />);
    const pushCheckbox = await screen.findByRole('checkbox', { name: /Push notifications/i });
    expect(pushCheckbox).not.toBeChecked();

    fireEvent.click(pushCheckbox);
    expect(await screen.findByTestId('alerts-action-error')).toHaveTextContent('Permission denied');
    expect(screen.getByRole('checkbox', { name: /Push notifications/i })).not.toBeChecked();
  });

  test('disables Pause/Resume and Edit with endpoint-unavailable message when Pause/Resume PATCH returns 404', async () => {
    let rules: AlertRule[] = [
      {
        rule_id: 'r-1',
        rule_name: 'AAPL > 200',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'AAPL',
        comparison_operator: 'GT',
        threshold_value: 200,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-11-26T09:00:00Z',
      },
    ];
    let notifications: NotificationItem[] = [
      {
        notification_id: 'n-1',
        rule_id: 'r-1',
        title: 'AAPL Hit',
        body: 'Triggered above 200',
        severity: 'INFO',
        created_at: '2026-11-26T10:00:00Z',
        is_read: false,
      },
    ];
    let preferences: NotificationPreferences = {
      in_app_enabled: true,
      push_enabled: false,
      email_enabled: false,
      updated_at: '2026-11-26T09:00:00Z',
    };

    const updateAlertRule = jest
      .fn()
      .mockRejectedValue(new PlatformApiError('Not Found', 'NOT_FOUND', 404));
    const api = makeApi({
      listNotifications: jest.fn(async () => ({
        unread_count: notifications.filter((n) => !n.is_read).length,
        notifications: notifications.map((n) => ({ ...n })),
      })),
      markNotificationRead: jest.fn(async (id: string) => {
        notifications = notifications.map((n) =>
          n.notification_id === id ? { ...n, is_read: true } : n
        );
        return notifications[0];
      }),
      listAlertRules: jest.fn(async () => rules.map((r) => ({ ...r }))),
      createAlertRule: jest.fn(async (input: AlertRuleCreateInput) => {
        const created: AlertRule = {
          rule_id: 'r-2',
          ...input,
          is_active: true,
          created_at: '2026-11-26T10:05:00Z',
        };
        rules = [...rules, created];
        return created;
      }),
      updateAlertRule,
      getNotificationPreferences: jest.fn(async () => ({ ...preferences })),
      updateNotificationPreferences: jest.fn(async (patch: NotificationPreferencesPatchInput) => {
        preferences = { ...preferences, ...patch, updated_at: '2026-11-26T10:10:00Z' };
        return { ...preferences };
      }),
    });

    render(<AlertsPage api={api} />);
    const rulesList = await screen.findByTestId('alerts-rules-list');
    expect(within(rulesList).getByText('AAPL > 200')).toBeInTheDocument();

    const pauseBtn = screen.getByRole('button', { name: 'Pause rule AAPL > 200' });
    const editBtn = screen.getByRole('button', { name: 'Edit rule AAPL > 200' });
    fireEvent.click(pauseBtn);

    const statusNotice = await screen.findByTestId('alerts-rule-patch-unavailable');
    expect(statusNotice).toHaveAttribute('role', 'status');
    expect(statusNotice).toHaveTextContent(/endpoint unavailable/i);
    expect(pauseBtn).toBeDisabled();
    expect(editBtn).toBeDisabled();
    expect(screen.getByTestId('alert-rule-status-r-1')).toHaveTextContent('Active');
    expect(screen.queryByTestId('alerts-action-error')).not.toBeInTheDocument();
    expect(updateAlertRule).toHaveBeenCalledTimes(1);

    fireEvent.click(pauseBtn);
    fireEvent.click(editBtn);
    expect(screen.queryByTestId('alert-rule-edit-form-r-1')).not.toBeInTheDocument();
    expect(updateAlertRule).toHaveBeenCalledTimes(1);

    // Unrelated features remain functional, and new rules inherit disabled PATCH actions without extra calls
    fireEvent.click(screen.getByRole('button', { name: 'Mark Read' }));
    await waitFor(() => {
      expect(screen.getByTestId('alerts-unread-count')).toHaveTextContent('0 unread');
    });

    fireEvent.click(screen.getByRole('checkbox', { name: /Push notifications/i }));
    await waitFor(() => {
      expect(screen.getByRole('checkbox', { name: /Push notifications/i })).toBeChecked();
    });

    fireEvent.click(screen.getByRole('button', { name: /New Alert Rule/i }));
    fireEvent.change(screen.getByLabelText('Rule Name'), { target: { value: 'MSFT Watch' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create Alert Rule' }));
    expect(
      await within(screen.getByTestId('alerts-rules-list')).findByText('MSFT Watch')
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Pause rule MSFT Watch' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Edit rule MSFT Watch' })).toBeDisabled();
    expect(updateAlertRule).toHaveBeenCalledTimes(1);
  });

  test('disables Pause/Resume and Edit on 405 Edit PATCH without mutating rule and recovers on Refresh', async () => {
    let rules: AlertRule[] = [
      {
        rule_id: 'r-1',
        rule_name: 'AAPL > 200',
        condition_type: 'PRICE_THRESHOLD',
        target_symbol_or_goal: 'AAPL',
        comparison_operator: 'GT',
        threshold_value: 200,
        cooldown_minutes: 60,
        is_active: true,
        created_at: '2026-11-26T09:00:00Z',
      },
    ];
    const updateAlertRule = jest
      .fn()
      .mockRejectedValueOnce(new PlatformApiError('Method Not Allowed', 'API_ERROR', 405))
      .mockImplementationOnce(async (id: string, patch: AlertRulePatchInput) => {
        rules = rules.map((r) => (r.rule_id === id ? { ...r, ...patch } : r));
        return rules[0];
      });

    const api = makeApi({
      listAlertRules: jest.fn(async () => rules.map((r) => ({ ...r }))),
      updateAlertRule,
    });

    render(<AlertsPage api={api} />);
    const rulesList = await screen.findByTestId('alerts-rules-list');
    expect(within(rulesList).getByText('AAPL > 200')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Edit rule AAPL > 200' }));
    const editForm = screen.getByTestId('alert-rule-edit-form-r-1');
    fireEvent.change(within(editForm).getByLabelText('Edit Rule Name'), {
      target: { value: 'Fake Local Update' },
    });
    fireEvent.change(within(editForm).getByLabelText('Edit Threshold'), {
      target: { value: '999' },
    });
    fireEvent.click(within(editForm).getByRole('button', { name: 'Save Rule Changes' }));

    const notice = await screen.findByTestId('alerts-rule-patch-unavailable');
    expect(notice).toHaveTextContent(/endpoint unavailable/i);
    expect(screen.queryByTestId('alert-rule-edit-form-r-1')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Pause rule AAPL > 200' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Edit rule AAPL > 200' })).toBeDisabled();
    expect(screen.getByTestId('alerts-rules-list')).toHaveTextContent('AAPL > 200');
    expect(screen.getByTestId('alerts-rules-list')).not.toHaveTextContent('Fake Local Update');
    expect(screen.getByTestId('alerts-rules-list')).toHaveTextContent('200');
    expect(screen.queryByTestId('alerts-action-error')).not.toBeInTheDocument();

    // Refresh resets unavailable flag once backend supports PATCH
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await waitFor(() => {
      expect(screen.queryByTestId('alerts-rule-patch-unavailable')).not.toBeInTheDocument();
    });
    const reenabledPause = screen.getByRole('button', { name: 'Pause rule AAPL > 200' });
    expect(reenabledPause).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Edit rule AAPL > 200' })).toBeEnabled();

    fireEvent.click(reenabledPause);
    await waitFor(() => {
      expect(screen.getByTestId('alert-rule-status-r-1')).toHaveTextContent('Paused');
    });
  });

  test('does not misclassify 401, 403, 409, 422, 500, or network errors as endpoint-unavailable', async () => {
    const errors: PlatformApiError[] = [
      new PlatformApiError('Authentication required', 'AUTHENTICATION_REQUIRED', 401),
      new PlatformApiError('Permission denied', 'FORBIDDEN', 403),
      new PlatformApiError('Rule conflict detected', 'CONFLICT', 409),
      new PlatformApiError('Threshold invalid', 'VALIDATION_ERROR', 422),
      new PlatformApiError('Internal server failure', 'API_ERROR', 500),
      new PlatformApiError('FinEx API unreachable', 'API_UNAVAILABLE'),
    ];
    const editErrors: PlatformApiError[] = [
      new PlatformApiError('Permission denied on edit', 'FORBIDDEN', 403),
      new PlatformApiError('Server failure on edit', 'API_ERROR', 500),
    ];
    const updateAlertRule = jest.fn();
    for (const err of [...errors, ...editErrors]) {
      updateAlertRule.mockRejectedValueOnce(err);
    }

    const api = makeApi({
      listAlertRules: jest.fn(async () => [
        {
          rule_id: 'r-1',
          rule_name: 'AAPL > 200',
          condition_type: 'PRICE_THRESHOLD',
          target_symbol_or_goal: 'AAPL',
          comparison_operator: 'GT',
          threshold_value: 200,
          cooldown_minutes: 60,
          is_active: true,
          created_at: '2026-11-26T09:00:00Z',
        },
      ]),
      updateAlertRule,
    });

    render(<AlertsPage api={api} />);
    const rulesList = await screen.findByTestId('alerts-rules-list');
    expect(within(rulesList).getByText('AAPL > 200')).toBeInTheDocument();

    for (const err of errors) {
      fireEvent.click(screen.getByRole('button', { name: 'Pause rule AAPL > 200' }));
      expect(await screen.findByTestId('alerts-action-error')).toHaveTextContent(err.message);
      expect(screen.queryByTestId('alerts-rule-patch-unavailable')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Pause rule AAPL > 200' })).toBeEnabled();
      expect(screen.getByRole('button', { name: 'Edit rule AAPL > 200' })).toBeEnabled();
      expect(screen.getByTestId('alert-rule-status-r-1')).toHaveTextContent('Active');
    }

    fireEvent.click(screen.getByRole('button', { name: 'Edit rule AAPL > 200' }));
    const editForm = screen.getByTestId('alert-rule-edit-form-r-1');
    for (const err of editErrors) {
      fireEvent.click(within(editForm).getByRole('button', { name: 'Save Rule Changes' }));
      expect(await screen.findByTestId('alerts-action-error')).toHaveTextContent(err.message);
      expect(screen.queryByTestId('alerts-rule-patch-unavailable')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Pause rule AAPL > 200' })).toBeEnabled();
      expect(screen.getByRole('button', { name: 'Edit rule AAPL > 200' })).toBeEnabled();
    }
  });

  test('syncs shell notification indicator in real time and resets on user sign-out', async () => {
    const { client } = journeyClientMock(completedState());
    let notifications: NotificationItem[] = [
      {
        notification_id: 'n-shell-1',
        rule_id: 'r-1',
        title: 'Goal Drift Alert',
        body: 'Monthly contribution needs +$50',
        severity: 'WARNING',
        created_at: '2026-12-01T12:00:00Z',
        is_read: false,
      },
    ];
    const api = makeApi({
      listNotifications: jest.fn(async () => ({
        unread_count: notifications.filter((n) => !n.is_read).length,
        notifications: notifications.map((n) => ({ ...n })),
      })),
      markNotificationRead: jest.fn(async (id: string) => {
        notifications = notifications.map((n) =>
          n.notification_id === id ? { ...n, is_read: true } : n
        );
        return notifications.find((n) => n.notification_id === id)!;
      }),
    });

    function SessionControls() {
      const session = useLocalSession();
      if (session.user) return null;
      return (
        <button type="button" onClick={() => void session.login('learner-a')}>
          Login test persona
        </button>
      );
    }

    render(
      <AuthProvider>
        <LocalSessionProvider client={client}>
          <MemoryRouter initialEntries={['/alerts']}>
            <LocalApplicationShell>
              <SessionControls />
              <AlertsPage api={api} />
            </LocalApplicationShell>
          </MemoryRouter>
        </LocalSessionProvider>
      </AuthProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: 'Login test persona' }));
    await screen.findByTestId('local-persona');
    await screen.findByText('Goal Drift Alert');

    expect(screen.getByTestId('nav-notification-indicator')).toHaveTextContent('1');
    expect(screen.getByTestId('sidebar-alerts-unread-badge')).toHaveTextContent('1');

    fireEvent.click(screen.getByRole('button', { name: 'Mark Read' }));
    await waitFor(() => {
      expect(screen.queryByTestId('sidebar-alerts-unread-badge')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('nav-notification-indicator')).toHaveTextContent('Alerts');

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() => {
      expect(screen.queryByTestId('nav-notification-indicator')).not.toBeInTheDocument();
    });
  });

  describe('default platformApi path with authenticated session', () => {
    const originalFetch = globalThis.fetch;

    afterEach(() => {
      globalThis.fetch = originalFetch;
      clearActiveAuthSession();
      setActiveLocalSessionToken(null);
      setLatestUnreadNotificationCount(null);
    });

    test('default AlertsPage sends Authorization Bearer header on notifications, rules, preferences, and events', async () => {
      const fetchMock = jest.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
        const target = String(url);
        if (target.endsWith('/api/v1/auth/login')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: {
                access_token: 'alerts.jwt.token',
                refresh_token: 'alerts.refresh.token',
                token_type: 'bearer',
              },
            }),
          } as Response;
        }
        if (target.endsWith('/api/v1/capabilities')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: true, data: { capabilities: { alerts: true } } }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/notifications')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: true, data: { unread_count: 0, notifications: [] } }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/preferences')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: {
                in_app_enabled: true,
                push_enabled: false,
                email_enabled: false,
                updated_at: '2026-12-01T10:00:00Z',
              },
            }),
          } as Response;
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ success: true, data: [] }),
        } as Response;
      });
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      await realAuthService.login('nilisha@finex.app', 'Password123!');
      render(<AlertsPage />);

      expect(await screen.findByTestId('alerts-notifications-empty')).toBeInTheDocument();
      for (const suffix of [
        '/api/v1/alerts/notifications',
        '/api/v1/alerts/rules',
        '/api/v1/alerts/preferences',
        '/api/v1/alerts/events?limit=50',
      ]) {
        const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith(suffix));
        expect(call).toBeDefined();
        expect((call?.[1] as RequestInit).headers).toEqual(
          expect.objectContaining({ Authorization: 'Bearer alerts.jwt.token' })
        );
      }
    });

    test('default platformApi propagates HTTP 405 on rule PATCH to disable controls cleanly', async () => {
      const fetchMock = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
        const target = String(url);
        if (target.endsWith('/api/v1/auth/login')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: {
                access_token: 'alerts.jwt.token',
                refresh_token: 'alerts.refresh.token',
                token_type: 'bearer',
              },
            }),
          } as Response;
        }
        if (target.endsWith('/api/v1/capabilities')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: true, data: { capabilities: { alerts: true } } }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/notifications')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: true, data: { unread_count: 0, notifications: [] } }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/rules')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: [
                {
                  rule_id: 'r-http-1',
                  rule_name: 'NIFTY Watch',
                  condition_type: 'PRICE_THRESHOLD',
                  target_symbol_or_goal: 'NIFTY50',
                  comparison_operator: 'GT',
                  threshold_value: 25000,
                  cooldown_minutes: 60,
                  is_active: true,
                  created_at: '2026-12-01T10:00:00Z',
                },
              ],
            }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/rules/r-http-1') && init?.method === 'PATCH') {
          return {
            ok: false,
            status: 405,
            json: async () => ({ detail: 'Method Not Allowed' }),
          } as Response;
        }
        if (target.endsWith('/api/v1/alerts/preferences')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: {
                in_app_enabled: true,
                push_enabled: false,
                email_enabled: false,
                updated_at: '2026-12-01T10:00:00Z',
              },
            }),
          } as Response;
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ success: true, data: [] }),
        } as Response;
      });
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      await realAuthService.login('nilisha@finex.app', 'Password123!');
      render(<AlertsPage />);

      const rulesList = await screen.findByTestId('alerts-rules-list');
      expect(within(rulesList).getByText('NIFTY Watch')).toBeInTheDocument();
      fireEvent.click(screen.getByRole('button', { name: 'Pause rule NIFTY Watch' }));

      const unavailableNotice = await screen.findByTestId('alerts-rule-patch-unavailable');
      expect(unavailableNotice).toHaveTextContent(/endpoint unavailable/i);
      expect(screen.getByRole('button', { name: 'Pause rule NIFTY Watch' })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Edit rule NIFTY Watch' })).toBeDisabled();
      expect(screen.getByTestId('alert-rule-status-r-http-1')).toHaveTextContent('Active');
    });
  });
});
