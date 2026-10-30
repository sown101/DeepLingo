import 'dart:convert';

import 'package:deeplingo_app/app/app.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:deeplingo_app/features/auth/data/session_auth_repository.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_repository.dart';
import 'package:deeplingo_app/features/library/data/api_library_repository.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/data/api_onboarding_repository.dart';
import 'package:deeplingo_app/features/progress/data/api_learning_progress_repository.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import 'package:deeplingo_app/features/plan/domain/plan_models.dart';

import 'quick_review_fixture.dart';

class _UnusedReview extends Fake implements ReviewRepository {}

class _UnusedLearning extends Fake implements LearningSessionRepository {}

class AppLocaleFixture extends QuickReviewFixture {
  @override
  Future<void> pump(WidgetTester tester, {double textScale = 1}) async {
    cache = ReadCache(session);
    api = ApiClient(
      baseUrl: 'https://fixture.invalid/api/v1/v3',
      session: session,
      httpClient: MockClient(respond),
      onWrite: cache.markAllStale,
    );
    final repo = ApiOnboardingRepository(api);
    onboarding = OnboardingBloc(repository: repo, session: session);
    router = buildRouter(session, onboarding);
    await tester.pumpWidget(
      Provider<PendingAttemptStorage>.value(
        value: storage,
        child: MediaQuery(
          data: MediaQueryData.fromView(tester.view)
              .copyWith(textScaler: TextScaler.linear(textScale)),
          child: DeepLingoV2App(
            router: router,
            session: session,
            readCache: cache,
            api: api,
            authRepository: SessionAuthRepository(session),
            onboardingRepository: repo,
            onboardingBloc: onboarding,
            libraryRepository: ApiLibraryRepository(api, cache: cache),
            reviewRepository: _UnusedReview(),
            learningSessionRepository: _UnusedLearning(),
            learningProgressRepository: ApiLearningProgressRepository(api),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    router.go('${AppRoutes.review}?mode=$mode');
    await tester.pumpAndSettle();
  }

  final dismissed = <String>{};

  Map<String, Object?> suggestion(int n, String kind, String reason) => {
    'id': reviewId(n),
    'kind': kind,
    'status': dismissed.contains(reviewId(n)) ? 'dismissed' : 'open',
    'minutes': 3,
    'reason': reason,
    if (kind == 'review') 'item_count': 2,
    if (kind == 'video_practice') ...{
      'library_item_id': '11111111-1111-1111-1111-111111111111',
      'video_title': 'A cup of tea',
    },
    if (kind == 'conversation') 'companion_entry': 'home',
  };

  Map<String, Object?> history(String language, int n) => {
    'session_id': reviewId(n),
    'language_code': language,
    'library_item_id': null,
    'occurred_at': '2026-10-29T12:00:00Z',
    'status': 'completed',
    'targets': [
      {'concept_id': reviewId(20), 'text': language == 'zh' ? '茶' : 'tea'},
    ],
    'events': [
      {
        'concept_id': reviewId(20),
        'text': language == 'zh' ? '茶' : 'tea',
        'kind': 'framed_use',
      },
    ],
  };

  @override
  Future<http.Response> respond(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    calls.add(request);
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
          'support_language': support,
          'is_complete': true,
        };
      case '/learner/me/plan':
        value = {
          'plan_id': reviewId(100),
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
              'concept_id': reviewId(20),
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
          calls.removeLast();
          return super.respond(request);
        }
    }
    return http.Response.bytes(
      utf8.encode(jsonEncode(value)),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}
