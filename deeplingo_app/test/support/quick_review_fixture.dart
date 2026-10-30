import 'dart:async';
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
import 'package:deeplingo_app/features/progress/data/api_learning_progress_repository.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

String reviewId(int n) =>
    '00000000-0000-0000-0000-${n.toString().padLeft(12, '0')}';

class ReviewTestSession extends SessionManager {
  String? principal = reviewId(999);
  @override
  String? get principalId => principal;
  @override
  String? get accessToken => principal == null ? null : 'local-fixture';
  @override
  SessionStatus get status => principal == null
      ? SessionStatus.unauthenticated
      : SessionStatus.authenticated;
  void changePrincipal(String? value) {
    principal = value;
    notifyListeners();
  }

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
  Future<void> signOut() async => changePrincipal(null);
  @override
  Future<void> invalidate() async => changePrincipal(null);
}

class _UnusedReview extends Fake implements ReviewRepository {}

class _UnusedLearning extends Fake implements LearningSessionRepository {}

/// Every request terminates here, including unexpected routes (which fail).
class QuickReviewFixture {
  QuickReviewFixture({MemoryPendingAttemptStorage? storage})
    : storage = storage ?? MemoryPendingAttemptStorage();
  String language = 'en';
  String support = 'vi';
  String type = 'mcq';
  String mode = 'review';
  final calls = <http.Request>[];
  final MemoryPendingAttemptStorage storage;
  final session = ReviewTestSession();
  final skipped = <String>{reviewId(6)};
  final answers = <String, Map<String, dynamic>>{};
  int batch = 0;
  bool finished = false;
  bool exhausted = false;
  bool loseAnswer = false;
  bool failWords = false;
  bool failExamples = false;
  bool failLists = false;
  bool badNotebookLanguage = false;
  bool malformed = false;
  String? answerConflict;
  Completer<http.Response>? delayedAnswer;
  late ApiClient api;
  late ReadCache cache;
  late OnboardingBloc onboarding;
  late GoRouter router;

  http.Response response(Object? body, [int status = 200]) =>
      http.Response.bytes(
        utf8.encode(jsonEncode(body)),
        status,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
  Map<String, Object?> word(
    int n, {
    String? status,
    bool explicit = true,
    String? due,
    String? added,
  }) => {
    'concept_id': reviewId(n),
    'language_code': language,
    'text': n == 1 ? (language == 'zh' ? '茶' : 'tea') : 'word-$n',
    'gloss': n == 1 ? 'trà' : 'meaning-$n',
    'kind': 'word',
    'list': 'saved',
    'saved': true,
    'explicit': explicit,
    'status': status ?? 'active',
    'rung': 0,
    'next_review_at': due,
    'added_at': added ?? '2026-01-01T00:00:00Z',
  };
  Map<String, Object?> get notebook => {
    'id': reviewId(10),
    'name': 'Travel',
    'language_code': badNotebookLanguage ? 'zh' : language,
    'description': null,
    'word_count': 1,
    'waiting_count': 0,
    'words': [
      {'concept_id': reviewId(1), 'text': 'tea', 'status': 'active', 'rung': 0},
    ],
    'waiting': [],
  };
  Map<String, Object?> get activity => {
    'status': 'ready',
    'activity': {
      'session_activity_id': reviewId(100 + batch),
      'activity_type': type,
      'language_code': language,
      'execution': type == 'cloze'
          ? {'cloze_text': language == 'zh' ? '我喝______。' : 'I drink ______.'}
          : {
              'question': 'tea?',
              'options': ['trà', 'xe', 'nhà', 'Không nhớ'],
              'context': {'kind': 'example', 'source_kind': 'dictionary'},
            },
    },
  };
  Future<http.Response> respond(http.Request request) async {
    calls.add(request);
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    final query = request.url.queryParameters;
    switch (path) {
      case '/languages':
        return response([
          for (final code in ['en', 'vi', 'zh'])
            {
              'code': code,
              'name_en': code,
              'name_native': code,
              'script': 'fixture',
            },
        ]);
      case '/learner/me/language-profile':
        return response({
          'learning_language': language,
          'support_language': support,
          'is_complete': true,
        });
      case '/learner/me/plan':
        return response({
          'plan_id': reviewId(500),
          'day': query['day'],
          'language_code': language,
          'intro': 'Fixture greeting',
          'items': [],
        });
      case '/learner/me/activity-calendar':
        return response({
          'days': [],
          'active_days': 0,
          'current_streak_days': 0,
        });
      case '/learner/me/lists':
        return failLists ? response({}, 503) : response([notebook]);
      case '/learner/me/words':
        return failWords
            ? response({}, 503)
            : response({
                'words': [
                  word(1, due: '2020-01-01T00:00:00Z'),
                  word(2, added: '2026-01-02T00:00:00Z'),
                  word(3),
                  word(4, status: 'suspended'),
                  word(5, status: 'known'),
                  word(6),
                  word(7, explicit: false),
                  word(8, due: '2099-01-01T00:00:00Z'),
                  {...word(9), 'language_code': language == 'en' ? 'zh' : 'en'},
                  {...word(11), 'list': 'known'},
                  {...word(12), 'saved': false},
                ],
              });
      case '/learner/me/quick-review':
        return response({
          'language_code': language,
          'due_count': 1,
          'new_count': 2,
        });
      case '/learner/me/quick-review/skips':
        return response({
          'concept_ids': skipped.toList(),
          'words': [
            for (final id in skipped) {'concept_id': id, 'text': 'word-6'},
          ],
        });
      case '/learner/me/quick-review/sessions':
        type = query['question_type'] ?? 'mcq';
        if (exhausted) {
          return response({
            'detail': {'code': 'quick_review_empty', 'message': 'Empty'},
          }, 409);
        }
        batch++;
        finished = false;
        return response({
          'session_id': reviewId(200 + batch),
          'session_type': 'practice',
          'status': 'active',
          'created': true,
          'activity_count': 1,
          'next_session_activity_id': reviewId(100 + batch),
        });
    }
    if (path.startsWith('/learner/me/lists/')) return response(notebook);
    if (path.endsWith('/examples')) {
      if (query['read_only'] != 'true') {
        throw StateError('Familiarize must request read-only examples');
      }
      return failExamples
          ? response({}, 503)
          : response({
              'examples': [
                {
                  'id': reviewId(20),
                  'text': 'I drink tea.',
                  'translation': 'Tôi uống trà.',
                  'source_kind': 'dictionary',
                  'ai_generated': false,
                  'source_name': 'Fixture dictionary',
                  'license_name': 'CC0',
                  'author': 'Fixture author',
                },
              ],
            });
    }
    if (path.endsWith('/next')) {
      return response({
        'session_id': reviewId(200 + batch),
        'status': finished ? 'completed' : 'active',
        'activity_count': 1,
        'completed_count': finished ? 1 : 0,
        'current_activity': finished
            ? null
            : malformed
            ? {'status': 'ready', 'activity': {}}
            : activity,
      });
    }
    if (path.endsWith('/answer')) {
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      final id = body['submission_id'] as String;
      if (answerConflict != null) {
        return response({'detail': answerConflict}, 409);
      }
      answers.putIfAbsent(id, () => body);
      if (jsonEncode(answers[id]) != jsonEncode(body)) {
        throw StateError('A submission ID was reused with a changed answer');
      }
      finished = true;
      if (delayedAnswer != null) return delayedAnswer!.future;
      if (loseAnswer) {
        loseAnswer = false;
        throw http.ClientException('Lost response');
      }
      return response({
        'outcome': 'incorrect',
        'correct': false,
        'score': 0,
        'feedback_text': 'Not quite.',
      });
    }
    if (path.endsWith('/skip')) {
      skipped.add(reviewId(1));
      finished = true;
      return response({'concept_id': reviewId(1), 'question_closed': true});
    }
    if (path.startsWith('/learner/me/quick-review/skips/') &&
        request.method == 'DELETE') {
      skipped.remove(path.split('/').last);
      return http.Response('', 204);
    }
    throw StateError('Unexpected mock route: ${request.method} $path');
  }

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
          data: MediaQueryData(textScaler: TextScaler.linear(textScale)),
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

  Future<void> dispose(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    router.dispose();
    await tester.runAsync(onboarding.close);
    api.close();
    cache.dispose();
    session.dispose();
  }
}

Future<void> tapReview(WidgetTester tester, String key) async {
  final finder = find.byKey(Key(key));
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}
