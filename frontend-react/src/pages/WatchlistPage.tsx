import React, { useEffect, useState } from 'react';
import { Star, Trash2, RefreshCw, AlertTriangle } from 'lucide-react';
import { marketService } from '../services/marketService';
import { WatchlistItem, getFreshnessBadgeMeta } from '../types/market';

export const WatchlistPage: React.FC = () => {
  const [items, setItems] = useState<WatchlistItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [removingSymbol, setRemovingSymbol] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const enrichItemsWithFreshness = async (rawItems: WatchlistItem[]): Promise<WatchlistItem[]> => {
    return Promise.all(
      rawItems.map(async (item) => {
        if (item.freshness || item.dataStatus) {
          return item;
        }
        try {
          const quote = await marketService.getQuote(item.symbol);
          return {
            ...item,
            currency: item.currency ?? quote.currency,
            price: quote.priceAvailable === false || quote.dataStatus === 'UNAVAILABLE' ? null : quote.price,
            changeValue: quote.changeValue,
            changePercent: quote.changePercent,
            source: quote.source,
            dataAsOf: quote.dataAsOf,
            dataStatus: quote.dataStatus,
            freshness: quote.freshness,
          };
        } catch {
          return {
            ...item,
            dataStatus: 'UNAVAILABLE',
            freshness: {
              status: 'UNAVAILABLE',
              source: 'market-api',
              as_of: null,
              fetched_at: new Date().toISOString(),
              reason: 'Quote freshness unavailable',
            },
          };
        }
      })
    );
  };

  const loadWatchlist = async () => {
    setLoading(true);
    setError(null);
    setActionError(null);
    try {
      const result = await marketService.getWatchlist();
      const enriched = await enrichItemsWithFreshness(result);
      setItems(enriched);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load your watchlist right now.');
      setItems(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadWatchlist();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRemove = async (symbol: string) => {
    setRemovingSymbol(symbol);
    setActionError(null);
    try {
      const updated = await marketService.removeFromWatchlist(symbol);
      const enriched = await enrichItemsWithFreshness(updated);
      setItems(enriched);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Unable to remove ${symbol} from watchlist.`);
    } finally {
      setRemovingSymbol(null);
    }
  };

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px', marginBottom: '24px' }}>
        <div>
          <h2 style={{ fontSize: '1.75rem', color: '#ffffff' }}>Watchlist</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            ANALYTICAL · Securities you're tracking, with the latest available freshness status
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={loadWatchlist} disabled={loading} style={{ fontSize: '0.85rem' }}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {loading && (
        <div data-testid="watchlist-loading" style={{ color: 'var(--text-secondary)', padding: '20px 0' }}>
          Loading your watchlist…
        </div>
      )}

      {!loading && error && (
        <div
          role="alert"
          data-testid="watchlist-error"
          style={{
            padding: '16px',
            borderRadius: '8px',
            background: 'rgba(239, 68, 68, 0.1)',
            border: '1px solid rgba(239, 68, 68, 0.3)',
            color: '#ef4444',
            fontSize: '0.85rem',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle size={16} /> {error}
          </span>
          <button type="button" className="btn-secondary" onClick={loadWatchlist} style={{ fontSize: '0.75rem' }}>
            Retry
          </button>
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          data-testid="watchlist-action-error"
          style={{
            marginBottom: '16px',
            padding: '12px 16px',
            borderRadius: '8px',
            background: 'rgba(239, 68, 68, 0.1)',
            border: '1px solid rgba(239, 68, 68, 0.3)',
            color: '#ef4444',
            fontSize: '0.85rem',
          }}
        >
          {actionError}
        </div>
      )}

      {!loading && !error && items && items.length === 0 && (
        <div
          data-testid="watchlist-empty"
          className="glass-card"
          style={{ padding: '32px', textAlign: 'center', color: 'var(--text-secondary)' }}
        >
          <Star size={28} style={{ marginBottom: '10px', opacity: 0.6 }} />
          <p>Your watchlist is empty. Search for a security to add one.</p>
        </div>
      )}

      {!loading && !error && items && items.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {items.map((item) => {
            const status = item.freshness?.status ?? item.dataStatus ?? 'UNAVAILABLE';
            const badgeMeta = getFreshnessBadgeMeta(status);
            const source = item.freshness?.source ?? item.source;
            const asOf = item.freshness?.as_of ?? item.dataAsOf;
            const hasPrice = status !== 'UNAVAILABLE' && typeof item.price === 'number' && Number.isFinite(item.price);

            return (
              <div
                key={item.symbol}
                className="glass-card"
                style={{
                  padding: '16px 20px',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '16px',
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                    <span style={{ fontWeight: 600, color: '#ffffff' }}>{item.symbol}</span>
                    <span
                      data-testid={`watchlist-freshness-badge-${item.symbol}`}
                      data-status={badgeMeta.status}
                      title={badgeMeta.description}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        padding: '2px 8px',
                        borderRadius: '999px',
                        fontSize: '0.72rem',
                        fontWeight: 600,
                        color: badgeMeta.color,
                        background: badgeMeta.background,
                        border: `1px solid ${badgeMeta.borderColor}`,
                      }}
                    >
                      {badgeMeta.label}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{item.name}</div>
                  {(source || asOf) && (
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '4px' }}>
                      {source ? `Source: ${source}` : ''}
                      {source && asOf ? ' • ' : ''}
                      {asOf ? `As of ${new Date(asOf).toLocaleTimeString()}` : ''}
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                  <div style={{ textAlign: 'right' }}>
                    {hasPrice ? (
                      <span style={{ fontWeight: 600, color: '#ffffff', fontSize: '0.95rem' }}>
                        {item.price!.toFixed(2)} {item.currency ?? 'USD'}
                      </span>
                    ) : (
                      <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                        Price unavailable
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => handleRemove(item.symbol)}
                    disabled={removingSymbol === item.symbol}
                    aria-label={`Remove ${item.symbol} from watchlist`}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color: 'var(--text-muted)',
                      cursor: removingSymbol === item.symbol ? 'wait' : 'pointer',
                      padding: '6px',
                    }}
                  >
                    <Trash2 size={18} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
