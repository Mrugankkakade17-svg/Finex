import {
  configureMarketService,
  getMarketConfig,
  marketService,
  resetFixtureWatchlist,
  resetMarketServiceConfig,
} from './marketService';
import { DataStatus, getFreshnessBadgeMeta } from '../types/market';

describe('marketService', () => {
  beforeEach(() => {
    resetMarketServiceConfig();
    resetFixtureWatchlist();
  });

  afterEach(() => {
    resetMarketServiceConfig();
  });

  describe('search (MKT-01)', () => {
    test('returns matching securities for a valid symbol query', async () => {
      const results = await marketService.search('AAPL');

      expect(results.length).toBeGreaterThan(0);
      expect(results[0].symbol).toBe('AAPL');
    });

    test('returns matching securities for a partial name query', async () => {
      const results = await marketService.search('Microsoft');

      expect(results.some((r) => r.symbol === 'MSFT')).toBe(true);
    });

    test('returns NSE and BSE securities with exchange and currency', async () => {
      const results = await marketService.search('RELIANCE');

      expect(results).toHaveLength(1);
      expect(results[0].symbol).toBe('RELIANCE.NS');
      expect(results[0].exchange).toBe('NSE');
      expect(results[0].currency).toBe('INR');
    });

    test('returns an empty array for an unmatched query', async () => {
      const results = await marketService.search('ZZZUNKNOWN');

      expect(results).toEqual([]);
    });

    test('rejects an empty query', async () => {
      await expect(marketService.search('')).rejects.toThrow(
        'Enter at least one character to search.'
      );
    });
  });

  describe('getQuote (MKT-02)', () => {
    test('returns a canonical quote with source and freshness for a supported symbol', async () => {
      const quote = await marketService.getQuote('AAPL');

      expect(quote.symbol).toBe('AAPL');
      expect(quote.source).toBeTruthy();
      expect(quote.dataAsOf).toBeTruthy();
      expect(quote.dataStatus).not.toBe('UNAVAILABLE');
      expect(quote.freshness?.status).toBe('CACHED');
    });

    test('returns honest MARKET_CLOSED, STALE, and DELAYED statuses in fixture mode', async () => {
      const tcs = await marketService.getQuote('TCS.NS');
      const infy = await marketService.getQuote('INFY.BO');
      const nvda = await marketService.getQuote('NVDA');

      expect(tcs.dataStatus).toBe('MARKET_CLOSED');
      expect(tcs.freshness?.status).toBe('MARKET_CLOSED');
      expect(infy.dataStatus).toBe('STALE');
      expect(infy.freshness?.status).toBe('STALE');
      expect(nvda.dataStatus).toBe('DELAYED');
      expect(nvda.freshness?.status).toBe('DELAYED');
    });

    test('rejects an unsupported symbol', async () => {
      await expect(marketService.getQuote('NOPE')).rejects.toThrow(
        'SYMBOL_NOT_SUPPORTED'
      );
    });

    test('returns an explicit UNAVAILABLE status instead of throwing when the provider has no usable price', async () => {
      const quote = await marketService.getQuote('DOWN');

      expect(quote.dataStatus).toBe('UNAVAILABLE');
      expect(quote.priceAvailable).toBe(false);
      expect(quote.freshness?.status).toBe('UNAVAILABLE');
    });
  });

  describe('watchlist (WAT-01)', () => {
    test('adding a security is idempotent on duplicate add', async () => {
      const security = {
        securityId: 'sec_msft',
        symbol: 'MSFT',
        name: 'Microsoft Corporation',
        assetType: 'EQUITY',
        exchange: 'NASDAQ',
        currency: 'USD',
      };

      const first = await marketService.addToWatchlist(security);
      const second = await marketService.addToWatchlist(security);

      expect(second.filter((item) => item.symbol === 'MSFT')).toHaveLength(1);
      expect(second.length).toBe(first.length);
    });

    test('removing an absent security is idempotent', async () => {
      const before = await marketService.getWatchlist();
      const after = await marketService.removeFromWatchlist('NOTINLIST');

      expect(after.length).toBe(before.length);
    });
  });

  describe('API mode (/market/* and /watchlists)', () => {
    test('calls /api/v1/market/search with Bearer auth and maps snake_case items', async () => {
      const mockFetch = jest.fn().mockResolvedValue({
        status: 200,
        ok: true,
        json: async () => ({
          success: true,
          data: {
            items: [
              {
                instrument_id: 'RELIANCE.NS',
                symbol: 'RELIANCE.NS',
                display_name: 'Reliance Industries Limited',
                asset_class: 'EQUITY',
                exchange: 'NSE',
                currency: 'INR',
              },
            ],
          },
        }),
      });

      configureMarketService({
        mode: 'api',
        apiBaseUrl: 'http://127.0.0.1:8000',
        fetchImpl: mockFetch as unknown as typeof fetch,
        getAuthToken: () => 'test-bearer-token',
      });

      expect(getMarketConfig().mode).toBe('api');
      const results = await marketService.search('RELIANCE');

      expect(mockFetch).toHaveBeenCalledWith(
        'http://127.0.0.1:8000/api/v1/market/search?q=RELIANCE',
        expect.objectContaining({
          headers: expect.objectContaining({
            Authorization: 'Bearer test-bearer-token',
          }),
        })
      );
      expect(results).toEqual([
        {
          securityId: 'RELIANCE.NS',
          symbol: 'RELIANCE.NS',
          name: 'Reliance Industries Limited',
          assetType: 'EQUITY',
          exchange: 'NSE',
          currency: 'INR',
        },
      ]);
    });

    test('calls /api/v1/market/quotes/{symbol} and preserves DataFreshness', async () => {
      const mockFetch = jest.fn().mockResolvedValue({
        status: 200,
        ok: true,
        json: async () => ({
          success: true,
          data: {
            symbol: 'TCS.NS',
            price: '4125.50',
            currency: 'INR',
            change_value: '12.50',
            change_percent: '0.0030',
            freshness: {
              status: 'MARKET_CLOSED',
              source: 'yfinance',
              as_of: '2026-11-26T10:00:00Z',
              fetched_at: '2026-11-26T17:00:00Z',
              reason: 'Exchange closed',
            },
          },
        }),
      });

      configureMarketService({
        mode: 'api',
        apiBaseUrl: 'http://127.0.0.1:8000',
        fetchImpl: mockFetch as unknown as typeof fetch,
      });

      const quote = await marketService.getQuote('TCS.NS');

      expect(mockFetch).toHaveBeenCalledWith(
        'http://127.0.0.1:8000/api/v1/market/quotes/TCS.NS',
        expect.any(Object)
      );
      expect(quote.price).toBe(4125.5);
      expect(quote.currency).toBe('INR');
      expect(quote.dataStatus).toBe('MARKET_CLOSED');
      expect(quote.freshness).toEqual({
        status: 'MARKET_CLOSED',
        source: 'yfinance',
        as_of: '2026-11-26T10:00:00Z',
        fetched_at: '2026-11-26T17:00:00Z',
        reason: 'Exchange closed',
      });
    });

    test('returns UNAVAILABLE without fabricating a price when API quote fails or times out', async () => {
      const mockFetch = jest.fn().mockRejectedValue(new Error('Network timeout'));

      configureMarketService({
        mode: 'api',
        apiBaseUrl: 'http://127.0.0.1:8000',
        fetchImpl: mockFetch as unknown as typeof fetch,
      });

      const quote = await marketService.getQuote('AAPL');
      expect(quote.dataStatus).toBe('UNAVAILABLE');
      expect(quote.priceAvailable).toBe(false);
      expect(quote.reason).toBe('Network timeout');
    });

    test('throws SYMBOL_NOT_SUPPORTED on 404 from /api/v1/market/quotes/{symbol}', async () => {
      const mockFetch = jest.fn().mockResolvedValue({
        status: 404,
        ok: false,
        json: async () => ({ error: { code: 'INSTRUMENT_NOT_FOUND', message: 'Not found' } }),
      });

      configureMarketService({
        mode: 'api',
        apiBaseUrl: 'http://127.0.0.1:8000',
        fetchImpl: mockFetch as unknown as typeof fetch,
      });

      await expect(marketService.getQuote('UNKNOWN')).rejects.toThrow('SYMBOL_NOT_SUPPORTED');
    });

    test('calls GET, POST, and DELETE /api/v1/watchlists', async () => {
      const itemsAfterAdd = [
        {
          symbol: 'AAPL',
          name: 'Apple Inc.',
          added_at: '2026-11-26T12:00:00Z',
          freshness: {
            status: 'DELAYED',
            source: 'yfinance',
            as_of: '2026-11-26T11:45:00Z',
            fetched_at: '2026-11-26T12:00:00Z',
          },
        },
      ];

      const mockFetch = jest
        .fn()
        .mockResolvedValueOnce({
          status: 200,
          ok: true,
          json: async () => ({ success: true, data: { items: itemsAfterAdd } }),
        })
        .mockResolvedValueOnce({
          status: 201,
          ok: true,
          json: async () => ({ success: true, data: { items: itemsAfterAdd } }),
        })
        .mockResolvedValueOnce({
          status: 200,
          ok: true,
          json: async () => ({ success: true, data: { items: [] } }),
        });

      configureMarketService({
        mode: 'api',
        apiBaseUrl: 'http://127.0.0.1:8000',
        fetchImpl: mockFetch as unknown as typeof fetch,
      });

      const list = await marketService.getWatchlist();
      expect(list).toHaveLength(1);
      expect(list[0].dataStatus).toBe('DELAYED');

      const added = await marketService.addToWatchlist({
        securityId: 'sec_aapl',
        symbol: 'AAPL',
        name: 'Apple Inc.',
        assetType: 'EQUITY',
        exchange: 'NASDAQ',
        currency: 'USD',
      });
      expect(added).toHaveLength(1);
      expect(mockFetch).toHaveBeenNthCalledWith(
        2,
        'http://127.0.0.1:8000/api/v1/watchlists',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ symbol: 'AAPL' }),
        })
      );

      const removed = await marketService.removeFromWatchlist('AAPL');
      expect(removed).toEqual([]);
      expect(mockFetch).toHaveBeenNthCalledWith(
        3,
        'http://127.0.0.1:8000/api/v1/watchlists/AAPL',
        expect.objectContaining({ method: 'DELETE' })
      );
    });
  });

  describe('freshness badge metadata', () => {
    test.each<[DataStatus, string]>([
      ['LIVE', 'Live'],
      ['DELAYED', 'Delayed'],
      ['CACHED', 'Cached'],
      ['MARKET_CLOSED', 'Market closed'],
      ['STALE', 'Stale'],
      ['UNAVAILABLE', 'Unavailable'],
      ['END_OF_DAY', 'End of day'],
    ])('maps %s to badge label %s', (status, expectedLabel) => {
      const meta = getFreshnessBadgeMeta(status);
      expect(meta.status).toBe(status);
      expect(meta.label).toBe(expectedLabel);
    });

    test('unknown status defaults safely to Unavailable', () => {
      const meta = getFreshnessBadgeMeta('BOGUS');
      expect(meta.status).toBe('UNAVAILABLE');
      expect(meta.label).toBe('Unavailable');
    });
  });
});
