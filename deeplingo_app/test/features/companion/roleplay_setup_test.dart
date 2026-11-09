import 'dart:convert';
import 'dart:async';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/companion/presentation/roleplay_screen.dart';
import 'package:deeplingo_app/features/companion/presentation/context_conversation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import '../../core/api_client_test.dart' show FakeSession;

class _Session extends FakeSession {
  String principal = 'a';
  @override
  String get principalId => principal;
  void switchUser() {
    principal = 'b';
    notifyListeners();
  }
}

void main() {
  testWidgets(
    'server scenarios and swapped goals are selected before any conversation starts',
    (tester) async {
      final calls = <http.Request>[];
      final session = FakeSession();
      final api = ApiClient(
        baseUrl: 'https://fixture.invalid/api/v1/v3',
        session: session,
        httpClient: MockClient((r) async {
          calls.add(r);
          if (r.url.path.endsWith('/scenarios')) {
            return http.Response(
              jsonEncode([
                {
                  'id': 'hotel',
                  'title': 'Hotel',
                  'context': 'A missing room',
                  'roles': ['Guest', 'Host'],
                  'goals': ['Find room', 'Help guest'],
                },
              ]),
              200,
            );
          }
          return http.Response('{}', 404);
        }),
      );
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<ApiClient>.value(value: api),
            ChangeNotifierProvider<SessionManager>.value(value: session),
          ],
          child: const MaterialApp(home: RoleplayScreen()),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Find room'), findsNothing);
      expect(find.text('Your goal: Find room'), findsOneWidget);
      await tester.tap(find.byType(DropdownButtonFormField<int>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Host').last);
      await tester.pumpAndSettle();
      expect(find.text('Your goal: Help guest'), findsOneWidget);
      expect(calls.where((r) => r.method != 'GET'), isEmpty);
      await tester.tap(find.byKey(const Key('roleplay-continue')));
      await tester.pumpAndSettle();
      final host = tester.widget<ContextConversation>(
        find.byType(ContextConversation),
      );
      expect(host.context.scenarioId, 'hotel');
      expect(host.context.swapRoles, isTrue);
      expect(calls.where((r) => r.method != 'GET'), isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      session.dispose();
    },
  );
  testWidgets(
    'late scenarios from the previous learner never replace the current setup',
    (tester) async {
      final session = _Session();
      final first = Completer<http.Response>();
      final api = ApiClient(
        baseUrl: 'https://fixture.invalid/api/v1/v3',
        session: session,
        httpClient: MockClient((r) async {
          if (session.principal == 'a') return first.future;
          return http.Response(
            jsonEncode([
              {
                'id': 'b',
                'title': 'Current situation',
                'context': 'Current context',
                'roles': ['B1', 'B2'],
                'goals': ['G1', 'G2'],
              },
            ]),
            200,
          );
        }),
      );
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<ApiClient>.value(value: api),
            ChangeNotifierProvider<SessionManager>.value(value: session),
          ],
          child: const MaterialApp(home: RoleplayScreen()),
        ),
      );
      await tester.pumpAndSettle();
      session.switchUser();
      await tester.pumpAndSettle();
      first.complete(
        http.Response(
          jsonEncode([
            {
              'id': 'a',
              'title': 'Old private situation',
              'context': 'Old context',
              'roles': ['A1', 'A2'],
              'goals': ['G1', 'G2'],
            },
          ]),
          200,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Current situation'), findsOneWidget);
      expect(find.text('Old private situation'), findsNothing);
      expect(find.byType(ContextConversation), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
      session.dispose();
    },
  );
}
