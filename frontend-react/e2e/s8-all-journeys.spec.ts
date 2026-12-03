import { expect, Page, test } from '@playwright/test';

const API_BASE_URL = `http://127.0.0.1:${process.env.FINEX_E2E_API_PORT || '8010'}`;

async function signInOnLogin(
  page: Page,
  alias: 'learner-a' | 'learner-b',
  options: { syncPaperToken?: boolean } = {},
): Promise<string> {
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
  await expect(page.getByRole('heading', { name: 'Choose a local persona' })).toBeVisible();
  await page.getByRole('button', { name: `Sign in as ${alias}` }).click();
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole('heading', { name: 'Your local onboarding' })).toBeVisible();
  expect(issuedAccessToken).toMatch(/^[A-Za-z0-9_-]{43}$/);

  page.off('response', handler);

  if (options.syncPaperToken) {
    await page.evaluate((token) => {
      window.sessionStorage.setItem('finex_access_token', token);
    }, issuedAccessToken);
  }
  return issuedAccessToken;
}

async function acceptConsentAndCompleteOnboarding(
  page: Page,
  displayLabel: string,
): Promise<void> {
  await page.getByLabel(/I accept the educational notice/i).check();
  await page.getByRole('button', { name: 'Save consent choice' }).click();
  await expect(page.getByText('Consent choice saved on the local backend.')).toBeVisible();
  await page.getByLabel('Display label').fill(displayLabel);
  await page.getByLabel(/Beginner/i).check();
  await page.getByRole('button', { name: 'Complete onboarding' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test.describe('S8-ALL Fixture E2E: Auth, Consent, Two-User Isolation, Watchlist & Paper Edge Cases', () => {
  test.beforeEach(async ({ request }) => {
    const resetResponse = await request.post(`${API_BASE_URL}/api/e2e/reset`);
    expect(resetResponse.ok()).toBeTruthy();
  });

  test('1. supports consent decline gating and explicit consent withdrawal locking protected routes', async ({
    page,
  }) => {
    await signInOnLogin(page, 'learner-a');

    // Decline consent explicitly (checkbox unchecked -> consent_given: false)
    const declineResponsePromise = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/local-onboarding/consent') && res.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Save consent choice' }).click();
    const declineResponse = await declineResponsePromise;
    expect(declineResponse.status()).toBe(200);
    const declineBody = await declineResponse.json();
    expect(declineBody?.data?.consent?.accepted).toBe(false);
    await expect(page.getByText('Current notice not accepted')).toBeVisible();

    // Attempting completion while declined must be blocked cleanly
    await page.getByLabel('Display label').fill('Decline Guard User');
    await page.getByLabel(/Beginner/i).check();
    await page.getByRole('button', { name: 'Complete onboarding' }).click();
    await expect(page.getByRole('alert')).toContainText(
      'Review and save acceptance of the current educational notice first.',
    );
    await page.getByRole('link', { name: 'Dashboard' }).click();
    await expect(page).toHaveURL(/\/onboarding$/);

    // Accept consent and complete onboarding
    await acceptConsentAndCompleteOnboarding(page, 'Withdraw Flow User');
    await expect(page.getByTestId('local-persona')).toContainText('Withdraw Flow User · learner-a');

    // Return to /onboarding and explicitly withdraw consent
    await page.getByRole('link', { name: 'Onboarding' }).click();
    await expect(page).toHaveURL(/\/onboarding$/);

    const withdrawResponsePromise = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/local-onboarding/consent') && res.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Withdraw consent' }).click();
    const withdrawResponse = await withdrawResponsePromise;
    expect(withdrawResponse.status()).toBe(200);
    const withdrawBody = await withdrawResponse.json();
    expect(withdrawBody?.data?.consent?.accepted).toBe(false);
    expect(withdrawBody?.data?.onboarding_completed).toBe(false);
    await expect(
      page.getByText('Consent withdrawn. Complete onboarding again after reaccepting.'),
    ).toBeVisible();
    await expect(page.getByText('Current notice not accepted')).toBeVisible();

    // Protected routes must redirect back to /onboarding until consent is reaccepted
    await page.getByRole('link', { name: 'Dashboard' }).click();
    await expect(page).toHaveURL(/\/onboarding$/);
  });

  test('2. revokes session on logout and locks out active session when server revokes token', async ({
    page,
    request,
  }) => {
    // Reject unknown local persona cleanly
    const badLogin = await request.post(`${API_BASE_URL}/api/v1/local-auth/mock-login`, {
      data: { alias: 'non-existent-user' },
    });
    expect(badLogin.status()).toBe(422);
    const badLoginJson = await badLogin.json();
    expect(badLoginJson?.error?.code).toBe('UNKNOWN_LOCAL_ALIAS');

    const firstToken = await signInOnLogin(page, 'learner-a');
    await acceptConsentAndCompleteOnboarding(page, 'Logout Tester');
    await expect(page.getByTestId('local-persona')).toContainText('Logout Tester · learner-a');

    // Click UI Sign out and verify server session revocation + redirect to /login
    const logoutPromise = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/local-auth/logout') && res.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Sign out' }).click();
    const logoutResponse = await logoutPromise;
    expect(logoutResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByTestId('local-persona')).toHaveCount(0);

    // Revoked token must fail on backend endpoints
    const revokedMe = await request.get(`${API_BASE_URL}/api/v1/local-auth/me`, {
      headers: { Authorization: `Bearer ${firstToken}` },
    });
    expect(revokedMe.status()).toBe(401);
    const revokedPaper = await request.get(`${API_BASE_URL}/api/v1/paper/account`, {
      headers: { Authorization: `Bearer ${firstToken}` },
    });
    expect(revokedPaper.status()).toBe(401);

    await page.goto('/dashboard');
    await expect(page).toHaveURL(/\/login$/);

    // Sign in again and simulate external server-side token revocation during active session
    const secondToken = await signInOnLogin(page, 'learner-a');
    await expect(page.getByRole('link', { name: 'Open dashboard' })).toBeVisible();
    await page.getByRole('link', { name: 'Open dashboard' }).click();
    await expect(page).toHaveURL(/\/dashboard$/);

    const serverRevoke = await request.post(`${API_BASE_URL}/api/v1/local-auth/logout`, {
      headers: { Authorization: `Bearer ${secondToken}` },
    });
    expect(serverRevoke.status()).toBe(200);

    await page.getByRole('link', { name: 'Market Data' }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('alert')).toBeVisible();
  });

  test('3. isolates onboarding profile and paper trading state across two concurrent browser users', async ({
    browser,
  }) => {
    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    try {
      await signInOnLogin(pageA, 'learner-a', { syncPaperToken: true });
      await acceptConsentAndCompleteOnboarding(pageA, 'Alice Isolation');
      await expect(pageA.getByTestId('local-persona')).toContainText('Alice Isolation · learner-a');

      // User A buys 2 AAPL shares
      await pageA.getByRole('link', { name: 'Paper Trading' }).click();
      await expect(pageA).toHaveURL(/\/paper-trading$/);
      await pageA.getByLabel('Security Symbol').fill('AAPL');
      await pageA.getByLabel('Exchange').selectOption('NASDAQ');
      await pageA.getByLabel('Quantity').fill('2');
      await pageA.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
      await expect(pageA.getByTestId('paper-position-AAPL')).toContainText('2');
      await expect(pageA.getByTestId('paper-cash-balance')).toContainText('$49,545.23 USD');

      // Separate browser context signs in as learner-b and checks isolation
      await signInOnLogin(pageB, 'learner-b', { syncPaperToken: true });
      await expect(pageB.getByText('Current notice not accepted')).toBeVisible();
      await expect(pageB.getByLabel('Display label')).toHaveValue('');

      await acceptConsentAndCompleteOnboarding(pageB, 'Bob Isolation');
      await expect(pageB.getByTestId('local-persona')).toContainText('Bob Isolation · learner-b');
      await expect(pageB.getByTestId('local-persona')).not.toContainText('Alice Isolation');

      await pageB.getByRole('link', { name: 'Paper Trading' }).click();
      await expect(pageB).toHaveURL(/\/paper-trading$/);
      await expect(pageB.getByTestId('paper-cash-balance')).toContainText('$50,000.00 USD');
      await expect(pageB.getByTestId('paper-positions-empty')).toBeVisible();
      await expect(pageB.getByTestId('paper-ledger-empty')).toBeVisible();
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });

  test('4. removes watchlist items and displays explicit empty state', async ({ page }) => {
    await signInOnLogin(page, 'learner-a');
    await acceptConsentAndCompleteOnboarding(page, 'Watchlist Tester');

    await page.getByRole('link', { name: 'Market Data' }).click();
    await expect(page).toHaveURL(/\/market$/);
    await page.getByLabel('Search securities').fill('MSFT');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.getByRole('button', { name: /MSFT.*Microsoft Corporation/i }).click();
    await page.getByRole('button', { name: 'Add to Watchlist' }).click();
    await expect(page.getByRole('button', { name: 'On Watchlist' })).toBeVisible();

    await page.getByRole('link', { name: 'Watchlist' }).click();
    await expect(page).toHaveURL(/\/watchlist$/);
    await expect(page.getByTestId('watchlist-freshness-badge-AAPL')).toBeVisible();
    await expect(page.getByTestId('watchlist-freshness-badge-MSFT')).toBeVisible();

    // Remove AAPL, keep MSFT
    await page.getByRole('button', { name: 'Remove AAPL from watchlist' }).click();
    await expect(page.getByTestId('watchlist-freshness-badge-AAPL')).toHaveCount(0);
    await expect(page.getByTestId('watchlist-freshness-badge-MSFT')).toBeVisible();

    // Remove MSFT and verify empty state
    await page.getByRole('button', { name: 'Remove MSFT from watchlist' }).click();
    await expect(page.getByTestId('watchlist-empty')).toBeVisible();
    await expect(page.getByTestId('watchlist-empty')).toContainText(
      'Your watchlist is empty. Search for a security to add one.',
    );

    // Empty state persists across in-session route navigation
    await page.getByRole('link', { name: 'Dashboard' }).click();
    await page.getByRole('link', { name: 'Watchlist' }).click();
    await expect(page.getByTestId('watchlist-empty')).toBeVisible();
  });

  test('5. handles paper invalid quantity, insufficient cash, idempotency replay, and SELL orders', async ({
    page,
    request,
  }) => {
    const token = await signInOnLogin(page, 'learner-a', { syncPaperToken: true });
    await acceptConsentAndCompleteOnboarding(page, 'Paper Edge Tester');

    await page.getByRole('link', { name: 'Paper Trading' }).click();
    await expect(page).toHaveURL(/\/paper-trading$/);
    await expect(page.getByTestId('paper-cash-balance')).toContainText('$50,000.00 USD');

    let orderPostCount = 0;
    page.on('request', (req) => {
      if (req.url().endsWith('/api/v1/paper/orders') && req.method() === 'POST') {
        orderPostCount += 1;
      }
    });

    // Invalid quantity: HTML5 out-of-range ('0') blocks submit; empty input triggers React validation
    const qtyInput = page.getByLabel('Quantity');
    await qtyInput.fill('0');
    await page.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
    expect(await qtyInput.evaluate((el) => (el as HTMLInputElement).validity.rangeUnderflow)).toBe(true);
    expect(orderPostCount).toBe(0);

    await qtyInput.fill('');
    await page.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
    await expect(page.getByTestId('paper-order-error')).toContainText(
      'Quantity must be a whole positive number.',
    );
    expect(orderPostCount).toBe(0);

    // Server-side 422 invalid quantity enforcement
    const badQtyApi = await request.post(`${API_BASE_URL}/api/v1/paper/orders`, {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        instrument_id: 'AAPL',
        exchange: 'NASDAQ',
        side: 'BUY',
        quantity: -5,
        idempotency_key: `order-invalid-qty-${Date.now()}`,
      },
    });
    expect(badQtyApi.status()).toBe(422);

    // Insufficient cash BUY (500 * $227.16 = $113,580.00 > $50,000.00)
    await page.getByLabel('Security Symbol').fill('AAPL');
    await page.getByLabel('Exchange').selectOption('NASDAQ');
    await qtyInput.fill('500');
    await page.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
    await expect(page.getByTestId('paper-order-error')).toContainText(/negative|insufficient/i);
    await expect(page.getByTestId('paper-cash-balance')).toContainText('$50,000.00 USD');
    await expect(page.getByTestId('paper-ledger-empty')).toBeVisible();

    // Idempotency replay: forward first BUY to server (201 persisted), return 503 to browser, then retry cleanly
    let firstIdempotencyKey = '';
    let interceptedOnce = false;
    await page.route('**/api/v1/paper/orders', async (route) => {
      const req = route.request();
      if (req.method() === 'POST' && !interceptedOnce) {
        interceptedOnce = true;
        const postData = req.postDataJSON();
        firstIdempotencyKey = String(postData?.idempotency_key || '');
        const serverResponse = await route.fetch();
        expect(serverResponse.status()).toBe(201);
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({
            success: false,
            error_code: 'PAPER_STORE_UNAVAILABLE',
            error: { code: 'PAPER_STORE_UNAVAILABLE', message: 'Transient gateway timeout after commit.' },
          }),
        });
        return;
      }
      await route.continue();
    });

    await qtyInput.fill('4');
    await page.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
    await expect(page.getByTestId('paper-order-error')).toContainText('Transient gateway timeout');
    expect(firstIdempotencyKey.length).toBeGreaterThanOrEqual(10);

    await page.unroute('**/api/v1/paper/orders');

    const replayReqPromise = page.waitForRequest(
      (req) => req.url().endsWith('/api/v1/paper/orders') && req.method() === 'POST',
    );
    const replayResPromise = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/paper/orders') && res.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Submit Paper BUY Order' }).click();
    const replayReq = await replayReqPromise;
    const replayRes = await replayResPromise;

    expect(replayReq.postDataJSON()?.idempotency_key).toBe(firstIdempotencyKey);
    expect(replayRes.status()).toBe(200);
    await expect(page.getByTestId('paper-order-confirmation')).toContainText(
      'Idempotent replay: Paper BUY order for 4 shares of AAPL (NASDAQ) at $227.16',
    );
    // Debited only once: 4 * 227.16 = 908.64 + 0.91 fee = 909.55 -> $49,090.45 USD
    await expect(page.getByTestId('paper-cash-balance')).toContainText('$49,090.45 USD');
    await expect(page.getByTestId('paper-position-AAPL')).toContainText('4');
    await expect(page.getByTestId('paper-ledger-section')).toContainText('1 recorded entry');

    // Partial Paper SELL (2 shares) and insufficient-position SELL check
    await page.getByRole('button', { name: 'SELL' }).click();
    await qtyInput.fill('2');
    await page.getByRole('button', { name: 'Submit Paper SELL Order' }).click();
    await expect(page.getByTestId('paper-order-confirmation')).toContainText(
      'Filled: Paper SELL order for 2 shares of AAPL (NASDAQ) at $227.16',
    );
    // Proceeds: 2 * 227.16 = 454.32 - 0.45 fee = +453.87 -> $49,544.32 USD
    await expect(page.getByTestId('paper-cash-balance')).toContainText('$49,544.32 USD');
    await expect(page.getByTestId('paper-position-AAPL')).toContainText('2');
    await expect(page.getByTestId('paper-ledger-section')).toContainText('2 recorded entries');

    // Over-selling more shares than held returns 409 INSUFFICIENT_POSITION
    await qtyInput.fill('10');
    await page.getByRole('button', { name: 'Submit Paper SELL Order' }).click();
    await expect(page.getByTestId('paper-order-error')).toContainText(/not enough shares/i);
    await expect(page.getByTestId('paper-position-AAPL')).toContainText('2');
    await expect(page.getByTestId('paper-cash-balance')).toContainText('$49,544.32 USD');
  });
});
