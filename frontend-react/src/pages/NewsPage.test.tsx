import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import {
  DEFAULT_NEWS_INFORMATIONAL_NOTE,
  NewsPage,
  formatNewsTimestamp,
  sanitizeExternalHttpUrl,
} from './NewsPage';
import {
  NewsPageResult,
  PlatformApiClient,
  PlatformApiError,
  setActiveLocalSessionToken,
} from '../services/platformApi';

function makeNewsPageResult(overrides: Partial<NewsPageResult> = {}): NewsPageResult {
  return {
    items: [
      {
        article_id: 'art-1',
        title: 'Apple expands silicon supply chain partners',
        summary: 'Quarterly supplier report outlines chip packaging capacity.',
        url: 'https://example.com/news/apple-silicon',
        source: 'Reuters',
        ticker: 'AAPL',
        published_at: '2026-12-01T14:30:00Z',
        sentiment: {
          label: 'positive',
          model_version: 'finbert-v1',
          scored_at: '2026-12-01T14:35:00Z',
          is_informational: true,
          disclaimer: 'Informational sentiment only; not investment advice.',
        },
      },
      {
        article_id: 'art-2',
        title: 'Cloud infrastructure spending cools slightly in Q4',
        summary: null,
        url: 'https://example.com/news/cloud-q4',
        source: 'Financial Times',
        ticker: 'MSFT',
        published_at: '2026-12-01T12:00:00Z',
        sentiment: {
          label: 'negative',
          model_version: 'lexicon-v1',
          scored_at: '2026-12-01T12:05:00Z',
          is_informational: true,
          disclaimer: 'Informational sentiment only; not investment advice.',
        },
      },
      {
        article_id: 'art-3',
        title: 'Index committee announces routine quarterly rebalance',
        summary: 'No major sector weight shifts reported.',
        url: 'https://example.com/news/rebalance',
        source: 'Bloomberg',
        ticker: null,
        published_at: '2026-12-01T09:15:00Z',
        sentiment: {
          label: 'neutral',
          model_version: 'finbert-v1',
          scored_at: '2026-12-01T09:20:00Z',
          is_informational: true,
          disclaimer: 'Informational sentiment only; not investment advice.',
        },
      },
      {
        article_id: 'art-4',
        title: 'Newly ingested filing awaiting sentiment scoring',
        summary: 'Pending NLP pipeline run.',
        url: 'http://example.com/news/unscored',
        source: 'MarketWire',
        ticker: 'NVDA',
        published_at: '2026-12-01T08:00:00Z',
        sentiment: null,
      },
    ],
    page: 1,
    page_size: 20,
    total: 4,
    total_pages: 1,
    ...overrides,
  };
}

describe('NewsPage', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    globalThis.fetch = originalFetch;
    setActiveLocalSessionToken(null);
    jest.restoreAllMocks();
  });

  test('renders verified headlines, sources, formatted times, ticker badges, sentiment badges, and informational notes', async () => {
    const listNews = jest.fn().mockResolvedValue(makeNewsPageResult());

    render(<NewsPage api={{ listNews }} />);

    expect(screen.getByTestId('news-informational-banner')).toHaveTextContent(/informational news feed only/i);

    const list = await screen.findByTestId('news-article-list');
    expect(within(list).getByText('Apple expands silicon supply chain partners')).toBeInTheDocument();

    const firstLink = within(list).getByRole('link', {
      name: /Apple expands silicon supply chain partners/i,
    });
    expect(firstLink).toHaveAttribute('href', 'https://example.com/news/apple-silicon');
    expect(firstLink).toHaveAttribute('target', '_blank');
    expect(firstLink).toHaveAttribute('rel', 'noopener noreferrer');

    expect(screen.getByTestId('news-article-ticker-art-1')).toHaveTextContent('AAPL');
    expect(screen.getByTestId('news-article-sentiment-art-1')).toHaveAttribute(
      'data-sentiment-status',
      'positive'
    );
    expect(screen.getByTestId('news-article-sentiment-art-1')).toHaveTextContent('Sentiment: Positive');

    expect(screen.getByTestId('news-article-sentiment-art-2')).toHaveAttribute(
      'data-sentiment-status',
      'negative'
    );
    expect(screen.getByTestId('news-article-sentiment-art-3')).toHaveAttribute(
      'data-sentiment-status',
      'neutral'
    );
    expect(screen.getByTestId('news-article-sentiment-art-4')).toHaveAttribute(
      'data-sentiment-status',
      'unavailable'
    );
    expect(screen.getByTestId('news-article-sentiment-art-4')).toHaveTextContent('Sentiment: Unavailable');

    const firstMeta = screen.getByTestId('news-article-meta-art-1');
    expect(firstMeta).toHaveTextContent('Source: Reuters');
    expect(firstMeta).toHaveTextContent('Model: finbert-v1');
    const timeEl = firstMeta.querySelector('time');
    expect(timeEl).not.toBeNull();
    expect(timeEl).toHaveAttribute('dateTime', '2026-12-01T14:30:00Z');
    expect(timeEl?.textContent).toBe(formatNewsTimestamp('2026-12-01T14:30:00Z'));

    expect(screen.getByTestId('news-article-disclaimer-art-1')).toHaveTextContent(
      'Informational sentiment only; not investment advice.'
    );
    expect(screen.getByTestId('news-article-disclaimer-art-4')).toHaveTextContent(
      DEFAULT_NEWS_INFORMATIONAL_NOTE
    );
    expect(document.body.textContent ?? '').not.toMatch(
      /\b(strong buy|strong sell|guaranteed return)\b/i
    );
  });

  test('blocks unsafe non-http article URLs and handles missing source or invalid publication timestamps', async () => {
    expect(sanitizeExternalHttpUrl('javascript:alert(1)')).toBeNull();
    expect(sanitizeExternalHttpUrl('data:text/html,<script>')).toBeNull();
    expect(sanitizeExternalHttpUrl('https://news.example.org/item')).toBe(
      'https://news.example.org/item'
    );

    const listNews = jest.fn().mockResolvedValue(
      makeNewsPageResult({
        items: [
          {
            article_id: 'art-unsafe',
            title: 'Untrusted script URL article',
            summary: null,
            url: 'javascript:alert(1)',
            source: '',
            ticker: 'INFY',
            published_at: 'not-a-timestamp',
            sentiment: null,
          },
        ],
        total: 1,
        total_pages: 1,
      })
    );

    render(<NewsPage api={{ listNews }} />);

    await screen.findByTestId('news-article-art-unsafe');
    expect(screen.queryByRole('link', { name: /Untrusted script URL article/i })).toBeNull();
    expect(screen.getByText('Untrusted script URL article')).toBeInTheDocument();
    expect(screen.getByTestId('news-article-meta-art-unsafe')).toHaveTextContent('Source: Source unavailable');
    expect(screen.getByTestId('news-article-meta-art-unsafe')).toHaveTextContent(
      'Publication time unavailable'
    );
  });

  test('renders loading state while fetching and empty state when no articles match', async () => {
    let resolvePending: ((value: NewsPageResult) => void) | undefined;
    const pendingPromise = new Promise<NewsPageResult>((resolve) => {
      resolvePending = resolve;
    });
    const listNews = jest.fn().mockReturnValue(pendingPromise);

    render(<NewsPage api={{ listNews }} />);
    expect(screen.getByTestId('news-loading-state')).toBeInTheDocument();

    resolvePending?.(
      makeNewsPageResult({
        items: [],
        total: 0,
        total_pages: 0,
      })
    );

    const empty = await screen.findByTestId('news-empty-state');
    expect(empty).toHaveTextContent('No market news articles available');
  });

  test('renders error state on API failure and recovers on retry', async () => {
    const listNews = jest
      .fn()
      .mockRejectedValueOnce(
        new PlatformApiError('News storage temporarily unavailable', 'NEWS_UNAVAILABLE', 503)
      )
      .mockResolvedValueOnce(makeNewsPageResult());

    render(<NewsPage api={{ listNews }} />);

    const errorBox = await screen.findByTestId('news-error-state');
    expect(errorBox).toHaveTextContent('News feed unavailable');
    expect(errorBox).toHaveTextContent('NEWS_UNAVAILABLE');

    fireEvent.click(within(errorBox).getByRole('button', { name: /retry/i }));

    await screen.findByTestId('news-article-list');
    expect(listNews).toHaveBeenCalledTimes(2);
  });

  test('supports server-side pagination with Previous and Next controls', async () => {
    const listNews = jest
      .fn()
      .mockImplementation(async (options) => {
        const currentPage = options?.page ?? 1;
        return makeNewsPageResult({
          items: [
            {
              article_id: `page-${currentPage}`,
              title: `Headline on page ${currentPage}`,
              summary: null,
              url: `https://example.com/${currentPage}`,
              source: 'Reuters',
              ticker: 'AAPL',
              published_at: '2026-12-01T14:30:00Z',
              sentiment: null,
            },
          ],
          page: currentPage,
          page_size: 1,
          total: 2,
          total_pages: 2,
        });
      });

    render(<NewsPage api={{ listNews }} pageSize={1} />);

    await screen.findByText('Headline on page 1');
    const prevButton = screen.getByRole('button', { name: 'Previous' });
    const nextButton = screen.getByRole('button', { name: 'Next' });
    expect(prevButton).toBeDisabled();
    expect(nextButton).toBeEnabled();

    fireEvent.click(nextButton);
    await screen.findByText('Headline on page 2');
    expect(listNews).toHaveBeenLastCalledWith(
      { ticker: undefined, sentiment: undefined, page: 2, pageSize: 1 },
      expect.any(AbortSignal)
    );
    expect(screen.getByRole('button', { name: 'Previous' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Previous' }));
    await screen.findByText('Headline on page 1');
    expect(listNews).toHaveBeenLastCalledWith(
      { ticker: undefined, sentiment: undefined, page: 1, pageSize: 1 },
      expect.any(AbortSignal)
    );
  });

  test('filters by ticker and sentiment, clears filters, and validates invalid ticker symbols client-side', async () => {
    const listNews = jest.fn().mockResolvedValue(makeNewsPageResult());

    render(<NewsPage api={{ listNews }} />);
    await screen.findByTestId('news-article-list');

    const tickerInput = screen.getByLabelText('Ticker filter');
    fireEvent.change(tickerInput, { target: { value: 'invalid symbol!' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply Filters' }));

    expect(await screen.findByTestId('news-filter-error')).toHaveTextContent(
      /Enter a valid ticker symbol/i
    );
    expect(listNews).toHaveBeenCalledTimes(1);

    fireEvent.change(tickerInput, { target: { value: ' reliance.ns ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply Filters' }));

    await waitFor(() => {
      expect(listNews).toHaveBeenLastCalledWith(
        { ticker: 'RELIANCE.NS', sentiment: undefined, page: 1, pageSize: 20 },
        expect.any(AbortSignal)
      );
    });

    const sentimentSelect = screen.getByLabelText('Sentiment');
    fireEvent.change(sentimentSelect, { target: { value: 'negative' } });

    await waitFor(() => {
      expect(listNews).toHaveBeenLastCalledWith(
        { ticker: 'RELIANCE.NS', sentiment: 'negative', page: 1, pageSize: 20 },
        expect.any(AbortSignal)
      );
    });

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    await waitFor(() => {
      expect(listNews).toHaveBeenLastCalledWith(
        { ticker: undefined, sentiment: undefined, page: 1, pageSize: 20 },
        expect.any(AbortSignal)
      );
    });
  });

  test('aborts in-flight requests and ignores stale responses on rapid filter changes', async () => {
    let resolveFirst: ((value: NewsPageResult) => void) | undefined;
    let firstSignal: AbortSignal | undefined;

    const listNews = jest
      .fn()
      .mockImplementationOnce((_opts, signal?: AbortSignal) => {
        firstSignal = signal;
        return new Promise<NewsPageResult>((resolve) => {
          resolveFirst = resolve;
        });
      })
      .mockResolvedValueOnce(
        makeNewsPageResult({
          items: [
            {
              article_id: 'art-fresh',
              title: 'Fresh Positive Headline',
              summary: null,
              url: 'https://example.com/fresh',
              source: 'Reuters',
              ticker: 'AAPL',
              published_at: '2026-12-01T15:00:00Z',
              sentiment: null,
            },
          ],
          total: 1,
          total_pages: 1,
        })
      );

    render(<NewsPage api={{ listNews }} />);

    fireEvent.change(screen.getByLabelText('Sentiment'), { target: { value: 'positive' } });

    await screen.findByText('Fresh Positive Headline');
    expect(firstSignal?.aborted).toBe(true);

    resolveFirst?.(
      makeNewsPageResult({
        items: [
          {
            article_id: 'art-stale',
            title: 'Stale Headline Should Not Appear',
            summary: null,
            url: 'https://example.com/stale',
            source: 'OldSource',
            ticker: 'MSFT',
            published_at: '2026-12-01T10:00:00Z',
            sentiment: null,
          },
        ],
        total: 1,
        total_pages: 1,
      })
    );

    expect(screen.getByText('Fresh Positive Headline')).toBeInTheDocument();
    expect(screen.queryByText('Stale Headline Should Not Appear')).toBeNull();
  });

  test('calls live /api/v1/news endpoint via default platformApi with normalized query params and bearer header', async () => {
    setActiveLocalSessionToken('local_persona_token_news_test');
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        success: true,
        message: 'News retrieved',
        data: makeNewsPageResult({ total: 1, total_pages: 1 }),
      }),
    } as Response);
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    render(<NewsPage />);

    await screen.findByTestId('news-article-list');
    expect(fetchMock).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/api/v1/news?page=1&page_size=20',
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({
          Authorization: 'Bearer local_persona_token_news_test',
        }),
      })
    );
  });
});
