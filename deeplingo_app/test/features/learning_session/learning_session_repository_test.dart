import 'dart:convert';

import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/learning_session/data/api_learning_session_repository.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_models.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Session extends SessionManager {
  @override
  String? get accessToken => 'jwt';
  @override
  String? get principalId => 'learner-a';
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> invalidate() async {}
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> restore() async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<void> signOut() async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

ApiLearningSessionRepository _repository(
  Future<http.Response> Function(http.Request request) handler,
) {
  final session = _Session();
  return ApiLearningSessionRepository(
    ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: session,
      httpClient: MockClient(handler),
    ),
    pending: PendingAttemptStore(
      session: session,
      storage: MemoryPendingAttemptStorage(),
    ),
  );
}

http.Response _json(Object body, {int status = 200}) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

Map<String, Object?> _start({required bool created}) => {
  'session_id': 'session-1',
  'session_type': 'practice',
  'status': 'active',
  'created': created,
  'activity_count': 2,
  'next_session_activity_id': 'activity-1',
};

Map<String, Object?> _next({
  String status = 'active',
  Map<String, Object?>? currentActivity,
  int completed = 0,
}) => {
  'session_id': 'session-1',
  'status': status,
  'activity_count': 2,
  'completed_count': completed,
  'current_activity': ?currentActivity,
};

Map<String, Object?> _activity(String type, Map<String, Object?> execution) => {
  'status': 'ready',
  'activity': {
    'session_activity_id': 'activity-1',
    'activity_type': type,
    'language_code': 'en',
    'execution': execution,
    'expected_response_payload': {'answer': 'must not decode'},
  },
};

void main() {
  test(
    'start/resume posts only Library identity and accepts same session',
    () async {
      var starts = 0;
      final repository = _repository((request) async {
        expect(request.method, 'POST');
        expect(
          request.url.path,
          '/api/v1/v3/learner/me/library/videos/library-7/learning-sessions',
        );
        expect(request.body, isEmpty);
        starts++;
        return _json(_start(created: starts == 1));
      });

      final first = await repository.startOrResumeVideoSession('library-7');
      final resumed = await repository.startOrResumeVideoSession('library-7');

      expect(first.created, isTrue);
      expect(resumed.created, isFalse);
      expect(resumed.sessionId, first.sessionId);
      expect(first.status, LearningSessionStatus.active);
      expect(starts, 2);
    },
  );

  test('next decodes server-selected execution and completion', () async {
    var calls = 0;
    final repository = _repository((request) async {
      expect(request.method, 'GET');
      expect(
        request.url.path,
        '/api/v1/v3/learner/me/video-learning-sessions/session-1/next',
      );
      calls++;
      if (calls == 1) {
        return _json(
          _next(
            currentActivity: _activity('cloze', {
              'cloze_text': 'I ______ it off.',
              'answer': 'hidden',
            }),
          ),
        );
      }
      return _json(_next(status: 'completed', completed: 2));
    });

    final active = await repository.loadNext('session-1');
    final completed = await repository.loadNext('session-1');

    expect(active.currentActivity, isA<ClozeActivity>());
    expect(
      (active.currentActivity! as ClozeActivity).clozeText,
      'I ______ it off.',
    );
    expect(completed.status, LearningSessionStatus.completed);
    expect(completed.currentActivity, isNull);
  });

  test(
    'Attempt submits learner input only and Assessment decodes safe feedback',
    () async {
      final paths = <String>[];
      final repository = _repository((request) async {
        paths.add(request.url.path);
        if (request.url.path.endsWith('/attempts')) {
          expect(request.method, 'POST');
          final body = jsonDecode(request.body) as Map;
          expect(body.keys.toSet(), {'raw_response', 'submission_id'});
          expect(body['raw_response'], {'text': 'I put it off.'});
          expect(body['submission_id'], matches(RegExp(r'^[0-9a-f-]{36}$')));
          return _json({
            'status': 'submitted',
            'attempt': {'attempt_id': 'attempt-9'},
          });
        }
        expect(request.method, 'POST');
        expect(request.body, isEmpty);
        return _json({
          'status': 'assessed',
          'outcome': 'correct',
          'correct': true,
          'score': 1.0,
          'feedback_text': 'Correct.',
          'mastery': {'must_not_decode': true},
          'expected_answer': 'must_not_decode',
        });
      });

      final receipt = await repository.submitAttempt(
        'activity-1',
        const TextActivityAnswer('I put it off.'),
      );
      final feedback = await repository.assessAttempt(receipt.attemptId);

      expect(receipt.attemptId, 'attempt-9');
      expect(paths, [
        '/api/v1/v3/learner/me/session-activities/activity-1/attempts',
        '/api/v1/v3/learner/me/attempts/attempt-9/assess',
      ]);
      expect(feedback.outcome, ActivityAssessmentOutcome.correct);
      expect(feedback.feedbackText, 'Correct.');
      expect(feedback.toString(), isNot(contains('mastery')));
    },
  );

  test('learning-not-ready response stays a safe product failure', () async {
    final repository = _repository(
      (_) async => _json({
        'detail': {
          'code': 'learning_not_ready',
          'message': 'internal detail must not surface',
        },
      }, status: 409),
    );

    await expectLater(
      repository.startOrResumeVideoSession('library-7'),
      throwsA(isA<ServerFailure>()),
    );
  });
}
