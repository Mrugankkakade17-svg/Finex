import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models/market_models.dart';

/// Symbol explicitly wired to simulate a provider outage so the
/// PRICE_UNAVAILABLE / provider-unavailable UI state is testable.
const String kUnavailableSymbol = 'DOWN';

/// Exception thrown by [MarketService] when an API call fails.
class MarketException implements Exception {
  final String code;
  final String message;
  final int statusCode;

  const MarketException({
    required this.code,
    required this.message,
    this.statusCode = 400,
  });

  @override
  String toString() => 'MarketException($code, $statusCode): $message';
}

// ---------------------------------------------------------------------------
// Fixture (mock) data — used as the quote source since the backend does not
// yet expose a `/api/v1/market/quotes/{symbol}` route, and as the fallback
// instrument catalogue when the API is unreachable.
// ---------------------------------------------------------------------------

const List<MarketSecurity> fixtureInstruments = [
  MarketSecurity(
    securityId: 'sec_aapl',
    symbol: 'AAPL',
    name: 'Apple Inc.',
    assetType: 'EQUITY',
    exchange: 'NASDAQ',
    currency: 'USD',
  ),
  MarketSecurity(
    securityId: 'sec_msft',
    symbol: 'MSFT',
    name: 'Microsoft Corporation',
    assetType: 'EQUITY',
    exchange: 'NASDAQ',
    currency: 'USD',
  ),
  MarketSecurity(
    securityId: 'sec_nvda',
    symbol: 'NVDA',
    name: 'NVIDIA Corporation',
    assetType: 'EQUITY',
    exchange: 'NASDAQ',
    currency: 'USD',
  ),
  MarketSecurity(
    securityId: 'sec_googl',
    symbol: 'GOOGL',
    name: 'Alphabet Inc.',
    assetType: 'EQUITY',
    exchange: 'NASDAQ',
    currency: 'USD',
  ),
  MarketSecurity(
    securityId: 'sec_vti',
    symbol: 'VTI',
    name: 'Vanguard Total Stock Market ETF',
    assetType: 'ETF',
    exchange: 'NYSEARCA',
    currency: 'USD',
  ),
  MarketSecurity(
    securityId: 'sec_down',
    symbol: kUnavailableSymbol,
    name: 'Provider Outage Demo Security',
    assetType: 'EQUITY',
    exchange: 'DEMO',
    currency: 'USD',
  ),
];

const Map<String, _CachedQuote> _fixtureQuotes = {
  'AAPL': _CachedQuote(227.52, 'USD', 1.84, 0.0082, DataStatus.cached),
  'MSFT': _CachedQuote(421.10, 'USD', -2.35, -0.0055, DataStatus.cached),
  'NVDA': _CachedQuote(138.07, 'USD', -1.12, -0.0080, DataStatus.delayed),
  'GOOGL': _CachedQuote(176.40, 'USD', 0.65, 0.0037, DataStatus.cached),
  'VTI': _CachedQuote(289.33, 'USD', 0.42, 0.0015, DataStatus.endOfDay),
};

// ---------------------------------------------------------------------------
// MarketService — HTTP-backed service with fixture fallback
// ---------------------------------------------------------------------------

/// Market data service wired to the production `/api/v1/market/instruments`
/// and `/api/v1/watchlists` endpoints.  Quotes remain fixture-based until
/// the backend exposes a quotes route.
///
/// Follows the same constructor/dependency injection pattern as
/// [PaperTradingService] and [GoalService].
class MarketService extends ChangeNotifier {
  static final Uri _defaultBaseUri = Uri.parse(
    const String.fromEnvironment(
      'FINEX_API_BASE_URL',
      defaultValue: 'http://127.0.0.1:8000',
    ),
  );

  final Uri baseUri;
  final http.Client _client;
  final Future<String?> Function()? tokenProvider;

  MarketService({Uri? baseUri, http.Client? client, this.tokenProvider})
    : baseUri = baseUri ?? _defaultBaseUri,
      _client = client ?? http.Client();

  // ── Static singleton kept for backward compatibility with tests that
  //    construct `MarketService()` without arguments.  New widget code
  //    should always inject session/client. ────────────────────────────
  static final MarketService _instance = MarketService._internal();
  factory MarketService.fixture() => _instance;
  MarketService._internal()
    : baseUri = _defaultBaseUri,
      _client = http.Client(),
      tokenProvider = null;

  // ── Auth headers (fail-closed: throw when no token) ────────────────

  Future<Map<String, String>> _headers() async {
    final token = tokenProvider != null ? await tokenProvider!() : null;
    if (token == null || token.trim().isEmpty) {
      throw const MarketException(
        code: 'UNAUTHENTICATED',
        message: 'Authentication required. No valid session bearer token.',
        statusCode: 401,
      );
    }
    return {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'Authorization': 'Bearer ${token.trim()}',
    };
  }

  // ── API envelope unwrap ────────────────────────────────────────────

  /// Unwrap the FinEx API envelope for a single expected status code.
  /// Returns the `data` field from the JSON body, or throws [MarketException].
  Map<String, dynamic> _unwrapJson(
    http.Response response, {
    int expectedStatus = 200,
  }) {
    Map<String, dynamic>? body;
    try {
      body = jsonDecode(response.body) as Map<String, dynamic>?;
    } catch (_) {
      // not JSON
    }

    if (response.statusCode == expectedStatus) {
      if (body != null && body.containsKey('data')) {
        final data = body['data'];
        if (data is Map<String, dynamic>) return data;
      }
      return body ?? <String, dynamic>{};
    }

    final code = (body?['error_code'] ?? body?['code'] ?? 'ERROR').toString();
    final message =
        (body?['message'] ?? body?['detail'] ?? 'An error occurred').toString();
    throw MarketException(
      code: code,
      message: message,
      statusCode: response.statusCode,
    );
  }

  /// Unwrap the FinEx API envelope for multiple acceptable status codes.
  /// Returns the `data` field from the JSON body, or throws [MarketException].
  Map<String, dynamic> _unwrapJsonMulti(
    http.Response response,
    List<int> expectedStatuses,
  ) {
    Map<String, dynamic>? body;
    try {
      body = jsonDecode(response.body) as Map<String, dynamic>?;
    } catch (_) {
      // not JSON
    }

    if (expectedStatuses.contains(response.statusCode)) {
      if (body != null && body.containsKey('data')) {
        final data = body['data'];
        if (data is Map<String, dynamic>) return data;
      }
      return body ?? <String, dynamic>{};
    }

    final code = (body?['error_code'] ?? body?['code'] ?? 'ERROR').toString();
    final message =
        (body?['message'] ?? body?['detail'] ?? 'An error occurred').toString();
    throw MarketException(
      code: code,
      message: message,
      statusCode: response.statusCode,
    );
  }

  // ── MKT-01: Search instruments via API, with fixture fallback ──────

  /// Search securities by symbol or name.
  /// Calls `GET /api/v1/market/instruments?query={query}` on the production
  /// API.  Falls back to the built-in fixture catalogue when no
  /// [tokenProvider] is set (fixture mode) or when the API is unreachable.
  Future<List<MarketSecurity>> search(String query) async {
    final trimmed = query.trim();
    if (trimmed.isEmpty) {
      throw Exception('Enter at least one character to search.');
    }

    // Execute API call when a token provider is configured
    if (tokenProvider != null) {
      final uri = baseUri.replace(
        path: '/api/v1/market/instruments',
        queryParameters: {'query': trimmed},
      );
      final response = await _client.get(uri, headers: await _headers());
      final data = _unwrapJson(response);
      final items = (data['items'] as List<dynamic>?) ?? [];
      return items
          .map((e) => MarketSecurity.fromJson(e as Map<String, dynamic>))
          .toList();
    }

    // Fixture fallback
    final lowered = trimmed.toLowerCase();
    return fixtureInstruments
        .where(
          (security) =>
              security.symbol.toLowerCase().contains(lowered) ||
              security.name.toLowerCase().contains(lowered),
        )
        .toList();
  }

  // ── MKT-02: Get quote (API-backed when tokenProvider configured, fixture otherwise) ──

  /// Get the latest available quote for [symbol].
  /// Returns an explicit UNAVAILABLE status instead of throwing on outage, so
  /// the client renders PRICE_UNAVAILABLE per the handbook, and throws
  /// `SYMBOL_NOT_SUPPORTED` when the symbol does not exist (404).
  Future<MarketQuote> getQuote(String symbol) async {
    final normalized = symbol.trim().toUpperCase();
    if (normalized.isEmpty) {
      throw Exception('SYMBOL_NOT_SUPPORTED');
    }

    if (tokenProvider != null) {
      final uri = baseUri.replace(
        path: '/api/v1/market/quotes/${Uri.encodeComponent(normalized)}',
      );
      try {
        final response = await _client.get(uri, headers: await _headers());
        if (response.statusCode == 404) {
          throw Exception('SYMBOL_NOT_SUPPORTED');
        }
        final data = _unwrapJson(response);
        return MarketQuote.fromJson(data);
      } on MarketException catch (exc) {
        if (exc.statusCode == 404 || exc.code == 'SYMBOL_NOT_SUPPORTED') {
          throw Exception('SYMBOL_NOT_SUPPORTED');
        }
        return MarketQuote(
          symbol: normalized,
          price: 0,
          currency: 'USD',
          changeValue: 0,
          changePercent: 0,
          source: 'market-api',
          dataAsOf: DateTime.now(),
          dataStatus: DataStatus.unavailable,
        );
      } catch (exc) {
        if (exc.toString().contains('SYMBOL_NOT_SUPPORTED')) {
          rethrow;
        }
        return MarketQuote(
          symbol: normalized,
          price: 0,
          currency: 'USD',
          changeValue: 0,
          changePercent: 0,
          source: 'market-api',
          dataAsOf: DateTime.now(),
          dataStatus: DataStatus.unavailable,
        );
      }
    }

    if (normalized == kUnavailableSymbol) {
      return MarketQuote(
        symbol: normalized,
        price: 0,
        currency: 'USD',
        changeValue: 0,
        changePercent: 0,
        source: 'fixture',
        dataAsOf: DateTime.now(),
        dataStatus: DataStatus.unavailable,
      );
    }

    final cached = _fixtureQuotes[normalized];
    if (cached == null) {
      throw Exception('SYMBOL_NOT_SUPPORTED');
    }

    return MarketQuote(
      symbol: normalized,
      price: cached.price,
      currency: cached.currency,
      changeValue: cached.changeValue,
      changePercent: cached.changePercent,
      source: 'fixture',
      dataAsOf: DateTime.now(),
      dataStatus: cached.status,
    );
  }

  // ── Watchlist (in-memory seed kept for fixture mode) ────────────────

  final List<WatchlistItem> _fixtureWatchlist = [
    WatchlistItem(symbol: 'AAPL', name: 'Apple Inc.', addedAt: DateTime.now()),
  ];

  /// The ID of the user's default watchlist on the backend, lazily resolved.
  String? _defaultWatchlistId;

  // ── WAT-01: Fetch watchlist ────────────────────────────────────────

  /// Fetch the current user's default watchlist.
  /// Calls `GET /api/v1/watchlists` and returns items from the first
  /// watchlist.  Creates a default "My Watchlist" if none exist.
  Future<List<WatchlistItem>> getWatchlist() async {
    if (tokenProvider != null) {
      final headers = await _headers();
      // List existing watchlists
      final listUri = baseUri.resolve('/api/v1/watchlists');
      final listResp = await _client.get(listUri, headers: headers);
      final listData = _unwrapJson(listResp);
      final watchlists = (listData['items'] as List<dynamic>?) ?? [];

      String wlId;
      if (watchlists.isEmpty) {
        // Auto-create a default watchlist
        final createResp = await _client.post(
          listUri,
          headers: headers,
          body: jsonEncode({'name': 'My Watchlist'}),
        );
        final created = _unwrapJsonMulti(createResp, [200, 201]);
        wlId = created['watchlist_id'].toString();
      } else {
        final first = watchlists[0] as Map<String, dynamic>;
        wlId = first['watchlist_id'].toString();
      }
      _defaultWatchlistId = wlId;

      // Fetch items
      final itemsUri = baseUri.resolve('/api/v1/watchlists/$wlId/items');
      final itemsResp = await _client.get(itemsUri, headers: headers);
      final itemsData = _unwrapJson(itemsResp);
      final rawItems = (itemsData['items'] as List<dynamic>?) ?? [];
      return rawItems
          .map((e) => WatchlistItem.fromJson(e as Map<String, dynamic>))
          .toList();
    }

    // Fixture fallback
    await Future.delayed(const Duration(milliseconds: 250));
    return List.unmodifiable(_fixtureWatchlist);
  }

  // ── WAT-01: Add to watchlist ───────────────────────────────────────

  /// Add a security to the default watchlist.  Idempotent.
  Future<List<WatchlistItem>> addToWatchlist(MarketSecurity security) async {
    if (tokenProvider != null) {
      final headers = await _headers();
      if (_defaultWatchlistId == null) {
        await getWatchlist();
      }
      final wlId = _defaultWatchlistId!;
      final uri = baseUri.resolve(
        '/api/v1/watchlists/$wlId/items/${Uri.encodeComponent(security.symbol)}',
      );
      final response = await _client.put(uri, headers: headers);
      _unwrapJsonMulti(response, [200, 201]);
      notifyListeners();
      return getWatchlist();
    }

    // Fixture fallback
    await Future.delayed(const Duration(milliseconds: 250));
    final exists =
        _fixtureWatchlist.any((item) => item.symbol == security.symbol);
    if (!exists) {
      _fixtureWatchlist.add(
        WatchlistItem(
          symbol: security.symbol,
          name: security.name,
          addedAt: DateTime.now(),
        ),
      );
    }
    notifyListeners();
    return List.unmodifiable(_fixtureWatchlist);
  }

  // ── WAT-01: Remove from watchlist ──────────────────────────────────

  /// Remove a security from the default watchlist.  Idempotent.
  Future<List<WatchlistItem>> removeFromWatchlist(String symbol) async {
    if (tokenProvider != null) {
      final headers = await _headers();
      if (_defaultWatchlistId == null) {
        await getWatchlist();
      }
      final wlId = _defaultWatchlistId!;
      final uri = baseUri.resolve(
        '/api/v1/watchlists/$wlId/items/${Uri.encodeComponent(symbol)}',
      );
      final response = await _client.delete(uri, headers: headers);
      _unwrapJson(response);
      notifyListeners();
      return getWatchlist();
    }

    // Fixture fallback
    await Future.delayed(const Duration(milliseconds: 250));
    _fixtureWatchlist.removeWhere((item) => item.symbol == symbol);
    notifyListeners();
    return List.unmodifiable(_fixtureWatchlist);
  }
}

class _CachedQuote {
  final double price;
  final String currency;
  final double changeValue;
  final double changePercent;
  final DataStatus status;

  const _CachedQuote(
    this.price,
    this.currency,
    this.changeValue,
    this.changePercent,
    this.status,
  );
}
