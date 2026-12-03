import { expect, Page, test } from '@playwright/test';

const API_BASE_URL = `http://127.0.0.1:${process.env.FINEX_E2E_API_PORT || '8011'}`;

async function signInAndCompleteForApiWatchlist(
  page: Page,
  alias: 'learner-a' | 'learner-b',
  label: string,
): Promise<void> {
  let issuedAccessToken = '';
  const handler = async (response: import('@playwright/test').Response) => {
    if (response.url().endsWith('/api/v1/local-auth/mock-login') && response.status() === 200) {
      const payload = await response.json().catch(() => null);
      const token = payload?.data?.access_token;
      if (typeof token === 'string' && token.length > 0) {
        issuedAccessToken = token;
      }
    }
  };
  page.on('response', handler);

  await page.goto('/login');
  await page.getByRole('button', { name: `Sign in as ${alias}` }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
  expect(issuedAccessToken).toMatch(/^[A-Za-z0-9_-]{43}$/);
  page.off('response', handler);

  await page.evaluate((token) => {
    window.sessionStorage.setItem('finex_access_token', token);
  }, issuedAccessToken);

  await page.getByLabel(/I accept the educational notice/i).check();
  await page.getByRole('button', { name: 'Save consent choice' }).click();
  await expect(page.getByText('Consent choice saved on the local backend.')).toBeVisible();
  await page.getByLabel('Display label').fill(label);
  await page.getByLabel(/Beginner/i).check();
  await page.getByRole('button', { name: 'Complete onboarding' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test.describe('S8-ALL API-mode Watchlist E2E: Error State, Retry & Two-User Isolation', () => {
  test.beforeEach(async ({ request }) => {
    const resetResponse = await request.post(`${API_BASE_URL}/api/e2e/reset`);
    expect(resetResponse.ok()).toBeTruthy();
  });

  test('renders watchlist error state on HTTP 503 and recovers cleanly on Retry', async ({
    page,
  }) => {
    await signInAndCompleteForApiWatchlist(page, 'learner-a', 'Watchlist Error Tester');

    let failOnce = true;
    await page.route('**/api/v1/watchlists*', async (route) => {
      if (route.request().method() === 'GET' && failOnce) {
        failOnce = false;
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({
            success: false,
            error_code: 'WATCHLIST_UNAVAILABLE',
            error: {
              code: 'WATCHLIST_UNAVAILABLE',
              message: 'Watchlist storage temporarily unavailable.',
            },
          }),
        });
        return;
      }
      await route.continue();
    });

    await page.getByRole('link', { name: 'Watchlist' }).click();
    await expect(page).toHaveURL(/\/watchlist$/);
    await expect(page.getByTestId('watchlist-error')).toBeVisible();
    await expect(page.getByTestId('watchlist-error')).toContainText(
      'Watchlist storage temporarily unavailable.',
    );

    await page.unroute('**/api/v1/watchlists*');
    await page.getByRole('button', { name: 'Retry' }).click();
    await expect(page.getByTestId('watchlist-empty')).toBeVisible();
  });

  test('isolates HTTP /api/v1/watchlists per authenticated user across separate browser contexts', async ({
    browser,
  }) => {
    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    try {
      await signInAndCompleteForApiWatchlist(pageA, 'learner-a', 'Alice Watchlist');
      await pageA.getByRole('link', { name: 'Market Data' }).click();
      await expect(pageA.getByTestId('market-mode-badge')).toContainText('Live API');

      await pageA.getByLabel('Search securities').fill('AAPL');
      await pageA.getByRole('button', { name: 'Search' }).click();
      await pageA.getByRole('button', { name: /AAPL.*Apple Inc/i }).click();
      await expect(pageA.getByText('227.16 USD')).toBeVisible();
      await pageA.getByRole('button', { name: 'Add to Watchlist' }).click();
      await expect(pageA.getByRole('button', { name: 'On Watchlist' })).toBeVisible();

      await pageA.getByRole('link', { name: 'Watchlist' }).click();
      await expect(pageA.getByTestId('watchlist-freshness-badge-AAPL')).toBeVisible();

      // Context B signs in as learner-b -> must see an empty watchlist, never learner-a's AAPL
      await signInAndCompleteForApiWatchlist(pageB, 'learner-b', 'Bob Watchlist');
      await pageB.getByRole('link', { name: 'Watchlist' }).click();
      await expect(pageB.getByTestId('watchlist-empty')).toBeVisible();
      await expect(pageB.getByTestId('watchlist-freshness-badge-AAPL')).toHaveCount(0);

      // Context A removes AAPL -> shows explicit empty state
      await pageA.getByRole('button', { name: 'Remove AAPL from watchlist' }).click();
      await expect(pageA.getByTestId('watchlist-empty')).toBeVisible();
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
