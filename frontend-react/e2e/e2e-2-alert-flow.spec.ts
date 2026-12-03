import { expect, test } from '@playwright/test';
import {
  fulfillApiJson,
  fulfillApiOptions,
  resetE2EFixture,
  signInAndCompleteOnboarding,
} from './test-helpers';

type Rule = {
  rule_id: string;
  rule_name: string;
  condition_type: string;
  target_symbol_or_goal: string;
  comparison_operator: string;
  threshold_value: number;
  cooldown_minutes: number;
  is_active: boolean;
  created_at: string;
};

type Notification = {
  notification_id: string;
  rule_id: string | null;
  title: string;
  body: string;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  created_at: string;
  is_read: boolean;
};

test.describe('E2E 2: Alert rule to notification flow', () => {
  test('creates a threshold rule, displays its triggered event, and persists read state after reload', async ({
    page,
    request,
  }) => {
    await resetE2EFixture(request);

    const rules: Rule[] = [];
    const notifications: Notification[] = [];
    const events: Array<Record<string, unknown>> = [];
    let submittedRule: Record<string, unknown> | null = null;

    await page.route('**/api/v1/capabilities', async (route) => {
      if (route.request().method() === 'OPTIONS') {
        await fulfillApiOptions(route);
        return;
      }
      await fulfillApiJson(route, { capabilities: { goals: true, alerts: true, digital_twin: true } });
    });
    await page.route('**/api/v1/alerts/**', async (route) => {
      const request = route.request();
      if (request.method() === 'OPTIONS') {
        await fulfillApiOptions(route);
        return;
      }

      const path = new URL(request.url()).pathname;
      const method = request.method();
      if (path === '/api/v1/alerts/rules' && method === 'GET') {
        await fulfillApiJson(route, rules);
      } else if (path === '/api/v1/alerts/rules' && method === 'POST') {
        submittedRule = request.postDataJSON() as Record<string, unknown>;
        const rule: Rule = {
          rule_id: 'e2e-rule-1',
          rule_name: String(submittedRule.rule_name),
          condition_type: String(submittedRule.condition_type),
          target_symbol_or_goal: String(submittedRule.target_symbol_or_goal),
          comparison_operator: String(submittedRule.comparison_operator),
          threshold_value: Number(submittedRule.threshold_value),
          cooldown_minutes: Number(submittedRule.cooldown_minutes),
          is_active: true,
          created_at: '2026-12-03T00:00:00Z',
        };
        rules.push(rule);
        const notification: Notification = {
          notification_id: 'e2e-notification-1',
          rule_id: rule.rule_id,
          title: 'AAPL price threshold reached',
          body: 'AAPL crossed above $250.00 (fixture quote: $252.16).',
          severity: 'WARNING',
          created_at: '2026-12-03T00:00:01Z',
          is_read: false,
        };
        notifications.unshift(notification);
        events.unshift({
          event_id: 'e2e-event-1',
          rule_id: rule.rule_id,
          dedupe_key: 'e2e-aapl-price-2026-12-03',
          event_type: 'price',
          payload: { rule_name: rule.rule_name, symbol: 'AAPL', observed_price: '252.16', threshold_value: '250.00' },
          created_at: notification.created_at,
        });
        await fulfillApiJson(route, rule, 201);
      } else if (path === '/api/v1/alerts/notifications' && method === 'GET') {
        await fulfillApiJson(route, {
          unread_count: notifications.filter((item) => !item.is_read).length,
          notifications,
        });
      } else if (path.endsWith('/read') && method === 'POST') {
        const id = path.split('/').at(-2);
        const notification = notifications.find((item) => item.notification_id === id);
        if (!notification) {
          await fulfillApiJson(route, { code: 'NOT_FOUND', message: 'Notification not found.' }, 404);
          return;
        }
        notification.is_read = true;
        await fulfillApiJson(route, notification);
      } else if (path === '/api/v1/alerts/events' && method === 'GET') {
        await fulfillApiJson(route, events);
      } else if (path === '/api/v1/alerts/preferences' && method === 'GET') {
        await fulfillApiJson(route, { in_app_enabled: true, push_enabled: false, email_enabled: false, updated_at: '2026-12-03T00:00:00Z' });
      } else if (path === '/api/v1/alerts/preferences' && method === 'PATCH') {
        await fulfillApiJson(route, { ...request.postDataJSON(), in_app_enabled: true, updated_at: '2026-12-03T00:00:00Z' });
      } else if (path.startsWith('/api/v1/alerts/rules/') && method === 'PATCH') {
        const rule = rules.find((item) => item.rule_id === path.split('/').at(-1));
        if (!rule) {
          await fulfillApiJson(route, { code: 'NOT_FOUND', message: 'Rule not found.' }, 404);
          return;
        }
        Object.assign(rule, request.postDataJSON());
        await fulfillApiJson(route, rule);
      } else {
        await fulfillApiJson(route, { code: 'NOT_FOUND', message: `Unhandled fixture route: ${method} ${path}` }, 404);
      }
    });

    await signInAndCompleteOnboarding(page, 'Alert E2E');
    await page.getByRole('link', { name: 'Smart Alerts', exact: true }).click();
    await expect(page).toHaveURL(/\/alerts$/);
    await expect(page.getByTestId('alerts-notifications-empty')).toBeVisible();

    await page.getByRole('button', { name: 'New Alert Rule' }).first().click();
    await page.getByLabel('Rule Name').fill('AAPL crosses $250');
    await page.getByLabel('Condition Type').selectOption('PRICE_THRESHOLD');
    await page.getByLabel('Target Symbol or Goal').fill('AAPL');
    await page.getByLabel('Operator').selectOption('GT');
    await page.getByLabel('Threshold Value').fill('250');
    await page.getByLabel('Cooldown (Minutes)').fill('30');
    await page.getByRole('button', { name: 'Create Alert Rule' }).click();

    await expect(page.getByTestId('alerts-rules-list')).toContainText('AAPL crosses $250');
    expect(submittedRule).toMatchObject({
      rule_name: 'AAPL crosses $250',
      condition_type: 'PRICE_THRESHOLD',
      target_symbol_or_goal: 'AAPL',
      comparison_operator: 'GT',
      threshold_value: 250,
      cooldown_minutes: 30,
    });

    await page.getByRole('button', { name: 'Refresh' }).click();
    await expect(page.getByRole('heading', { name: 'AAPL price threshold reached' })).toBeVisible();
    await expect(page.getByTestId('alerts-events-list')).toContainText('AAPL crosses $250');
    await expect(page.getByTestId('alerts-unread-count')).toHaveText('1 unread');

    await page.getByRole('button', { name: 'Mark Read' }).click();
    await expect(page.getByTestId('alerts-unread-count')).toHaveText('0 unread');
    await expect(page.getByText('Read', { exact: true })).toBeVisible();

    await page.reload();
    await signInAndCompleteOnboarding(page, 'Alert E2E');
    await page.getByRole('link', { name: 'Smart Alerts', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'AAPL price threshold reached' })).toBeVisible();
    await expect(page.getByTestId('alerts-unread-count')).toHaveText('0 unread');
    await expect(page.getByRole('button', { name: 'Mark Read' })).toHaveCount(0);
  });
});


