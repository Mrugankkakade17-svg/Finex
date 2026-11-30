import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:frontend_flutter/core/local_application/local_session.dart';
import 'package:frontend_flutter/core/theme/app_theme.dart';
import 'package:frontend_flutter/features/market/presentation/market_page.dart';

import 'support/local_application_fake.dart';

// Fixture service futures resolve after 250ms; pump comfortably past
// that without using pumpAndSettle, which never completes while an
// indeterminate CircularProgressIndicator is on screen.
const _mockLatency = Duration(milliseconds: 400);

void main() {
  testWidgets('shows a validation error when searching with an empty query',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const MarketPage()),
    );

    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pump();

    expect(
      find.text('Enter a symbol or company name to search.'),
      findsOneWidget,
    );

    // Let the initial fixture watchlist fetch timer resolve before teardown.
    await tester.pump(_mockLatency);
  });

  testWidgets('shows an empty state when no securities match',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const MarketPage()),
    );

    await tester.enterText(find.byType(TextField), 'ZZZUNKNOWN');
    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pump(_mockLatency);

    expect(find.text('No matches'), findsOneWidget);
  });

  testWidgets('loads a quote with freshness info after selecting a result',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const MarketPage()),
    );

    await tester.enterText(find.byType(TextField), 'AAPL');
    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pump(_mockLatency);

    await tester.tap(find.byKey(const Key('market-result-AAPL')));
    await tester.pump(_mockLatency);

    expect(find.byKey(const Key('quote-freshness')), findsOneWidget);
  });

  testWidgets('shows a price-unavailable state for the provider-outage symbol',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.darkTheme, home: const MarketPage()),
    );

    await tester.enterText(find.byType(TextField), 'DOWN');
    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pump(_mockLatency);

    await tester.tap(find.byKey(const Key('market-result-DOWN')));
    await tester.pump(_mockLatency);

    expect(find.byKey(const Key('quote-unavailable')), findsOneWidget);
  });

  testWidgets('searches instruments via production API when session is provided',
      (WidgetTester tester) async {
    final fakeApi = FakeLocalApi();
    final session = LocalSession(api: fakeApi);
    await session.signIn('learner-a');

    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/v1/watchlists') {
        return http.Response(
          jsonEncode({
            'status': 'success',
            'data': {
              'items': [
                {'watchlist_id': 'wl-1', 'name': 'My Watchlist', 'item_count': 0},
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
                  'symbol': 'MSFT',
                  'name': 'Microsoft Corporation',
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
        theme: AppTheme.darkTheme,
        home: MarketPage(session: session, client: mockClient),
      ),
    );
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'MSFT');
    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('market-result-MSFT')), findsOneWidget);
    expect(find.text('Microsoft Corporation'), findsOneWidget);

    session.dispose();
  });

  testWidgets('shows search error banner when API search fails',
      (WidgetTester tester) async {
    final fakeApi = FakeLocalApi();
    final session = LocalSession(api: fakeApi);
    await session.signIn('learner-a');

    final mockClient = MockClient((request) async {
      if (request.url.path.startsWith('/api/v1/watchlists')) {
        return http.Response(
          jsonEncode({
            'status': 'success',
            'data': {'items': [], 'count': 0},
          }),
          200,
        );
      }
      return http.Response(
        jsonEncode({'error_code': 'INTERNAL_ERROR', 'message': 'Server error'}),
        500,
      );
    });

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme,
        home: MarketPage(session: session, client: mockClient),
      ),
    );
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'AAPL');
    await tester.tap(find.widgetWithText(FilledButton, 'Search'));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('market-search-error')), findsOneWidget);

    session.dispose();
  });
}
