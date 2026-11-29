export type DataStatus =
  | 'LIVE'
  | 'DELAYED'
  | 'END_OF_DAY'
  | 'CACHED'
  | 'MARKET_CLOSED'
  | 'STALE'
  | 'UNAVAILABLE';

export type MarketMode = 'fixture' | 'api';

export interface DataFreshness {
  status: DataStatus;
  source: string;
  as_of: string | null;
  fetched_at: string | null;
  reason?: string | null;
}

export interface MarketSecurity {
  securityId: string;
  symbol: string;
  name: string;
  assetType: string;
  exchange: string;
  currency: string;
}

export interface MarketQuote {
  symbol: string;
  price: number;
  priceAvailable?: boolean;
  currency: string;
  changeValue: number;
  changePercent: number;
  source: string;
  dataAsOf: string;
  dataStatus: DataStatus;
  fetchedAt?: string | null;
  reason?: string | null;
  freshness?: DataFreshness;
}

export interface WatchlistItem {
  symbol: string;
  name: string;
  addedAt: string;
  securityId?: string;
  exchange?: string;
  currency?: string;
  price?: number | null;
  changeValue?: number | null;
  changePercent?: number | null;
  source?: string;
  dataAsOf?: string | null;
  dataStatus?: DataStatus;
  freshness?: DataFreshness;
}

export interface MarketServiceConfig {
  mode: MarketMode;
  apiBaseUrl: string;
  timeoutMs: number;
  fetchImpl?: typeof fetch;
  getAuthToken?: () => string | null;
}

export interface FreshnessBadgeMeta {
  status: DataStatus;
  label: string;
  description: string;
  color: string;
  background: string;
  borderColor: string;
}

const VALID_DATA_STATUSES: ReadonlySet<string> = new Set<DataStatus>([
  'LIVE',
  'DELAYED',
  'END_OF_DAY',
  'CACHED',
  'MARKET_CLOSED',
  'STALE',
  'UNAVAILABLE',
]);

export function normalizeDataStatus(value: unknown): DataStatus {
  if (typeof value === 'string') {
    const normalized = value.trim().toUpperCase();
    if (VALID_DATA_STATUSES.has(normalized)) {
      return normalized as DataStatus;
    }
  }
  return 'UNAVAILABLE';
}

export const FRESHNESS_BADGE_META: Record<DataStatus, FreshnessBadgeMeta> = {
  LIVE: {
    status: 'LIVE',
    label: 'Live',
    description: 'Licensed real-time market feed',
    color: '#34d399',
    background: 'rgba(16, 185, 129, 0.14)',
    borderColor: 'rgba(16, 185, 129, 0.45)',
  },
  DELAYED: {
    status: 'DELAYED',
    label: 'Delayed',
    description: 'Delayed upstream provider quote',
    color: '#fbbf24',
    background: 'rgba(245, 158, 11, 0.14)',
    borderColor: 'rgba(245, 158, 11, 0.45)',
  },
  END_OF_DAY: {
    status: 'END_OF_DAY',
    label: 'End of day',
    description: 'Latest market close settlement price',
    color: '#60a5fa',
    background: 'rgba(59, 130, 246, 0.14)',
    borderColor: 'rgba(59, 130, 246, 0.45)',
  },
  CACHED: {
    status: 'CACHED',
    label: 'Cached',
    description: 'Served from validated cache within TTL',
    color: '#22d3ee',
    background: 'rgba(6, 182, 212, 0.14)',
    borderColor: 'rgba(6, 182, 212, 0.45)',
  },
  MARKET_CLOSED: {
    status: 'MARKET_CLOSED',
    label: 'Market closed',
    description: 'Exchange is currently closed',
    color: '#cbd5e1',
    background: 'rgba(148, 163, 184, 0.14)',
    borderColor: 'rgba(148, 163, 184, 0.4)',
  },
  STALE: {
    status: 'STALE',
    label: 'Stale',
    description: 'Last stored quote shown during upstream delay or outage',
    color: '#fb923c',
    background: 'rgba(249, 115, 22, 0.14)',
    borderColor: 'rgba(249, 115, 22, 0.45)',
  },
  UNAVAILABLE: {
    status: 'UNAVAILABLE',
    label: 'Unavailable',
    description: 'No usable market price returned by provider',
    color: '#f87171',
    background: 'rgba(239, 68, 68, 0.14)',
    borderColor: 'rgba(239, 68, 68, 0.45)',
  },
};

export function getFreshnessBadgeMeta(status: DataStatus | string | undefined | null): FreshnessBadgeMeta {
  return FRESHNESS_BADGE_META[normalizeDataStatus(status)];
}
