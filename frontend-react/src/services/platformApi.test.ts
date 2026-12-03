import { createApiClient } from './apiClient';
import { clearActiveAuthSession, realAuthService } from './authService';
import {
  PlatformApiError,
  createPlatformApiClient,
  getLatestUnreadNotificationCount,
  normalizeNewsTicker,
  parseNewsPageResult,
  platformApi,
  setActiveLocalSessionToken,
  setLatestUnreadNotificationCount,
  subscribeUnreadNotificationCount,
} from './platformApi';

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

describe('platformApi', () => {
  test('uses shared ApiClient to unwrap FinEx v1 envelopes and send bearer headers', async () => {
    const fetchMock = jest.fn().mockResolvedValue(
      jsonResponse({
        success: true,
        message: 'Goals retrieved',
        data: [{ goal_id: 'g-1', title: 'Emergency Fund' }],
        meta: { correlationId: 'cid-1', apiVersion: 'v1', dataStatus: 'LIVE', dataAsOf: null },
      })
    );

    const api = createPlatformApiClient({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: fetchMock as unknown as typeof fetch,
      }),
      getAuthToken: () => 'test-token-123',
    });

    const goals = await api.listGoals();
    expect(goals).toHaveLength(1);
    expect(goals[0].title).toBe('Emergency Fund');
    expect(fetchMock).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/api/v1/goals',
      expect.objectContaining({
        method: 'GET',
        credentials: 'omit',
        headers: expect.objectContaining({
          Authorization: 'Bearer test-token-123',
        }),
      })
    );
  });

  test('getCapabilities parses /api/v1/capabilities and falls back safely on 404', async () => {
    const notFoundFetch = jest.fn().mockResolvedValue(jsonResponse({ detail: 'Not Found' }, 404));
    const apiMissing = createPlatformApiClient({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: notFoundFetch as unknown as typeof fetch,
      }),
    });
    expect(await apiMissing.getCapabilities()).toEqual({ mounted: false, capabilities: {} });

    const okFetch = jest.fn().mockResolvedValue(
      jsonResponse({
        success: true,
        data: { capabilities: { goals: true, alerts: false, operations: false } },
      })
    );
    const apiPresent = createPlatformApiClient({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: okFetch as unknown as typeof fetch,
      }),
    });
    expect(await apiPresent.getCapabilities()).toEqual({
      mounted: true,
      capabilities: { goals: true, alerts: false, operations: false },
    });
  });

  test('maps 403 and network errors to PlatformApiError with safe codes', async () => {
    const forbiddenFetch = jest
      .fn()
      .mockResolvedValue(jsonResponse({ detail: 'Admin role required' }, 403));
    const api = createPlatformApiClient({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: forbiddenFetch as unknown as typeof fetch,
      }),
    });

    await expect(api.toggleFlag('FEATURE_AI_ASSISTANT', false)).rejects.toMatchObject({
      code: 'FORBIDDEN',
      status: 403,
      message: 'Admin role required',
    });

    const offlineFetch = jest.fn().mockRejectedValue(new Error('ECONNREFUSED'));
    const offlineApi = createPlatformApiClient({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: offlineFetch as unknown as typeof fetch,
      }),
    });
    await expect(offlineApi.listGoals()).rejects.toMatchObject({
      code: 'API_UNAVAILABLE',
    });
  });

  describe('default platformApi bearer wiring', () => {
    const originalFetch = globalThis.fetch;

    afterEach(() => {
      globalThis.fetch = originalFetch;
      clearActiveAuthSession();
      setActiveLocalSessionToken(null);
    });

    test('attaches bearer token from realAuthService active session and clears on logout', async () => {
      const fetchMock = jest
        .fn()
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: {
              access_token: 'header.payload.sig',
              refresh_token: 'refresh.token.val',
              token_type: 'bearer',
            },
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: [],
            meta: { correlationId: 'cid-2', apiVersion: 'v1', dataStatus: 'LIVE', dataAsOf: null },
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: [],
            meta: { correlationId: 'cid-3', apiVersion: 'v1', dataStatus: 'LIVE', dataAsOf: null },
          })
        );
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      await realAuthService.login('user@finex.app', 'Password123!');
      await platformApi.listGoals();

      expect(fetchMock).toHaveBeenNthCalledWith(
        2,
        'http://127.0.0.1:8000/api/v1/goals',
        expect.objectContaining({
          headers: expect.objectContaining({
            Authorization: 'Bearer header.payload.sig',
          }),
        })
      );

      clearActiveAuthSession();
      await platformApi.listGoals();
      const thirdCallInit = fetchMock.mock.calls[2][1] as RequestInit;
      expect((thirdCallInit.headers as Record<string, string>).Authorization).toBeUndefined();
    });

    test('attaches bearer token from active local persona session when no real JWT is active', async () => {
      const fetchMock = jest.fn().mockResolvedValue(
        jsonResponse({
          success: true,
          data: [],
          meta: { correlationId: 'cid-4', apiVersion: 'v1', dataStatus: 'CACHED', dataAsOf: null },
        })
      );
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      setActiveLocalSessionToken('local_persona_token_0000000000000000000000000');
      await platformApi.listAlertRules();

      expect(fetchMock).toHaveBeenCalledWith(
        'http://127.0.0.1:8000/api/v1/alerts/rules',
        expect.objectContaining({
          headers: expect.objectContaining({
            Authorization: 'Bearer local_persona_token_0000000000000000000000000',
          }),
        })
      );
    });

    test('supports S7-PA02 alert patch, preferences, events, and unread indicator lifecycle', async () => {
      const fetchMock = jest
        .fn()
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: {
              rule_id: 'rule-1',
              rule_name: 'AAPL Paused',
              condition_type: 'PRICE_THRESHOLD',
              target_symbol_or_goal: 'AAPL',
              comparison_operator: 'GT',
              threshold_value: 210,
              cooldown_minutes: 60,
              is_active: false,
              created_at: '2026-12-01T00:00:00Z',
            },
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: {
              in_app_enabled: true,
              push_enabled: false,
              email_enabled: false,
              updated_at: '2026-12-01T00:00:00Z',
            },
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: {
              in_app_enabled: true,
              push_enabled: true,
              email_enabled: false,
              updated_at: '2026-12-01T00:05:00Z',
            },
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: [
              {
                event_id: 'ev-1',
                rule_id: 'rule-1',
                dedupe_key: 'price:AAPL:1',
                event_type: 'price',
                payload: { symbol: 'AAPL', observed_value: 215.2 },
                created_at: '2026-12-01T00:06:00Z',
              },
            ],
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            data: { unread_count: 3, notifications: [] },
          })
        );
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      setActiveLocalSessionToken('local_persona_token_alerts_test');
      const updates: Array<number | null> = [];
      const unsubscribe = subscribeUnreadNotificationCount((count) => updates.push(count));

      const patchedRule = await platformApi.updateAlertRule!('rule-1', {
        rule_name: 'AAPL Paused',
        is_active: false,
      });
      expect(patchedRule.is_active).toBe(false);
      expect(fetchMock).toHaveBeenNthCalledWith(
        1,
        'http://127.0.0.1:8000/api/v1/alerts/rules/rule-1',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({ rule_name: 'AAPL Paused', is_active: false }),
        })
      );

      const prefs = await platformApi.getNotificationPreferences!();
      expect(prefs.in_app_enabled).toBe(true);

      const updatedPrefs = await platformApi.updateNotificationPreferences!({ push_enabled: true });
      expect(updatedPrefs.push_enabled).toBe(true);
      expect(fetchMock).toHaveBeenNthCalledWith(
        3,
        'http://127.0.0.1:8000/api/v1/alerts/preferences',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({ push_enabled: true }),
        })
      );

      const events = await platformApi.listAlertEvents!({ limit: 25, ruleId: 'rule-1' });
      expect(events).toHaveLength(1);
      expect(fetchMock).toHaveBeenNthCalledWith(
        4,
        'http://127.0.0.1:8000/api/v1/alerts/events?limit=25&rule_id=rule-1',
        expect.objectContaining({ method: 'GET' })
      );

      await platformApi.listNotifications();
      expect(getLatestUnreadNotificationCount()).toBe(3);

      setActiveLocalSessionToken(null);
      expect(getLatestUnreadNotificationCount()).toBeNull();
      expect(updates).toEqual([3, null]);
      setLatestUnreadNotificationCount(null);
      unsubscribe();
    });

    test('supports S6-NI01 listNews and listTickerSentiment with strict ticker and payload validation', async () => {
      const validNewsPayload = {
        items: [
          {
            article_id: 'art-1',
            title: 'Infosys quarterly update',
            summary: 'Management reiterated guidance.',
            url: 'https://example.com/infy',
            source: 'Reuters',
            ticker: 'INFY',
            published_at: '2026-12-01T08:00:00Z',
            sentiment: {
              label: 'positive',
              model_version: 'finbert-v1',
              scored_at: '2026-12-01T08:05:00Z',
              is_informational: true,
              disclaimer: 'Informational only.',
            },
          },
        ],
        page: 2,
        page_size: 5,
        total: 6,
        total_pages: 2,
      };

      const fetchMock = jest
        .fn()
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            message: 'News retrieved',
            data: validNewsPayload,
          })
        )
        .mockResolvedValueOnce(
          jsonResponse({
            success: true,
            message: 'Ticker sentiment retrieved',
            data: validNewsPayload,
          })
        )
        .mockResolvedValueOnce(
          jsonResponse(
            {
              success: false,
              message: 'Service temporarily unavailable',
              error: { code: 'NEWS_STORAGE_UNAVAILABLE', message: 'News unavailable' },
            },
            503
          )
        );
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      setActiveLocalSessionToken('local_persona_token_news_client');

      const newsPage = await platformApi.listNews!({
        ticker: ' infy ',
        sentiment: 'positive',
        page: 2,
        pageSize: 5,
      });
      expect(newsPage.items).toHaveLength(1);
      expect(newsPage.page).toBe(2);
      expect(fetchMock).toHaveBeenNthCalledWith(
        1,
        'http://127.0.0.1:8000/api/v1/news?ticker=INFY&sentiment=positive&page=2&page_size=5',
        expect.objectContaining({
          method: 'GET',
          headers: expect.objectContaining({
            Authorization: 'Bearer local_persona_token_news_client',
          }),
        })
      );

      const sentimentPage = await platformApi.listTickerSentiment!(' brk.b ', { pageSize: 1 });
      expect(sentimentPage.items[0]?.sentiment?.label).toBe('positive');
      expect(fetchMock).toHaveBeenNthCalledWith(
        2,
        'http://127.0.0.1:8000/api/v1/news/tickers/BRK.B/sentiment?page_size=1',
        expect.objectContaining({
          method: 'GET',
          headers: expect.objectContaining({
            Authorization: 'Bearer local_persona_token_news_client',
          }),
        })
      );

      await expect(platformApi.listTickerSentiment!('AAPL', { pageSize: 1 })).rejects.toMatchObject({
        code: 'NEWS_STORAGE_UNAVAILABLE',
        status: 503,
      });

      expect(() => normalizeNewsTicker('bad ticker!')).toThrow(PlatformApiError);
      await expect(platformApi.listTickerSentiment!('')).rejects.toMatchObject({
        code: 'VALIDATION_ERROR',
      });

      expect(() =>
        parseNewsPageResult({
          items: [
            {
              article_id: 'bad-1',
              title: 'Bad sentiment label',
              summary: null,
              url: 'https://example.com',
              source: 'Reuters',
              ticker: 'AAPL',
              published_at: '2026-12-01T08:00:00Z',
              sentiment: {
                label: 'bullish',
                model_version: 'v1',
                scored_at: '2026-12-01T08:00:00Z',
                is_informational: true,
                disclaimer: 'Note',
              },
            },
          ],
          page: 1,
          page_size: 20,
          total: 1,
          total_pages: 1,
        })
      ).toThrow(PlatformApiError);

      expect(() =>
        parseNewsPageResult({
          items: [
            {
              article_id: 'bad-2',
              title: 'Non informational flag',
              summary: null,
              url: 'https://example.com',
              source: 'Reuters',
              ticker: 'AAPL',
              published_at: '2026-12-01T08:00:00Z',
              sentiment: {
                label: 'neutral',
                model_version: 'v1',
                scored_at: '2026-12-01T08:00:00Z',
                is_informational: false,
                disclaimer: 'Note',
              },
            },
          ],
          page: 1,
          page_size: 20,
          total: 1,
          total_pages: 1,
        })
      ).toThrow(PlatformApiError);

      setActiveLocalSessionToken(null);
    });
  });
});
