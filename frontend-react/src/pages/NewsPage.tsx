import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import { ExternalLink, Newspaper, RefreshCw, Search } from 'lucide-react';
import { CapabilityBanner, EmptyState, ErrorState, LoadingState } from '../components';
import {
  NewsArticleItem,
  NewsPageResult,
  NewsSentiment,
  PlatformApiClient,
  PlatformApiError,
  SentimentLabel,
  platformApi,
} from '../services/platformApi';

export const DEFAULT_NEWS_INFORMATIONAL_NOTE =
  'Informational market news and sentiment analysis only. Does not constitute investment advice, buy/sell recommendations, or return predictions.';

const TICKER_PATTERN = /^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$/;

export function isValidNewsTicker(value: string): boolean {
  return TICKER_PATTERN.test(value.trim());
}

export function sanitizeExternalHttpUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl || !rawUrl.trim()) {
    return null;
  }
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

export function formatNewsTimestamp(rawTimestamp: string | null | undefined): string {
  if (!rawTimestamp || !rawTimestamp.trim()) {
    return 'Publication time unavailable';
  }
  const timestampMs = Date.parse(rawTimestamp.trim());
  if (Number.isNaN(timestampMs)) {
    return 'Publication time unavailable';
  }
  return new Date(timestampMs).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

export interface SentimentBadgeAppearance {
  status: SentimentLabel | 'unavailable';
  label: string;
  accessibleText: string;
  color: string;
  background: string;
  borderColor: string;
}

const SENTIMENT_BADGE_MAP: Record<SentimentLabel | 'unavailable', SentimentBadgeAppearance> = {
  positive: {
    status: 'positive',
    label: 'Positive',
    accessibleText: 'Informational sentiment: Positive',
    color: 'var(--status-success, #16654E)',
    background: 'rgba(22, 101, 78, 0.14)',
    borderColor: 'rgba(22, 101, 78, 0.42)',
  },
  negative: {
    status: 'negative',
    label: 'Negative',
    accessibleText: 'Informational sentiment: Negative',
    color: 'var(--status-error, #B42318)',
    background: 'rgba(180, 35, 24, 0.14)',
    borderColor: 'rgba(180, 35, 24, 0.42)',
  },
  neutral: {
    status: 'neutral',
    label: 'Neutral',
    accessibleText: 'Informational sentiment: Neutral',
    color: 'var(--color-text, #182C31)',
    background: 'var(--color-surface-elevated, #F1F5F4)',
    borderColor: 'var(--color-border, #CBD5D2)',
  },
  unavailable: {
    status: 'unavailable',
    label: 'Unavailable',
    accessibleText: 'Informational sentiment: Unavailable',
    color: 'var(--color-text-muted, #496368)',
    background: 'var(--color-surface-elevated, #F1F5F4)',
    borderColor: 'var(--color-border, #CBD5D2)',
  },
};

export function resolveSentimentBadgeMeta(
  sentiment: NewsSentiment | null | undefined
): SentimentBadgeAppearance {
  if (!sentiment) {
    return SENTIMENT_BADGE_MAP.unavailable;
  }
  return SENTIMENT_BADGE_MAP[sentiment.label] ?? SENTIMENT_BADGE_MAP.unavailable;
}

export interface NewsPageProps {
  api?: Pick<PlatformApiClient, 'listNews'>;
  pageSize?: number;
}

const DEFAULT_PAGE_SIZE = 20;

export const NewsPage: React.FC<NewsPageProps> = ({
  api = platformApi,
  pageSize = DEFAULT_PAGE_SIZE,
}) => {
  const tickerInputId = useId();
  const sentimentSelectId = useId();

  const [tickerInput, setTickerInput] = useState('');
  const [appliedTicker, setAppliedTicker] = useState<string | undefined>(undefined);
  const [sentimentFilter, setSentimentFilter] = useState<SentimentLabel | ''>('');
  const [page, setPage] = useState(1);
  const [validationError, setValidationError] = useState<string | null>(null);

  const [newsPage, setNewsPage] = useState<NewsPageResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; code?: string } | null>(null);

  const requestSeqRef = useRef(0);
  const activeControllerRef = useRef<AbortController | null>(null);

  const fetchNews = useCallback(
    async (
      targetPage: number,
      targetTicker: string | undefined,
      targetSentiment: SentimentLabel | ''
    ) => {
      if (!api.listNews) {
        setLoading(false);
        setNewsPage(null);
        setError({
          message: 'News API client method is unavailable.',
          code: 'API_UNAVAILABLE',
        });
        return;
      }

      activeControllerRef.current?.abort();
      const controller = new AbortController();
      activeControllerRef.current = controller;
      const requestId = ++requestSeqRef.current;

      setLoading(true);
      setError(null);

      try {
        const result = await api.listNews(
          {
            ticker: targetTicker,
            sentiment: targetSentiment || undefined,
            page: targetPage,
            pageSize,
          },
          controller.signal
        );
        if (controller.signal.aborted || requestId !== requestSeqRef.current) {
          return;
        }
        setNewsPage(result);
      } catch (err) {
        if (
          controller.signal.aborted ||
          requestId !== requestSeqRef.current ||
          (err instanceof PlatformApiError && err.code === 'REQUEST_CANCELLED')
        ) {
          return;
        }
        setNewsPage(null);
        setError({
          message: err instanceof Error ? err.message : 'Unable to load market news right now.',
          code: err instanceof PlatformApiError ? err.code : undefined,
        });
      } finally {
        if (requestId === requestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [api, pageSize]
  );

  useEffect(() => {
    void fetchNews(page, appliedTicker, sentimentFilter);
    return () => {
      activeControllerRef.current?.abort();
    };
  }, [fetchNews, page, appliedTicker, sentimentFilter]);

  const handleFilterSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const cleaned = tickerInput.trim().toUpperCase();
    if (cleaned && !isValidNewsTicker(cleaned)) {
      setValidationError(
        'Enter a valid ticker symbol using letters, numbers, dots, or hyphens (e.g. AAPL, RELIANCE.NS).'
      );
      return;
    }
    setValidationError(null);
    const nextTicker = cleaned || undefined;
    if (nextTicker === appliedTicker && page === 1) {
      void fetchNews(1, nextTicker, sentimentFilter);
      return;
    }
    setPage(1);
    setAppliedTicker(nextTicker);
  };

  const handleClearFilters = () => {
    setValidationError(null);
    setTickerInput('');
    if (!appliedTicker && !sentimentFilter && page === 1) {
      void fetchNews(1, undefined, '');
      return;
    }
    setPage(1);
    setAppliedTicker(undefined);
    setSentimentFilter('');
  };

  const handleSentimentChange = (value: string) => {
    const next = (value === 'positive' || value === 'negative' || value === 'neutral'
      ? value
      : '') as SentimentLabel | '';
    setPage(1);
    setSentimentFilter(next);
  };

  const items: NewsArticleItem[] = newsPage?.items ?? [];
  const total = newsPage?.total ?? 0;
  const totalPages = newsPage?.total_pages ?? 0;

  return (
    <section className="local-dashboard" aria-labelledby="news-page-heading">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '16px',
        }}
      >
        <div>
          <p className="local-eyebrow">MARKET NEWS &amp; SENTIMENT</p>
          <h1 id="news-page-heading" tabIndex={-1} style={{ marginBottom: '6px' }}>
            Market News
          </h1>
          <p className="local-lede" style={{ marginBottom: 0 }}>
            Educational market headlines with source attribution, publication times, and
            pre-computed informational sentiment.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          data-testid="news-refresh-button"
          disabled={loading}
          onClick={() => {
            void fetchNews(page, appliedTicker, sentimentFilter);
          }}
        >
          <RefreshCw size={15} aria-hidden="true" />
          <span>Refresh</span>
        </button>
      </div>

      <CapabilityBanner
        kind="EDUCATIONAL"
        featureName="Informational Market News"
        status="AVAILABLE"
        testId="news-informational-banner"
        summary="Informational news feed only — articles and automated sentiment scores never recommend buying, selling, or predicting returns."
      />

      <form
        onSubmit={handleFilterSubmit}
        aria-label="Filter market news"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '12px',
          alignItems: 'flex-end',
          marginBottom: '20px',
        }}
      >
        <div style={{ flex: '1 1 220px', minWidth: '180px' }}>
          <label
            htmlFor={tickerInputId}
            style={{
              display: 'block',
              fontSize: '0.82rem',
              fontWeight: 700,
              color: 'var(--color-text-muted)',
              marginBottom: '6px',
            }}
          >
            Ticker filter
          </label>
          <div style={{ position: 'relative' }}>
            <Search
              size={16}
              aria-hidden="true"
              style={{
                position: 'absolute',
                left: '12px',
                top: '50%',
                transform: 'translateY(-50%)',
                color: 'var(--color-text-muted)',
              }}
            />
            <input
              id={tickerInputId}
              type="text"
              value={tickerInput}
              onChange={(e) => {
                setTickerInput(e.target.value);
                if (validationError) setValidationError(null);
              }}
              placeholder="e.g. AAPL, MSFT, RELIANCE.NS"
              style={{ width: '100%', paddingLeft: '36px' }}
            />
          </div>
        </div>

        <div style={{ flex: '0 1 190px', minWidth: '160px' }}>
          <label
            htmlFor={sentimentSelectId}
            style={{
              display: 'block',
              fontSize: '0.82rem',
              fontWeight: 700,
              color: 'var(--color-text-muted)',
              marginBottom: '6px',
            }}
          >
            Sentiment
          </label>
          <select
            id={sentimentSelectId}
            value={sentimentFilter}
            onChange={(e) => handleSentimentChange(e.target.value)}
            style={{ width: '100%' }}
          >
            <option value="">All sentiments</option>
            <option value="positive">Positive</option>
            <option value="negative">Negative</option>
            <option value="neutral">Neutral</option>
          </select>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button type="submit" className="btn-primary">
            Apply Filters
          </button>
          {(appliedTicker || sentimentFilter || tickerInput) && (
            <button type="button" className="btn-secondary" onClick={handleClearFilters}>
              Clear
            </button>
          )}
        </div>
      </form>

      {validationError && (
        <div
          role="alert"
          data-testid="news-filter-error"
          className="local-warning"
          style={{ marginBottom: '16px', padding: '12px 16px', borderRadius: '10px' }}
        >
          {validationError}
        </div>
      )}

      {loading && (
        <LoadingState
          title="Loading market news…"
          message="Fetching verified market articles and informational sentiment records."
          testId="news-loading-state"
        />
      )}

      {!loading && error && (
        <ErrorState
          title="News feed unavailable"
          message={error.message}
          errorCode={error.code}
          onRetry={() => {
            void fetchNews(page, appliedTicker, sentimentFilter);
          }}
          testId="news-error-state"
        />
      )}

      {!loading && !error && newsPage && items.length === 0 && (
        <EmptyState
          icon={<Newspaper size={28} />}
          title="No market news articles available"
          message={
            appliedTicker || sentimentFilter
              ? 'No articles matched your active filters. Clear filters to view all available market news.'
              : 'Ingested market articles will appear here once stored by the news ingestion job.'
          }
          actionLabel={appliedTicker || sentimentFilter ? 'Clear filters' : undefined}
          onAction={appliedTicker || sentimentFilter ? handleClearFilters : undefined}
          testId="news-empty-state"
        />
      )}

      {!loading && !error && newsPage && items.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div
            data-testid="news-article-list"
            style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}
          >
            {items.map((article) => {
              const safeUrl = sanitizeExternalHttpUrl(article.url);
              const badge = resolveSentimentBadgeMeta(article.sentiment);
              const hasValidTime = Boolean(
                article.published_at && !Number.isNaN(Date.parse(article.published_at))
              );
              const formattedTime = formatNewsTimestamp(article.published_at);
              const sourceLabel = article.source || 'Source unavailable';
              const informationalNote =
                article.sentiment?.disclaimer ?? DEFAULT_NEWS_INFORMATIONAL_NOTE;

              return (
                <article
                  key={article.article_id}
                  data-testid={`news-article-${article.article_id}`}
                  className="glass-card"
                  style={{
                    padding: '18px 20px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '10px',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'flex-start',
                      gap: '12px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <h2
                      style={{
                        fontSize: '1.1rem',
                        margin: 0,
                        color: 'var(--color-text)',
                        flex: '1 1 280px',
                      }}
                    >
                      {safeUrl ? (
                        <a
                          href={safeUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '6px',
                            textDecoration: 'underline',
                          }}
                        >
                          <span>{article.title}</span>
                          <ExternalLink size={14} aria-hidden="true" />
                        </a>
                      ) : (
                        article.title
                      )}
                    </h2>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      {article.ticker && (
                        <span
                          data-testid={`news-article-ticker-${article.article_id}`}
                          className="badge badge-info"
                        >
                          {article.ticker}
                        </span>
                      )}
                      {article.sentiment ? (
                        <span
                          data-testid={`news-article-sentiment-${article.article_id}`}
                          data-sentiment-status={badge.status}
                          aria-label={badge.accessibleText}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            padding: '4px 10px',
                            borderRadius: '999px',
                            fontSize: '0.75rem',
                            fontWeight: 700,
                            color: badge.color,
                            background: badge.background,
                            border: `1px solid ${badge.borderColor}`,
                          }}
                        >
                          Sentiment: {badge.label}
                        </span>
                      ) : (
                        <span
                          data-testid={`news-article-sentiment-${article.article_id}`}
                          data-sentiment-status="unavailable"
                          aria-label="Informational sentiment: Unavailable"
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            padding: '4px 10px',
                            borderRadius: '999px',
                            fontSize: '0.75rem',
                            fontWeight: 700,
                            color: SENTIMENT_BADGE_MAP.unavailable.color,
                            background: SENTIMENT_BADGE_MAP.unavailable.background,
                            border: `1px solid ${SENTIMENT_BADGE_MAP.unavailable.borderColor}`,
                          }}
                        >
                          Sentiment: Unavailable
                        </span>
                      )}
                    </div>
                  </div>

                  {article.summary && (
                    <p style={{ margin: 0, color: 'var(--color-text)', fontSize: '0.92rem' }}>
                      {article.summary}
                    </p>
                  )}

                  <div
                    data-testid={`news-article-meta-${article.article_id}`}
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      gap: '12px',
                      fontSize: '0.82rem',
                      color: 'var(--color-text-muted)',
                    }}
                  >
                    <span>
                      <strong>Source:</strong> {sourceLabel}
                    </span>
                    <span>
                      <strong>Published:</strong>{' '}
                      {hasValidTime ? (
                        <time dateTime={article.published_at}>{formattedTime}</time>
                      ) : (
                        formattedTime
                      )}
                    </span>
                    {article.sentiment && (
                      <span>
                        <strong>Model:</strong> {article.sentiment.model_version}
                      </span>
                    )}
                  </div>

                  <p
                    data-testid={`news-article-disclaimer-${article.article_id}`}
                    style={{
                      margin: 0,
                      fontSize: '0.78rem',
                      color: 'var(--color-text-muted)',
                      borderTop: '1px solid var(--color-border)',
                      paddingTop: '8px',
                    }}
                  >
                    <strong>Informational note:</strong> {informationalNote}
                  </p>
                </article>
              );
            })}
          </div>

          <nav
            aria-label="News pagination"
            data-testid="news-pagination"
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
              paddingTop: '4px',
            }}
          >
            <button
              type="button"
              className="btn-secondary"
              disabled={page <= 1 || loading}
              onClick={() => setPage((current) => Math.max(1, current - 1))}
            >
              Previous
            </button>
            <span style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)' }}>
              Page {newsPage.page} of {Math.max(1, totalPages)} ({total}{' '}
              {total === 1 ? 'article' : 'articles'})
            </span>
            <button
              type="button"
              className="btn-secondary"
              disabled={totalPages === 0 || page >= totalPages || loading}
              onClick={() => setPage((current) => current + 1)}
            >
              Next
            </button>
          </nav>
        </div>
      )}
    </section>
  );
};
