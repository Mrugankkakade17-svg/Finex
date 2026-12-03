import { expect, type APIRequestContext, type Page, type Route } from '@playwright/test';

const API_BASE_URL = `http://127.0.0.1:${process.env.FINEX_E2E_API_PORT || '8010'}`;
const APP_ORIGIN = `http://127.0.0.1:${process.env.FINEX_E2E_APP_PORT || '3000'}`;

export async function resetE2EFixture(request: APIRequestContext): Promise<void> {
  const response = await request.post(`${API_BASE_URL}/api/e2e/reset`);
  expect(response.ok()).toBeTruthy();
}

export async function signInAndCompleteOnboarding(page: Page, displayName: string): Promise<void> {
  let issuedAccessToken = '';
  page.on('response', async (response) => {
    if (
      response.url().endsWith('/api/v1/local-auth/mock-login') &&
      response.status() === 200
    ) {
      const payload = await response.json().catch(() => null);
      const token = payload?.data?.access_token;
      if (typeof token === 'string') issuedAccessToken = token;
    }
  });

  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Choose a local persona' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign in as learner-a' }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole('heading', { name: 'Your local onboarding' })).toBeVisible();
  expect(issuedAccessToken).toMatch(/^[A-Za-z0-9_-]{43}$/);

  await page.evaluate((token) => {
    window.sessionStorage.setItem('finex_access_token', token);
  }, issuedAccessToken);
  await page.getByLabel(/I accept the educational notice/i).check();
  await page.getByRole('button', { name: 'Save consent choice' }).click();
  await expect(page.getByText('Consent choice saved on the local backend.')).toBeVisible();
  await page.getByLabel('Display label').fill(displayName);
  await page.getByLabel(/Beginner/i).check();
  await page.getByRole('button', { name: 'Complete onboarding' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByTestId('local-persona')).toContainText(`${displayName} · learner-a`);
}

export async function fulfillApiJson(
  route: Route,
  data: unknown,
  status = 200,
): Promise<void> {
  await route.fulfill({
    status,
    contentType: 'application/json',
    headers: {
      'Access-Control-Allow-Origin': APP_ORIGIN,
      'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Correlation-ID',
    },
    body: JSON.stringify({
      success: true,
      message: 'Fixture response',
      data,
      meta: { apiVersion: 'v1', dataAsOf: null, dataStatus: 'CACHED' },
    }),
  });
}

export async function fulfillApiOptions(route: Route): Promise<void> {
  await route.fulfill({
    status: 204,
    headers: {
      'Access-Control-Allow-Origin': APP_ORIGIN,
      'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Correlation-ID',
    },
  });
}

