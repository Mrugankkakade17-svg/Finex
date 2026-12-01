/// Canonical prototype data status label.
/// Mirrors dataStatus in the FinEx standard response envelope.
enum DataStatus {
  live,
  delayed,
  endOfDay,
  cached,
  unavailable,
}

extension DataStatusLabel on DataStatus {
  String get label {
    switch (this) {
      case DataStatus.live:
        return 'Live';
      case DataStatus.delayed:
        return 'Delayed';
      case DataStatus.endOfDay:
        return 'End of day';
      case DataStatus.cached:
        return 'Cached';
      case DataStatus.unavailable:
        return 'Unavailable';
    }
  }
}

/// Parse a backend freshness string (e.g. "CACHED", "DELAYED") into a
/// [DataStatus] enum value.  Returns [DataStatus.unavailable] for
/// unrecognised or null inputs so the client always degrades gracefully.
DataStatus parseDataStatus(String? raw) {
  if (raw == null) return DataStatus.unavailable;
  switch (raw.toUpperCase()) {
    case 'LIVE':
      return DataStatus.live;
    case 'DELAYED':
      return DataStatus.delayed;
    case 'END_OF_DAY':
      return DataStatus.endOfDay;
    case 'CACHED':
      return DataStatus.cached;
    case 'STALE':
      return DataStatus.cached; // map backend STALE → client cached
    default:
      return DataStatus.unavailable;
  }
}

class MarketSecurity {
  final String securityId;
  final String symbol;
  final String name;
  final String assetType;
  final String exchange;
  final String currency;

  const MarketSecurity({
    required this.securityId,
    required this.symbol,
    required this.name,
    required this.assetType,
    required this.exchange,
    required this.currency,
  });

  /// Deserialise from the `/api/v1/market/instruments` JSON shape.
  /// Backend returns: { symbol, name, exchange, asset_class, currency }.
  factory MarketSecurity.fromJson(Map<String, dynamic> json) {
    final sym = (json['symbol'] ?? '').toString().toUpperCase();
    return MarketSecurity(
      securityId: 'sec_${sym.toLowerCase()}',
      symbol: sym,
      name: (json['name'] ?? '').toString(),
      assetType: (json['asset_class'] ?? 'EQUITY').toString(),
      exchange: (json['exchange'] ?? '').toString(),
      currency: (json['currency'] ?? 'USD').toString(),
    );
  }

  Map<String, dynamic> toJson() => {
        'symbol': symbol,
        'name': name,
        'exchange': exchange,
        'asset_class': assetType,
        'currency': currency,
      };
}

class MarketQuote {
  final String symbol;
  final double price;
  final String currency;
  final double changeValue;
  final double changePercent;
  final String source;
  final DateTime dataAsOf;
  final DataStatus dataStatus;

  const MarketQuote({
    required this.symbol,
    required this.price,
    required this.currency,
    required this.changeValue,
    required this.changePercent,
    required this.source,
    required this.dataAsOf,
    required this.dataStatus,
  });

  /// Deserialise from the backend `MarketQuoteResponse` shape.
  factory MarketQuote.fromJson(Map<String, dynamic> json) {
    return MarketQuote(
      symbol: (json['symbol'] ?? '').toString().toUpperCase(),
      price: (json['price'] as num?)?.toDouble() ?? 0,
      currency: (json['currency'] ?? 'USD').toString(),
      changeValue: (json['change'] as num?)?.toDouble() ?? 0,
      changePercent: (json['change_pct'] as num?)?.toDouble() ?? 0,
      source: (json['source'] ?? 'unknown').toString(),
      dataAsOf: DateTime.tryParse(
            (json['as_of'] ?? json['fetched_at'] ?? '').toString(),
          ) ??
          DateTime.now(),
      dataStatus: parseDataStatus(json['freshness']?.toString()),
    );
  }
}

class WatchlistItem {
  final String symbol;
  final String name;
  final DateTime addedAt;

  const WatchlistItem({
    required this.symbol,
    required this.name,
    required this.addedAt,
  });

  /// Deserialise from the `/api/v1/watchlists/{id}/items` JSON shape.
  /// Backend returns: { instrument_id, added_at }.
  factory WatchlistItem.fromJson(Map<String, dynamic> json) {
    return WatchlistItem(
      symbol: (json['instrument_id'] ?? json['symbol'] ?? '').toString(),
      name: (json['name'] ?? json['instrument_id'] ?? '').toString(),
      addedAt: DateTime.tryParse(
            (json['added_at'] ?? '').toString(),
          ) ??
          DateTime.now(),
    );
  }
}

/// Summary of a backend watchlist resource.
class WatchlistSummary {
  final String watchlistId;
  final String name;
  final int itemCount;

  const WatchlistSummary({
    required this.watchlistId,
    required this.name,
    required this.itemCount,
  });

  factory WatchlistSummary.fromJson(Map<String, dynamic> json) {
    return WatchlistSummary(
      watchlistId: (json['watchlist_id'] ?? '').toString(),
      name: (json['name'] ?? '').toString(),
      itemCount: (json['item_count'] as num?)?.toInt() ?? 0,
    );
  }
}
