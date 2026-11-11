import 'package:deeplingo_app/design_system/theme/theme_preference.dart';
import 'package:deeplingo_app/features/privacy/data/account_settings_repository.dart';
import 'package:deeplingo_app/features/privacy/presentation/transcripts_card.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/api_client_test.dart' show FakeSession;

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:http/testing.dart';
import 'package:http/http.dart' as http;

const _transcript = '00000000-0000-0000-0000-000000000003';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'appearance restores the last selection across a new preference instance',
    () async {
      SharedPreferences.setMockInitialValues({});
      final first = ThemePreference();
      await first.load();
      expect(first.mode, ThemeMode.system);
      final dark = first.select(ThemeMode.dark);
      final light = first.select(ThemeMode.light);
      await Future.wait([dark, light]);
      first.dispose();
      final restarted = ThemePreference();
      await restarted.load();
      expect(restarted.mode, ThemeMode.light);
      restarted.dispose();
    },
  );

  testWidgets(
    'separate transcript consent and kept text can be managed independently',
    (tester) async {
      var kept = true;
      var granted = false;
      final writes = <(String, String)>[];
      final api = ApiClient(
        baseUrl: 'https://test.invalid',
        session: FakeSession(),
        httpClient: MockClient((request) async {
          final path = request.url.path;
          if (request.method != 'GET') writes.add((request.method, path));
          if (path.endsWith('/consent')) {
            if (request.method == 'PUT') {
              granted = request.body.contains('true');
            }
            return http.Response(
              granted
                  ? '{"status":"granted","active":false}'
                  : '{"status":"ask","active":false}',
              200,
            );
          }
          if (request.method == 'DELETE') {
            kept = false;
            return http.Response('', 204);
          }
          return http.Response(
            kept
                ? '''{"transcripts":[{
          "id":"$_transcript","occurred_at":"2026-11-11T01:30:00Z",
          "learner_text":"Synthetic kept turn","agent_text":null,"topic":null,
          "word_scores":[{"word":"test","accuracy":58,"error_type":"none"}],
          "grammar_errors":[]
        }],"next_before":null}'''
                : '{"transcripts":[],"next_before":null}',
            200,
          );
        }),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: TranscriptsCard(
                repository: AccountSettingsRepository(api),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byType(Switch));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'Transcripts are allowed but not kept while voice processing is off.',
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Kept transcripts'));
      await tester.pumpAndSettle();
      expect(find.text('Synthetic kept turn'), findsOneWidget);
      await tester.tap(find.text('Delete'));
      await tester.pumpAndSettle();
      expect(find.text('Synthetic kept turn'), findsNothing);
      expect(writes, [
        ('PUT', '/learner/me/agent/transcripts/consent'),
        ('DELETE', '/learner/me/agent/transcripts/$_transcript'),
      ]);
    },
  );
}
