import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MarketPage } from './MarketPage';
import { NewsPageResult, PlatformApiError } from '../services/platformApi';
import {
  configureMarketService,
  resetFixtureWatchlist,
  resetMarketServiceConfig,
} from '../services/marketService';

describe('MarketPage', () => {
  beforeEach(() => {
    resetMarketServiceConfig();
    resetFixtureWatchlist();
  });

  afterEach(() => {
    resetMarketServiceConfig();
  });

  test('shows a validation error when searching with an empty query', async () => {
    render(<MarketPage />);

    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    expect(
      await screen.findByText('Enter a symbol or company name to search.')
    ).toBeInTheDocument();
  });

  test('shows an empty state when no securities match', async () => {
    render(<MarketPage />);

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'ZZZUNKNOWN' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    expect(await screen.findByTestId('market-search-empty')).toBeInTheDocument();
  });

  test('shows results and loads a quote with freshness badge on selection', async () => {
    render(<MarketPage />);

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'AAPL' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    const resultButton = await screen.findByRole('button', { name: /AAPL/i });
    fireEvent.click(resultButton);

    await waitFor(() => {
      expect(screen.getByTestId('quote-freshness')).toBeInTheDocument();
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'CACHED');
      expect(screen.getByTestId('quote-freshness-badge')).toHaveTextContent('Cached');
    });
  });

  test('shows true freshness badge statuses for MARKET_CLOSED and STALE quotes', async () => {
    render(<MarketPage />);

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'TCS.NS' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    fireEvent.click(await screen.findByRole('button', { name: /TCS\.NS/i }));
    await waitFor(() => {
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'MARKET_CLOSED');
      expect(screen.getByTestId('quote-freshness-badge')).toHaveTextContent('Market closed');
    });

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'INFY.BO' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    fireEvent.click(await screen.findByRole('button', { name: /INFY\.BO/i }));
    await waitFor(() => {
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'STALE');
      expect(screen.getByTestId('quote-freshness-badge')).toHaveTextContent('Stale');
    });
  });

  test('shows a price-unavailable state and Unavailable badge without a fake price for outage symbol', async () => {
    render(<MarketPage />);

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'DOWN' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    const resultButton = await screen.findByRole('button', { name: /DOWN/i });
    fireEvent.click(resultButton);

    await waitFor(() => {
      expect(screen.getByTestId('quote-unavailable')).toBeInTheDocument();
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'UNAVAILABLE');
      expect(screen.getByTestId('quote-freshness-badge')).toHaveTextContent('Unavailable');
    });
    expect(screen.queryByText(/0\.00 USD/)).not.toBeInTheDocument();
  });

  test('renders Live freshness badge when API mode returns a LIVE quote from a licensed provider', async () => {
    const mockFetch = jest
      .fn()
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({
          success: true,
          data: {
            items: [
              {
                symbol: 'AAPL',
                name: 'Apple Inc.',
                exchange: 'NASDAQ',
                asset_class: 'EQUITY',
                currency: 'USD',
              },
            ],
            count: 1,
          },
        }),
      })
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({
          success: true,
          data: {
            symbol: 'AAPL',
            price: 230.15,
            currency: 'USD',
            change: 2.1,
            change_pct: 0.0092,
            source: 'licensed-exchange-feed',
            as_of: '2026-11-26T12:00:00Z',
            fetched_at: '2026-11-26T12:00:01Z',
            freshness: 'LIVE',
          },
        }),
      });

    configureMarketService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
    });

    render(<MarketPage />);
    expect(screen.getByTestId('market-mode-badge')).toHaveTextContent('Live API');

    fireEvent.change(screen.getByLabelText('Search securities'), {
      target: { value: 'AAPL' },
    });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));
    fireEvent.click(await screen.findByRole('button', { name: /AAPL/i }));

    await waitFor(() => {
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'LIVE');
      expect(screen.getByTestId('quote-freshness-badge')).toHaveTextContent('Live');
    });
  });

  test('displays Positive, Negative, and Neutral sentiment badges when backend returns scored sentiment for selected ticker', async () => {
    for (const label of ['positive', 'negative', 'neutral'] as const) {
      const listTickerSentiment = jest.fn().mockResolvedValue({
        items: [
          {
            article_id: `sent-${label}`,
            title: `AAPL ${label} report`,
            summary: null,
            url: 'https://example.com/aapl',
            source: 'Reuters',
            ticker: 'AAPL',
            published_at: '2026-12-01T14:00:00Z',
            sentiment: {
              label,
              model_version: 'finbert-v1',
              scored_at: '2026-12-01T14:05:00Z',
              is_informational: true,
              disclaimer: 'Informational sentiment only; not investment advice.',
            },
          },
        ],
        page: 1,
        page_size: 1,
        total: 1,
        total_pages: 1,
      } satisfies NewsPageResult);

      const { unmount } = render(<MarketPage api={{ listTickerSentiment }} />);

      fireEvent.change(screen.getByLabelText(/search securities/i), { target: { value: 'AAPL' } });
      fireEvent.click(screen.getByRole('button', { name: /search/i }));
      fireEvent.click(await screen.findByRole('button', { name: /AAPL/i }));

      const expectedLabel = label.charAt(0).toUpperCase() + label.slice(1);
      await waitFor(() => {
        expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
          'data-sentiment-status',
          label
        );
        expect(screen.getByTestId('market-sentiment-badge')).toHaveTextContent(
          `Sentiment: ${expectedLabel}`
        );
      });
      expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
        'aria-label',
        `Informational sentiment: ${expectedLabel}`
      );
      expect(screen.getByTestId('market-sentiment-note')).toHaveTextContent(
        'Informational sentiment only; not investment advice.'
      );
      expect(listTickerSentiment).toHaveBeenCalledTimes(1);
      expect(listTickerSentiment).toHaveBeenCalledWith(
        'AAPL',
        { pageSize: 1 },
        expect.any(AbortSignal)
      );
      expect(document.body.textContent ?? '').not.toMatch(
        /\b(strong buy|strong sell|guaranteed return)\b/i
      );

      unmount();
    }
  });

  test('renders Sentiment: Unavailable without inferring sentiment from negative price move when backend returns empty or null sentiment', async () => {
    const mockFetch = jest
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            items: [
              {
                symbol: 'AAPL',
                name: 'Apple Inc.',
                exchange: 'NASDAQ',
                currency: 'USD',
                asset_class: 'EQUITY',
              },
            ],
            count: 1,
          },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            symbol: 'AAPL',
            price: 195.0,
            currency: 'USD',
            change: -6.5,
            change_pct: -0.0322,
            source: 'licensed-exchange-feed',
            as_of: '2026-12-01T14:30:00Z',
            fetched_at: '2026-12-01T14:30:01Z',
            freshness: 'LIVE',
          },
        }),
      });
    configureMarketService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
    });

    const listTickerSentiment = jest.fn().mockResolvedValue({
      items: [],
      page: 1,
      page_size: 1,
      total: 0,
      total_pages: 0,
    } satisfies NewsPageResult);

    render(<MarketPage api={{ listTickerSentiment }} />);

    fireEvent.change(screen.getByLabelText(/search securities/i), { target: { value: 'AAPL' } });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));
    fireEvent.click(await screen.findByRole('button', { name: /AAPL/i }));

    await waitFor(() => {
      expect(screen.getByTestId('quote-freshness-badge')).toHaveAttribute('data-status', 'LIVE');
      expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
        'data-sentiment-status',
        'unavailable'
      );
    });
    expect(screen.getByTestId('market-sentiment-badge')).toHaveTextContent('Sentiment: Unavailable');
    expect(screen.getByTestId('market-sentiment-note')).toHaveTextContent(
      /no informational sentiment score is available/i
    );
  });

  test('shows loading then degrades cleanly to Unavailable on sentiment API error while keeping quote and watchlist operational', async () => {
    let rejectSentiment: ((reason?: unknown) => void) | undefined;
    const listTickerSentiment = jest.fn().mockImplementation(
      () =>
        new Promise<NewsPageResult>((_resolve, reject) => {
          rejectSentiment = reject;
        })
    );

    render(<MarketPage api={{ listTickerSentiment }} />);

    fireEvent.change(screen.getByLabelText(/search securities/i), { target: { value: 'AAPL' } });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));
    fireEvent.click(await screen.findByRole('button', { name: /AAPL/i }));

    expect(await screen.findByTestId('market-sentiment-loading')).toHaveTextContent(
      'Sentiment: Loading…'
    );

    rejectSentiment?.(
      new PlatformApiError('News store temporarily unavailable', 'NEWS_STORAGE_UNAVAILABLE', 503)
    );

    await waitFor(() => {
      expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
        'data-sentiment-status',
        'unavailable'
      );
    });
    expect(screen.getByTestId('market-sentiment-badge')).toHaveTextContent('Sentiment: Unavailable');
    expect(await screen.findByTestId('quote-freshness-badge')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /add to watchlist/i })).toBeEnabled();
  });

  test('aborts previous ticker sentiment request and ignores stale response on rapid ticker switch', async () => {
    let resolveFirst: ((value: NewsPageResult) => void) | undefined;
    let firstSignal: AbortSignal | undefined;

    const mockFetch = jest
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            items: [
              { symbol: 'AAPL', name: 'Apple Inc.', exchange: 'NASDAQ', currency: 'USD', asset_class: 'EQUITY' },
              { symbol: 'MSFT', name: 'Microsoft Corp.', exchange: 'NASDAQ', currency: 'USD', asset_class: 'EQUITY' },
            ],
            count: 2,
          },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            symbol: 'AAPL',
            price: 210,
            currency: 'USD',
            change: 1,
            change_pct: 0.0048,
            source: 'licensed-exchange-feed',
            as_of: '2026-12-01T14:00:00Z',
            fetched_at: '2026-12-01T14:00:01Z',
            freshness: 'LIVE',
          },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            symbol: 'MSFT',
            price: 420,
            currency: 'USD',
            change: 2,
            change_pct: 0.0048,
            source: 'licensed-exchange-feed',
            as_of: '2026-12-01T14:00:00Z',
            fetched_at: '2026-12-01T14:00:01Z',
            freshness: 'LIVE',
          },
        }),
      });
    configureMarketService({
      mode: 'api',
      apiBaseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as unknown as typeof fetch,
    });

    const listTickerSentiment = jest
      .fn()
      .mockImplementationOnce((_ticker, _opts, signal?: AbortSignal) => {
        firstSignal = signal;
        return new Promise<NewsPageResult>((resolve) => {
          resolveFirst = resolve;
        });
      })
      .mockResolvedValueOnce({
        items: [
          {
            article_id: 'msft-1',
            title: 'MSFT headline',
            summary: null,
            url: 'https://example.com/msft',
            source: 'Reuters',
            ticker: 'MSFT',
            published_at: '2026-12-01T14:00:00Z',
            sentiment: {
              label: 'positive',
              model_version: 'finbert-v1',
              scored_at: '2026-12-01T14:05:00Z',
              is_informational: true,
              disclaimer: 'Informational sentiment only.',
            },
          },
        ],
        page: 1,
        page_size: 1,
        total: 1,
        total_pages: 1,
      } satisfies NewsPageResult);

    render(<MarketPage api={{ listTickerSentiment }} />);

    fireEvent.change(screen.getByLabelText(/search securities/i), { target: { value: 'A' } });
    fireEvent.click(screen.getByRole('button', { name: /search/i }));

    fireEvent.click(await screen.findByRole('button', { name: /AAPL/i }));
    fireEvent.click(await screen.findByRole('button', { name: /MSFT/i }));

    await waitFor(() => {
      expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
        'data-sentiment-status',
        'positive'
      );
    });
    expect(firstSignal?.aborted).toBe(true);

    resolveFirst?.({
      items: [
        {
          article_id: 'aapl-stale',
          title: 'AAPL stale headline',
          summary: null,
          url: 'https://example.com/aapl',
          source: 'Reuters',
          ticker: 'AAPL',
          published_at: '2026-12-01T12:00:00Z',
          sentiment: {
            label: 'negative',
            model_version: 'finbert-v1',
            scored_at: '2026-12-01T12:05:00Z',
            is_informational: true,
            disclaimer: 'Stale AAPL sentiment.',
          },
        },
      ],
      page: 1,
      page_size: 1,
      total: 1,
      total_pages: 1,
    });

    expect(screen.getByTestId('market-sentiment-badge')).toHaveAttribute(
      'data-sentiment-status',
      'positive'
    );
    expect(screen.getByTestId('market-sentiment-note')).toHaveTextContent('Informational sentiment only.');
  });
});
