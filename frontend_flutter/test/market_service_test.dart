import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:frontend_flutter/features/market/models/market_models.dart';
import 'package:frontend_flutter/features/market/services/market_service.dart';

void main() {
  group('MarketService (Fixture Mode)', () {
    test('search (MKT-01) returns matching securities for a symbol query',
        () async {
      final service = MarketService.fixture();
      final results = await service.search('AAPL');

      expect(results, isNotEmpty);
      expect(results.first.symbol, 'AAPL');
    });

    test('search (MKT-01) returns matching securities for a partial name query',
        () async {
      final service = MarketService.fixture();
      final results = await service.search('Microsoft');

      expect(results.any((r) => r.symbol == 'MSFT'), isTrue);
    });

    test('search (MKT-01) returns an empty list for an unmatched query',
        () async {
      final service = MarketService.fixture();
      final results = await service.search('ZZZUNKNOWN');

      expect(results, isEmpty);
    });

    test('search (MKT-01) rejects an empty query', () async {
      final service = MarketService.fixture();

      expect(() => service.search(''), throwsException);
    });

    test('getQuote (MKT-02) returns a canonical quote with source and freshness',
        () async {
      final service = MarketService.fixture();
      final quote = await service.getQuote('AAPL');

      expect(quote.symbol, 'AAPL');
      expect(quote.source, isNotEmpty);
      expect(quote.dataStatus, isNot(DataStatus.unavailable));
    });

    test('getQuote (MKT-02) rejects an unsupported symbol', () async {
      final service = MarketService.fixture();

      expect(() => service.getQuote('NOPE'), throwsException);
    });

    test(
        'getQuote (MKT-02) returns UNAVAILABLE status instead of throwing for the outage symbol',
        () async {
      final service = MarketService.fixture();
      final quote = await service.getQuote(kUnavailableSymbol);

      expect(quote.dataStatus, DataStatus.unavailable);
    });

    test('addToWatchlist (WAT-01) is idempotent on duplicate add', () async {
      final service = MarketService.fixture();
      const security = MarketSecurity(
        securityId: 'sec_googl',
        symbol: 'GOOGL',
        name: 'Alphabet Inc.',
        assetType: 'EQUITY',
        exchange: 'NASDAQ',
        currency: 'USD',
      );

      final first = await service.addToWatchlist(security);
      final second = await service.addToWatchlist(security);

      expect(
        second.where((item) => item.symbol == 'GOOGL').length,
        1,
      );
      expect(second.length, first.length);
    });

    test('removeFromWatchlist (WAT-01) is idempotent for an absent symbol',
        () async {
      final service = MarketService.fixture();
      final before = await service.getWatchlist();
      final after = await service.removeFromWatchlist('NOTINLIST');

      expect(after.length, before.length);
    });
  });

  group('MarketService (Production HTTP API)', () {
    test('fails closed with UNAUTHENTICATED when tokenProvider returns null',
        () async {
      final mockClient = MockClient((_) async {
        fail('HTTP request must not be sent without a bearer token');
      });
      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => null,
      );

      await expectLater(
        service.search('AAPL'),
        throwsA(
          isA<MarketException>()
              .having((e) => e.code, 'code', 'UNAUTHENTICATED')
              .having((e) => e.statusCode, 'statusCode', 401),
        ),
      );
      await expectLater(
        service.getWatchlist(),
        throwsA(
          isA<MarketException>()
              .having((e) => e.code, 'code', 'UNAUTHENTICATED'),
        ),
      );
    });

    test('search calls GET /api/v1/market/instruments with bearer token',
        () async {
      late Uri capturedUri;
      late Map<String, String> capturedHeaders;

      final mockClient = MockClient((request) async {
        capturedUri = request.url;
        capturedHeaders = request.headers;
        return http.Response(
          jsonEncode({
            'status': 'success',
            'message': 'Instrument search completed',
            'data': {
              'items': [
                {
                  'symbol': 'RELIANCE',
                  'name': 'Reliance Industries Limited',
                  'exchange': 'NSE',
                  'asset_class': 'EQUITY',
                  'currency': 'INR',
                },
              ],
              'count': 1,
            },
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      });

      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => 'test-jwt-token',
      );
      final results = await service.search('REL');

      expect(capturedUri.path, '/api/v1/market/instruments');
      expect(capturedUri.queryParameters['query'], 'REL');
      expect(capturedHeaders['Authorization'], 'Bearer test-jwt-token');
      expect(results, hasLength(1));
      expect(results.first.symbol, 'RELIANCE');
      expect(results.first.exchange, 'NSE');
      expect(results.first.currency, 'INR');
    });

    test('getQuote (MKT-02 API mode) calls /api/v1/market/quotes/{symbol} and handles 404',
        () async {
      final mockClient = MockClient((request) async {
        expect(request.headers['Authorization'], 'Bearer test-jwt-token');
        if (request.url.path == '/api/v1/market/quotes/AAPL') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {
                'symbol': 'AAPL',
                'price': 227.16,
                'currency': 'USD',
                'change': 1.5,
                'change_pct': 0.75,
                'source': 'yfinance',
                'as_of': '2026-11-26T17:00:00Z',
                'fetched_at': '2026-11-26T17:01:00Z',
                'freshness': 'DELAYED',
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response(
          jsonEncode({'error_code': 'SYMBOL_NOT_SUPPORTED', 'message': 'Not supported'}),
          404,
          headers: {'content-type': 'application/json'},
        );
      });

      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => 'test-jwt-token',
      );
      final quote = await service.getQuote('AAPL');
      expect(quote.symbol, 'AAPL');
      expect(quote.price, 227.16);
      expect(quote.dataStatus, DataStatus.delayed);

      await expectLater(
        () => service.getQuote('UNKNOWN'),
        throwsException,
      );
    });

    test(
        'getWatchlist auto-creates default watchlist when empty and fetches items',
        () async {
      final calls = <String>[];
      final mockClient = MockClient((request) async {
        calls.add('${request.method} ${request.url.path}');
        expect(request.headers['Authorization'], 'Bearer user-token');

        if (request.method == 'GET' && request.url.path == '/api/v1/watchlists') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {'items': [], 'count': 0},
            }),
            200,
          );
        }
        if (request.method == 'POST' && request.url.path == '/api/v1/watchlists') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {
                'watchlist_id': 'wl-1',
                'name': 'My Watchlist',
                'created_at': '2026-01-01T00:00:00Z',
                'updated_at': '2026-01-01T00:00:00Z',
                'item_count': 0,
              },
            }),
            201,
          );
        }
        if (request.method == 'GET' &&
            request.url.path == '/api/v1/watchlists/wl-1/items') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {
                'items': [
                  {
                    'instrument_id': 'TCS',
                    'added_at': '2026-01-01T00:00:00Z',
                  },
                ],
                'count': 1,
              },
            }),
            200,
          );
        }
        return http.Response('Not found', 404);
      });

      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => 'user-token',
      );
      final items = await service.getWatchlist();

      expect(calls, [
        'GET /api/v1/watchlists',
        'POST /api/v1/watchlists',
        'GET /api/v1/watchlists/wl-1/items',
      ]);
      expect(items, hasLength(1));
      expect(items.first.symbol, 'TCS');
    });

    test('addToWatchlist and removeFromWatchlist call PUT and DELETE endpoints',
        () async {
      final calls = <String>[];
      final items = <Map<String, dynamic>>[
        {'instrument_id': 'AAPL', 'added_at': '2026-01-01T00:00:00Z'},
      ];

      final mockClient = MockClient((request) async {
        calls.add('${request.method} ${request.url.path}');
        if (request.method == 'GET' && request.url.path == '/api/v1/watchlists') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {
                'items': [
                  {'watchlist_id': 'wl-9', 'name': 'Default', 'item_count': items.length},
                ],
                'count': 1,
              },
            }),
            200,
          );
        }
        if (request.method == 'GET' &&
            request.url.path == '/api/v1/watchlists/wl-9/items') {
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {'items': items, 'count': items.length},
            }),
            200,
          );
        }
        if (request.method == 'PUT' &&
            request.url.path == '/api/v1/watchlists/wl-9/items/NVDA') {
          items.add({'instrument_id': 'NVDA', 'added_at': '2026-01-02T00:00:00Z'});
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {'instrument_id': 'NVDA', 'added_at': '2026-01-02T00:00:00Z'},
            }),
            200,
          );
        }
        if (request.method == 'DELETE' &&
            request.url.path == '/api/v1/watchlists/wl-9/items/AAPL') {
          items.removeWhere((it) => it['instrument_id'] == 'AAPL');
          return http.Response(
            jsonEncode({
              'status': 'success',
              'data': {'watchlist_id': 'wl-9', 'instrument_id': 'AAPL', 'removed': true},
            }),
            200,
          );
        }
        return http.Response('Not found', 404);
      });

      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => 'user-token',
      );

      const nvda = MarketSecurity(
        securityId: 'sec_nvda',
        symbol: 'NVDA',
        name: 'NVIDIA Corporation',
        assetType: 'EQUITY',
        exchange: 'NASDAQ',
        currency: 'USD',
      );

      final afterAdd = await service.addToWatchlist(nvda);
      expect(afterAdd.map((e) => e.symbol), containsAll(['AAPL', 'NVDA']));

      final afterRemove = await service.removeFromWatchlist('AAPL');
      expect(afterRemove.map((e) => e.symbol), ['NVDA']);
      expect(calls, contains('PUT /api/v1/watchlists/wl-9/items/NVDA'));
      expect(calls, contains('DELETE /api/v1/watchlists/wl-9/items/AAPL'));
    });

    test('propagates MarketException on 403 cross-user watchlist rejection',
        () async {
      final mockClient = MockClient((request) async {
        return http.Response(
          jsonEncode({
            'error_code': 'FORBIDDEN',
            'message': 'Access denied to watchlist',
          }),
          403,
        );
      });

      final service = MarketService(
        client: mockClient,
        tokenProvider: () async => 'other-user-token',
      );

      await expectLater(
        service.getWatchlist(),
        throwsA(
          isA<MarketException>()
              .having((e) => e.code, 'code', 'FORBIDDEN')
              .having((e) => e.statusCode, 'statusCode', 403),
        ),
      );
    });
  });

  group('MarketModels JSON parsing', () {
    test('parseDataStatus maps backend freshness strings', () {
      expect(parseDataStatus('LIVE'), DataStatus.live);
      expect(parseDataStatus('DELAYED'), DataStatus.delayed);
      expect(parseDataStatus('END_OF_DAY'), DataStatus.endOfDay);
      expect(parseDataStatus('CACHED'), DataStatus.cached);
      expect(parseDataStatus('STALE'), DataStatus.cached);
      expect(parseDataStatus('UNAVAILABLE'), DataStatus.unavailable);
      expect(parseDataStatus(null), DataStatus.unavailable);
    });

    test('MarketQuote.fromJson parses backend response shape', () {
      final quote = MarketQuote.fromJson({
        'symbol': 'aapl',
        'price': 225.5,
        'currency': 'USD',
        'change': 1.25,
        'change_pct': 0.0055,
        'source': 'yfinance',
        'as_of': '2026-01-15T14:30:00Z',
        'fetched_at': '2026-01-15T14:31:00Z',
        'freshness': 'DELAYED',
      });

      expect(quote.symbol, 'AAPL');
      expect(quote.price, 225.5);
      expect(quote.dataStatus, DataStatus.delayed);
      expect(quote.source, 'yfinance');
    });
  });
}
