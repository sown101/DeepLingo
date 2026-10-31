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
    'example practice posts only the word id and accepts the session',
    () async {
      var starts = 0;
      final repository = _repository((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/api/v1/v3/learner/me/words/word-7/practice');
        expect(jsonDecode(request.body), isEmpty);
        starts++;
        return _json(_start(created: starts == 1));
      });

      final first = await repository.startExamplePractice('word-7');
      final resumed = await repository.startExamplePractice('word-7');

      expect(first.created, isTrue);
      expect(resumed.created, isFalse);
      expect(resumed.sessionId, first.sessionId);
      expect(first.status, LearningSessionStatus.active);
      expect(starts, 2);
    },
  );

  test('a known check posts only the occurrence', () async {
    final repository = _repository((request) async {
      expect(
        request.url.path,
        '/api/v1/v3/learner/me/library/videos/library-7/known-checks',
      );
      expect(jsonDecode(request.body), {'learning_object_id': 'object-3'});
      return _json(_start(created: true));
    });

    final started = await repository.startKnownCheck('library-7', 'object-3');

    expect(started.sessionId, 'session-1');
  });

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

  test('an answer is one request with the learner input only and decodes safe feedback', () async {
    final paths = <String>[];
    final repository = _repository((request) async {
      paths.add(request.url.path);
      expect(request.method, 'POST');
      final body = jsonDecode(request.body) as Map;
      expect(body.keys.toSet(), {'raw_response', 'submission_id'});
      expect(body['raw_response'], {'text': 'I put it off.'});
      expect(body['submission_id'], matches(RegExp(r'^[0-9a-f-]{36}$')));
      return _json({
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

    expect(paths, [
      '/api/v1/v3/learner/me/session-activities/activity-1/answer',
    ]);
    expect(feedback.outcome, ActivityAssessmentOutcome.correct);
    expect(feedback.feedbackText, 'Correct.');
    expect(feedback.toString(), isNot(contains('mastery')));
    // The result is read once; nothing asks the server a second time.
    await expectLater(
      repository.assessAttempt(receipt.attemptId),
      throwsA(isA<ActivityUnavailable>()),
    );
  });

  test(
    'a lost response is recovered by resending the same submission id',
    () async {
      final ids = <String>[];
      var calls = 0;
      final repository = _repository((request) async {
        ids.add((jsonDecode(request.body) as Map)['submission_id'] as String);
        if (++calls == 1) throw http.ClientException('connection lost');
        return _json({
          'outcome': 'correct',
          'correct': true,
          'score': 1.0,
          'feedback_text': 'Correct.',
        });
      });

      await expectLater(
        repository.submitAttempt('activity-1', const TextActivityAnswer('x')),
        throwsA(isA<AppFailure>()),
      );
      final receipt = await repository.submitAttempt(
        'activity-1',
        const TextActivityAnswer('x'),
      );

      expect(ids, hasLength(2));
      expect(ids.first, ids.last);
      expect(
        (await repository.assessAttempt(receipt.attemptId)).correct,
        isTrue,
      );
    },
  );

  test('a closed question leaves nothing to resend', () async {
    var calls = 0;
    final repository = _repository((request) async {
      calls++;
      return _json({'detail': 'activity_closed'}, status: 409);
    });

    await expectLater(
      repository.submitAttempt('activity-1', const TextActivityAnswer('x')),
      throwsA(isA<AppFailure>()),
    );
    // The next answer to the same question gets a new submission id.
    await expectLater(
      repository.submitAttempt('activity-1', const TextActivityAnswer('y')),
      throwsA(isA<AppFailure>()),
    );
    expect(calls, 2);
  });
}
