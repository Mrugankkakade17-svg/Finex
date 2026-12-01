import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:frontend_flutter/core/local_application/local_session.dart';
import 'package:frontend_flutter/features/market/presentation/market_page.dart';
import 'package:frontend_flutter/features/market/presentation/watchlist_page.dart';

import 'support/local_application_fake.dart';

void main() {
  group('Market & Watchlist Session Auth Integration Tests', () {
    testWidgets(
      'MarketPage default service executes requests carrying injected session token',
      (tester) async {
        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);
        expect(expectedToken, isNotEmpty);

        final capturedAuthHeaders = <String?>[];
        final mockClient = MockClient((request) async {
          capturedAuthHeaders.add(request.headers['Authorization']);
          if (request.url.path == '/api/v1/watchlists') {
            return http.Response(
              jsonEncode({
                'status': 'success',
                'data': {
                  'items': [
                    {'watchlist_id': 'wl-1', 'name': 'Default', 'item_count': 0},
                  ],
                  'count': 1,
                },
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/watchlists/wl-1/items') {
            return http.Response(
              jsonEncode({
                'status': 'success',
                'data': {'items': [], 'count': 0},
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/market/instruments') {
            return http.Response(
              jsonEncode({
                'status': 'success',
                'data': {
                  'items': [
                    {
                      'symbol': 'AAPL',
                      'name': 'Apple Inc.',
                      'exchange': 'NASDAQ',
                      'asset_class': 'EQUITY',
                      'currency': 'USD',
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

        await tester.pumpWidget(
          MaterialApp(
            home: MarketPage(session: session, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        await tester.enterText(find.byType(TextField), 'AAPL');
        await tester.tap(find.widgetWithText(FilledButton, 'Search'));
        await tester.pumpAndSettle();

        expect(capturedAuthHeaders, isNotEmpty);
        expect(
          capturedAuthHeaders.every((h) => h == 'Bearer $expectedToken'),
          isTrue,
        );
        expect(find.byKey(const Key('market-result-AAPL')), findsOneWidget);

        session.dispose();
      },
    );

    testWidgets(
      'WatchlistPage default service executes requests carrying injected session token',
      (tester) async {
        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-b');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);

        final capturedAuthHeaders = <String?>[];
        final mockClient = MockClient((request) async {
          capturedAuthHeaders.add(request.headers['Authorization']);
          if (request.url.path == '/api/v1/watchlists') {
            return http.Response(
              jsonEncode({
                'status': 'success',
                'data': {
                  'items': [
                    {'watchlist_id': 'wl-b', 'name': 'Default', 'item_count': 1},
                  ],
                  'count': 1,
                },
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/watchlists/wl-b/items') {
            return http.Response(
              jsonEncode({
                'status': 'success',
                'data': {
                  'items': [
                    {'instrument_id': 'TCS', 'added_at': '2026-01-01T00:00:00Z'},
                  ],
                  'count': 1,
                },
              }),
              200,
            );
          }
          return http.Response('Not found', 404);
        });

        await tester.pumpWidget(
          MaterialApp(
            home: WatchlistPage(session: session, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        expect(capturedAuthHeaders, isNotEmpty);
        expect(
          capturedAuthHeaders.every((h) => h == 'Bearer $expectedToken'),
          isTrue,
        );
        expect(find.text('TCS'), findsAtLeastNWidgets(1));

        session.dispose();
      },
    );

    testWidgets(
      'WatchlistPage fails closed without sending HTTP when session is unauthenticated',
      (tester) async {
        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi); // not signed in

        var httpCalled = false;
        final mockClient = MockClient((_) async {
          httpCalled = true;
          return http.Response('Should not be called', 500);
        });

        await tester.pumpWidget(
          MaterialApp(
            home: WatchlistPage(session: session, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        expect(httpCalled, isFalse);
        expect(find.byKey(const Key('watchlist-error')), findsOneWidget);

        session.dispose();
      },
    );
  });
}
