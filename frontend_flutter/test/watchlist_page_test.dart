import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:frontend_flutter/core/local_application/local_session.dart';
import 'package:frontend_flutter/core/theme/app_theme.dart';
import 'package:frontend_flutter/features/market/presentation/watchlist_page.dart';
import 'package:frontend_flutter/features/market/services/market_service.dart';

import 'support/local_application_fake.dart';

// Fixture service futures resolve after 250ms; pump comfortably past that
// without using pumpAndSettle, which never completes while an
// indeterminate CircularProgressIndicator is on screen.
const _mockLatency = Duration(milliseconds: 400);

void main() {
  testWidgets('shows a loading state before the watchlist resolves',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const WatchlistPage()),
    );

    expect(find.byKey(const Key('watchlist-loading')), findsOneWidget);

    // Let the pending fixture-service timer resolve before the test ends.
    await tester.pump(_mockLatency);
  });

  testWidgets('renders the seeded watchlist item once loaded',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const WatchlistPage()),
    );

    await tester.pump(_mockLatency);

    expect(find.text('AAPL'), findsOneWidget);
  });

  testWidgets('removes an item from the watchlist when the remove control is used',
      (WidgetTester tester) async {
    // Ensure fixture watchlist starts with exactly the AAPL seed for this test.
    await tester.runAsync(() async {
      final service = MarketService.fixture();
      final current = await service.getWatchlist();
      for (final item in current) {
        if (item.symbol != 'AAPL') {
          await service.removeFromWatchlist(item.symbol);
        }
      }
    });

    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const WatchlistPage()),
    );
    await tester.pump(_mockLatency);

    await tester.tap(find.byIcon(Icons.delete_outline).first);
    await tester.pump(_mockLatency);

    expect(find.byKey(const Key('watchlist-empty')), findsOneWidget);
  });

  testWidgets('loads and removes items via production API when session is given',
      (WidgetTester tester) async {
    final fakeApi = FakeLocalApi();
    final session = LocalSession(api: fakeApi);
    await session.signIn('learner-a');

    final items = <Map<String, dynamic>>[
      {'instrument_id': 'RELIANCE', 'added_at': '2026-01-01T00:00:00Z'},
    ];

    final mockClient = MockClient((request) async {
      if (request.method == 'GET' && request.url.path == '/api/v1/watchlists') {
        return http.Response(
          jsonEncode({
            'status': 'success',
            'data': {
              'items': [
                {'watchlist_id': 'wl-1', 'name': 'Default', 'item_count': items.length},
              ],
              'count': 1,
            },
          }),
          200,
        );
      }
      if (request.method == 'GET' &&
          request.url.path == '/api/v1/watchlists/wl-1/items') {
        return http.Response(
          jsonEncode({
            'status': 'success',
            'data': {'items': items, 'count': items.length},
          }),
          200,
        );
      }
      if (request.method == 'DELETE' &&
          request.url.path == '/api/v1/watchlists/wl-1/items/RELIANCE') {
        items.clear();
        return http.Response(
          jsonEncode({
            'status': 'success',
            'data': {
              'watchlist_id': 'wl-1',
              'instrument_id': 'RELIANCE',
              'removed': true,
            },
          }),
          200,
        );
      }
      return http.Response('Not found', 404);
    });

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme,
        home: WatchlistPage(session: session, client: mockClient),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('RELIANCE'), findsAtLeastNWidgets(1));

    await tester.tap(find.byIcon(Icons.delete_outline).first);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('watchlist-empty')), findsOneWidget);

    session.dispose();
  });

  testWidgets('renders error state when watchlist API fails',
      (WidgetTester tester) async {
    final fakeApi = FakeLocalApi();
    final session = LocalSession(api: fakeApi);
    await session.signIn('learner-a');

    final mockClient = MockClient((_) async {
      return http.Response(
        jsonEncode({'error_code': 'FORBIDDEN', 'message': 'Denied'}),
        403,
      );
    });

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme,
        home: WatchlistPage(session: session, client: mockClient),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('watchlist-error')), findsOneWidget);

    session.dispose();
  });
}
