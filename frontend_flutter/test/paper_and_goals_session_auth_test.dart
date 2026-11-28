import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:frontend_flutter/core/local_application/local_app_widgets.dart';
import 'package:frontend_flutter/core/local_application/local_session.dart';
import 'package:frontend_flutter/core/router/app_router.dart';
import 'package:frontend_flutter/features/goals/presentation/goals_page.dart';
import 'package:frontend_flutter/features/goals/services/goal_service.dart';
import 'package:frontend_flutter/features/paper_trading/presentation/paper_trading_page.dart';
import 'package:frontend_flutter/features/paper_trading/services/paper_trading_service.dart';

import 'support/local_application_fake.dart';

/// Subclass of [FakeLocalApi] whose runtimeType is distinct from 'FakeLocalApi',
/// allowing [LocalSession.isPendingSprint(4)] to return false and route to
/// live [PaperTradingPage] and [GoalsPage] widgets via [AppRouter].
class SprintActiveFakeApi extends FakeLocalApi {}

void main() {
  group('Router and Session Token Integration Tests', () {
    testWidgets('AppRouter mounts pending page when sprint 4 is pending', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(1000, 1600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      final fakeApi = FakeLocalApi();
      fakeApi.states['learner-a'] = completedTestState();
      final session = LocalSession(api: fakeApi);
      await session.signIn('learner-a');
      final token = await session.getBearerToken();
      expect(token, isNotNull);
      expect(session.canAccessFeatures, true);

      // Verify that FakeLocalApi reports pending for sprint 4 initially
      expect(session.isPendingSprint(4), true);

      final router = AppRouter.create(
        session,
        initialLocation: '/paper-trading',
      );
      await tester.pumpWidget(MaterialApp.router(routerConfig: router));
      await tester.pumpAndSettle();

      // With FakeLocalApi, LocalPendingPage is mounted
      expect(find.byType(LocalPendingPage), findsOneWidget);
      expect(find.text('Simulated paper ledger'), findsOneWidget);

      session.dispose();
    });

    testWidgets(
      'PaperTradingPage default service executes requests carrying injected session token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);
        expect(expectedToken, isNotEmpty);

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({
              'status': 'success',
              'message': 'OK',
              'data': {
                'account_id': 'acc-page-default',
                'currency': 'USD',
                'cash_balance': '5000.00',
                'portfolio_value': '0.00',
                'total_equity': '5000.00',
                'positions': [],
                'recent_orders': [],
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        // Mount PaperTradingPage with session and mock HTTP client,
        // WITHOUT providing a service. The page's _initService() must instantiate
        // the default PaperTradingService wired with widget.session?.getBearerToken().
        await tester.pumpWidget(
          MaterialApp(
            home: PaperTradingPage(session: session, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        // Verify the outgoing HTTP request carried the exact injected session token
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));
        expect(capturedHeaders['Authorization'], isNot(contains('null')));
        // Verify page rendered loaded account data
        expect(find.text('Account Overview (USD)'), findsOneWidget);
        expect(find.text('\$5000.00'), findsWidgets);

        session.dispose();
      },
    );

    testWidgets(
      'GoalsPage default service executes requests carrying injected session token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);
        expect(expectedToken, isNotEmpty);

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({
              'status': 'success',
              'message': 'OK',
              'data': [
                {
                  'goal_id': 'g-page-default',
                  'title': 'Emergency Fund',
                  'target_amount': '10000.00',
                  'current_amount': '2500.00',
                  'horizon_years': 3,
                  'monthly_contribution': '250.00',
                  'expected_annual_return_pct': '5.0',
                  'projected_final_amount': '11000.00',
                  'shortfall_or_surplus': '1000.00',
                  'is_on_track': true,
                  'assumptions_statement': 'Deterministic compounding.',
                  'projections': [],
                },
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        // Mount GoalsPage with session and mock HTTP client,
        // WITHOUT providing a service. The page's _initService() must instantiate
        // the default GoalService wired with widget.session?.getBearerToken().
        await tester.pumpWidget(
          MaterialApp(
            home: GoalsPage(session: session, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        // Verify the outgoing HTTP request carried the exact injected session token
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));
        expect(capturedHeaders['Authorization'], isNot(contains('null')));
        // Verify page rendered the loaded goal
        expect(find.text('Emergency Fund'), findsOneWidget);

        session.dispose();
      },
    );

    testWidgets(
      'PaperTradingPage fails closed without dispatching HTTP when session has no token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        var requestCount = 0;
        final mockClient = MockClient((request) async {
          requestCount++;
          return http.Response('{}', 200);
        });

        // Mount PaperTradingPage with null session
        await tester.pumpWidget(
          MaterialApp(
            home: PaperTradingPage(session: null, client: mockClient),
          ),
        );
        await tester.pumpAndSettle();

        // Fail-closed: 0 HTTP requests dispatched
        expect(requestCount, 0);
        expect(find.textContaining('UNAUTHENTICATED'), findsOneWidget);
      },
    );

    testWidgets(
      'GoalsPage fails closed without dispatching HTTP when session has no token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        var requestCount = 0;
        final mockClient = MockClient((request) async {
          requestCount++;
          return http.Response('[]', 200);
        });

        // Mount GoalsPage with null session
        await tester.pumpWidget(
          MaterialApp(home: GoalsPage(session: null, client: mockClient)),
        );
        await tester.pumpAndSettle();

        // Fail-closed: 0 HTTP requests dispatched
        expect(requestCount, 0);
        expect(find.textContaining('UNAUTHENTICATED'), findsOneWidget);
      },
    );

    testWidgets(
      'AppRouter -> PaperTradingPage -> _initService() dispatches HTTP with session token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        final activeApi = SprintActiveFakeApi();
        activeApi.states['learner-a'] = completedTestState();
        final session = LocalSession(api: activeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);
        expect(session.isPendingSprint(4), false);

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({
              'status': 'success',
              'message': 'OK',
              'data': {
                'account_id': 'acc-router-flow',
                'currency': 'USD',
                'cash_balance': '5000.00',
                'portfolio_value': '0.00',
                'total_equity': '5000.00',
                'positions': [],
                'recent_orders': [],
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        final router = AppRouter.create(
          session,
          initialLocation: '/paper-trading',
          httpClient: mockClient,
        );
        await tester.pumpWidget(MaterialApp.router(routerConfig: router));
        await tester.pumpAndSettle();

        // Verify PaperTradingPage was mounted by AppRouter
        expect(find.byType(PaperTradingPage), findsOneWidget);
        // Verify that default service created by _initService() sent request with token
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));
        expect(find.text('Account Overview (USD)'), findsOneWidget);
        expect(find.text('\$5000.00'), findsWidgets);

        session.dispose();
      },
    );

    testWidgets(
      'AppRouter -> GoalsPage -> _initService() dispatches HTTP with session token',
      (tester) async {
        tester.view.physicalSize = const Size(1000, 1600);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);

        final activeApi = SprintActiveFakeApi();
        activeApi.states['learner-a'] = completedTestState();
        final session = LocalSession(api: activeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();
        expect(expectedToken, isNotNull);
        expect(session.isPendingSprint(4), false);

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({
              'status': 'success',
              'message': 'OK',
              'data': [
                {
                  'goal_id': 'g-router-flow',
                  'title': 'Down Payment',
                  'target_amount': '50000.00',
                  'current_amount': '12500.00',
                  'horizon_years': 5,
                  'monthly_contribution': '500.00',
                  'expected_annual_return_pct': '6.0',
                  'projected_final_amount': '55000.00',
                  'shortfall_or_surplus': '5000.00',
                  'is_on_track': true,
                  'assumptions_statement': 'Deterministic compounding.',
                  'projections': [],
                },
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        final router = AppRouter.create(
          session,
          initialLocation: '/goals',
          httpClient: mockClient,
        );
        await tester.pumpWidget(MaterialApp.router(routerConfig: router));
        await tester.pumpAndSettle();

        // Verify GoalsPage was mounted by AppRouter
        expect(find.byType(GoalsPage), findsOneWidget);
        // Verify that default service created by _initService() sent request with token
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));
        expect(find.text('Down Payment'), findsOneWidget);

        session.dispose();
      },
    );

    testWidgets(
      'Protected HTTP requests through PaperTradingService carry exact Authorization header',
      (tester) async {
        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({
              'status': 'success',
              'message': 'OK',
              'data': {
                'account_id': 'acc-test',
                'currency': 'USD',
                'cash_balance': '5000.00',
                'portfolio_value': '0.00',
                'total_equity': '5000.00',
                'positions': [],
                'recent_orders': [],
              },
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        final service = PaperTradingService(
          client: mockClient,
          tokenProvider: () async => session.getBearerToken(),
        );

        final account = await service.getAccount();
        expect(account.accountId, 'acc-test');
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));
        expect(capturedHeaders['Authorization'], isNot(contains('null')));

        session.dispose();
      },
    );

    testWidgets(
      'Protected HTTP requests through GoalService carry exact Authorization header',
      (tester) async {
        final fakeApi = FakeLocalApi();
        final session = LocalSession(api: fakeApi);
        await session.signIn('learner-a');
        final expectedToken = await session.getBearerToken();

        final capturedHeaders = <String, String>{};
        final mockClient = MockClient((request) async {
          capturedHeaders.addAll(request.headers);
          return http.Response(
            jsonEncode({'status': 'success', 'message': 'OK', 'data': []}),
            200,
            headers: {'content-type': 'application/json'},
          );
        });

        final service = GoalService(
          client: mockClient,
          tokenProvider: () async => session.getBearerToken(),
        );

        final goals = await service.getGoals();
        expect(goals, isEmpty);
        expect(capturedHeaders['Authorization'], 'Bearer $expectedToken');
        expect(capturedHeaders['Authorization'], startsWith('Bearer '));

        session.dispose();
      },
    );
  });
}
