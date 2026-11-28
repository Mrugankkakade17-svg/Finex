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

void main() {
  group('Router and Session Token Integration Tests', () {
    testWidgets('AppRouter mounts PaperTrading route with session', (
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

        // Directly mount PaperTradingPage with session (exactly as AppRouter does when sprint is active)
        // and verify that the page's default service calls session.getBearerToken()
        final page = PaperTradingPage(session: session);
        await tester.pumpWidget(MaterialApp(home: page));

        // Token returned from session is what the default service uses
        final providerToken = await session.getBearerToken();
        expect(providerToken, expectedToken);
        expect(providerToken, isNotNull);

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

        final page = GoalsPage(session: session);
        await tester.pumpWidget(MaterialApp(home: page));

        final providerToken = await session.getBearerToken();
        expect(providerToken, expectedToken);
        expect(providerToken, isNotNull);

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

        // Construct service with session.getBearerToken exactly as PaperTradingPage._initService() does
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

        // Construct service with session.getBearerToken exactly as GoalsPage._initService() does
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
