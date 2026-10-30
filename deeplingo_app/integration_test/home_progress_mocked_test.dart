import 'dart:convert';

import 'package:deeplingo_app/app/app.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:deeplingo_app/features/auth/data/session_auth_repository.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_repository.dart';
import 'package:deeplingo_app/features/library/data/api_library_repository.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/data/api_onboarding_repository.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/progress/data/api_learning_progress_repository.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:integration_test/integration_test.dart';

const _video = '11111111-1111-1111-1111-111111111111';
String _id(int n) => '00000000-0000-0000-0000-${n.toString().padLeft(12, '0')}';

class _Session extends SessionManager {
  @override
  String? get accessToken => 'local-fixture';
  @override
  String? get principalId => _id(999);
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> restore() async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> signOut() async {}
  @override
  Future<void> invalidate() async {}
}

class _UnusedReview extends Fake implements ReviewRepository {}

class _UnusedLearning extends Fake implements LearningSessionRepository {}

/// All API requests terminate in memory. This smoke uses no Supabase or AI.
class _ApiFixture {
  final calls = <String>[];
  final dismissed = <String>{};

  Map<String, Object?> suggestion(int n, String kind, String reason) => {
    'id': _id(n),
    'kind': kind,
    'status': dismissed.contains(_id(n)) ? 'dismissed' : 'open',
    'minutes': 3,
    'reason': reason,
    if (kind == 'review') 'item_count': 2,
    if (kind == 'video_practice') ...{
      'library_item_id': _video,
      'video_title': 'A cup of tea',
    },
    if (kind == 'conversation') 'companion_entry': 'home',
  };

  Map<String, Object?> history(String language, int n) => {
    'session_id': _id(n),
    'language_code': language,
    'library_item_id': null,
    'occurred_at': '2026-10-29T12:00:00Z',
    'status': 'completed',
    'targets': [
      {'concept_id': _id(20), 'text': language == 'zh' ? '茶' : 'tea'},
    ],
    'events': [
      {
        'concept_id': _id(20),
        'text': language == 'zh' ? '茶' : 'tea',
        'kind': 'framed_use',
      },
    ],
  };

  Future<http.Response> respond(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    calls.add('${request.method} $path');
    Object? value;
    switch (path) {
      case '/languages':
        value = [
          for (final (code, name) in [
            ('en', 'English'),
            ('zh', 'Chinese'),
            ('vi', 'Vietnamese'),
          ])
            {
              'code': code,
              'name_en': name,
              'name_native': name,
              'script': 'fixture',
            },
        ];
      case '/learner/me/language-profile':
        value = {
          'learning_language': 'en',
          'support_language': 'vi',
          'is_complete': true,
        };
      case '/learner/me/plan':
        value = {
          'plan_id': _id(100),
          'day': localDay(),
          'language_code': 'en',
          'intro': 'Chào bạn! Hôm nay mình cùng luyện một chút nhé.',
          'items': [
            suggestion(1, 'review', 'Ôn những từ đã đến hạn.'),
            suggestion(2, 'video_practice', 'Tiếp tục video bạn đang xem.'),
            suggestion(3, 'conversation', 'Cùng nói về một chủ đề bạn thích.'),
          ],
        };
      case '/learner/me/activity-calendar':
        value = {
          'days': [
            for (var i = 0; i < 3; i++)
              {
                'date': localDay(DateTime.now().subtract(Duration(days: i))),
                'attempts': 1,
              },
          ],
          'active_days': 3,
          'current_streak_days': 3,
        };
      case '/learner/me/library/videos':
        value = <Object?>[];
      case '/learner/me/words':
        final language = request.url.queryParameters['language_code'];
        value = {
          'words': [
            {
              'concept_id': _id(20),
              'language_code': language,
              'text': language == 'zh' ? '茶' : 'tea',
              'gloss': 'trà',
              'saved': true,
              'status': 'active',
              'rung': language == 'zh' ? 4 : 3,
              'next_review_at': '2026-01-01T00:00:00Z',
            },
          ],
        };
      case '/learner/me/speaking-sessions':
        final language = request.url.queryParameters['language_code']!;
        final older = request.url.queryParameters['cursor'] != null;
        value = {
          'sessions': [history(language, older ? 31 : 30)],
          'next_cursor': older ? null : 'older_page',
        };
      default:
        if (request.method == 'POST' && path.endsWith('/dismiss')) {
          final id = path.split('/')[5];
          dismissed.add(id);
          value = suggestion(1, 'review', 'Ôn những từ đã đến hạn.');
        } else {
          throw StateError(
            'Unexpected mocked API route: ${request.method} $path',
          );
        }
    }
    return http.Response.bytes(
      utf8.encode(jsonEncode(value)),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

Future<void> _waitFor(
  WidgetTester tester,
  Finder finder, {
  String Function()? diagnostics,
}) async {
  final deadline = DateTime.now().add(const Duration(seconds: 30));
  while (finder.evaluate().isEmpty && DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 100));
    await Future<void>.delayed(const Duration(milliseconds: 50));
  }
  expect(finder, findsWidgets, reason: diagnostics?.call());
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Home and Progress run through real app wiring with mocked API only',
    (tester) async {
      final fixture = _ApiFixture();
      final session = _Session();
      final cache = ReadCache(session);
      final api = ApiClient(
        baseUrl: 'https://fixture.invalid/api/v1/v3',
        session: session,
        httpClient: MockClient(fixture.respond),
        onWrite: cache.markAllStale,
      );
      final onboarding = ApiOnboardingRepository(api);
      final bloc = OnboardingBloc(repository: onboarding, session: session);
      final router = buildRouter(session, bloc);
      await tester.pumpWidget(
        DeepLingoV2App(
          router: router,
          session: session,
          readCache: cache,
          api: api,
          authRepository: SessionAuthRepository(session),
          onboardingRepository: onboarding,
          onboardingBloc: bloc,
          libraryRepository: ApiLibraryRepository(api, cache: cache),
          reviewRepository: _UnusedReview(),
          learningSessionRepository: _UnusedLearning(),
          learningProgressRepository: ApiLearningProgressRepository(api),
        ),
      );
      await tester.pumpAndSettle();
      await _waitFor(
        tester,
        find.byKey(const Key('home-plan-intro')),
        diagnostics: () =>
            'Route: ${router.routeInformationProvider.value.uri}; '
            'Fixture calls: ${fixture.calls}; '
            'UI: ${tester.widgetList<Text>(find.byType(Text)).map((item) => item.data).take(12).toList()}',
      );
      expect(find.byKey(const Key('home-plan-intro')), findsOneWidget);
      expect(find.text('Bắt đầu'), findsNWidgets(3));
      expect(find.text('Chuỗi 3 ngày'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await binding.convertFlutterSurfaceToImage();
      await tester.pumpAndSettle();
      await binding.takeScreenshot('flutter-home-android');

      await tester.tap(find.byIcon(Icons.insights_outlined));
      await tester.pumpAndSettle();
      await _waitFor(tester, find.byKey(const Key('word-stage-3')));
      expect(
        router.routeInformationProvider.value.uri.path,
        '/learning-progress',
      );
      expect(find.text('Giai đoạn các từ của bạn'), findsOneWidget);
      expect(find.text('R3 · Dùng khi có gợi ý'), findsWidgets);
      expect(find.text('Skills from your practice'), findsNothing);
      expect(tester.takeException(), isNull);
      await binding.takeScreenshot('flutter-progress-android');

      final older = find.text('Tải các buổi cũ hơn');
      await tester.ensureVisible(older);
      await tester.tap(older);
      await tester.pumpAndSettle();
      expect(find.text('Tải các buổi cũ hơn'), findsNothing);
      expect(find.text('tea · Dùng có hỗ trợ'), findsNWidgets(2));
      expect(
        fixture.calls.where((call) => call.endsWith('/speaking-sessions')),
        hasLength(2),
      );
      expect(
        fixture.calls.any(
          (call) =>
              call.contains('skills') ||
              call.contains('mastery') ||
              call.contains('review-queue'),
        ),
        isFalse,
      );
      expect(tester.takeException(), isNull);

      await tester.pumpWidget(const SizedBox.shrink());
      router.dispose();
      await bloc.close();
      api.close();
      cache.dispose();
      session.dispose();
    },
  );
}
