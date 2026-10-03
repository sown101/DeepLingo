import 'dart:convert';

import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/review/data/api_review_repository.dart';
import 'package:deeplingo_app/features/review/domain/activity_execution.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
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

Map<String, Object?> _progress({int total = 2, int completed = 0}) => {
  'total': total,
  'completed': completed,
  'pending': 0,
  'ready': 1,
  'failed': 0,
  'remaining': total - completed,
  'current_position': completed < total ? completed + 1 : null,
};

Map<String, Object?> _activity(String type, Map<String, Object?> execution) => {
  'status': 'ready',
  'activity': {
    'session_activity_id': 'activity-1',
    'activity_type': type,
    'language_code': 'ja',
    'execution': execution,
  },
};

Map<String, Object?> _session({
  String status = 'active',
  bool created = true,
  Map<String, Object?>? activity,
}) => {
  'status': status,
  'session': status == 'nothing_due' ? null : {'id': 'session-1'},
  'progress': status == 'nothing_due'
      ? _progress(total: 0)
      : _progress(total: 2, completed: status == 'completed' ? 2 : 0),
  'activities': const [],
  'current_activity': activity,
  'created': created,
};

ApiReviewRepository _repository(
  Future<http.Response> Function(http.Request request) handler,
) {
  final session = _Session();
  return ApiReviewRepository(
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

void main() {
  test('decodes queue preview', () async {
    final repository = _repository((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '/api/v1/v3/learner/me/review-queue');
      expect(request.url.queryParameters['max_items'], '8');
      return _json({
        'available_count': 5,
        'due_count': 2,
        'overdue_count': 1,
        'new_count': 2,
      });
    });

    final result = await repository.previewQueue(maxItems: 8);

    expect(result.availableCount, 5);
    expect(result.dueCount, 2);
  });

  test(
    'starts new and accepts resumed session identity from backend',
    () async {
      var calls = 0;
      final repository = _repository((request) async {
        calls++;
        expect(request.method, 'POST');
        expect(jsonDecode(request.body), {'max_items': 10});
        return _json(
          _session(
            created: calls == 1,
            activity: _activity('mcq', {
              'question': 'Meaning?',
              'options': ['a', 'b', 'c', 'd'],
            }),
          ),
        );
      });

      final created = await repository.startOrResume();
      final resumed = await repository.startOrResume();

      expect(created.created, isTrue);
      expect(resumed.created, isFalse);
      expect(resumed.sessionId, 'session-1');
      expect(resumed.currentActivity, isA<McqActivity>());
    },
  );

  test('gets session state and server-selected next activity', () async {
    final repository = _repository((request) async {
      if (request.url.path.endsWith('/next')) {
        return _json(
          _session(
            activity: _activity('cloze', {'cloze_text': 'A ___ sentence.'}),
          ),
        );
      }
      return _json(_session(activity: null));
    });

    final state = await repository.getSessionState('session-1');
    final next = await repository.getNextActivity('session-1');

    expect(state.currentActivity, isNull);
    expect(next.currentActivity, isA<ClozeActivity>());
  });

  for (final fixture in <(String, ReviewAnswer, Object)>[
    ('MCQ', const McqAnswer(2), {'selected_option': 2}),
    ('CLOZE', const TextAnswer('answer'), {'text': 'answer'}),
    ('DICTATION', const TextAnswer('heard text'), {'text': 'heard text'}),
    ('TRANSLATION', const TextAnswer('trì hoãn'), {'text': 'trì hoãn'}),
    (
      'SENTENCE_BUILD',
      const TextAnswer('I put the task off.'),
      {'text': 'I put the task off.'},
    ),
  ]) {
    test('submits ${fixture.$1} learner response only', () async {
      final repository = _repository((request) async {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body.keys.toSet(), {'raw_response', 'submission_id'});
        expect(body['raw_response'], fixture.$3);
        expect(body['submission_id'], matches(RegExp(r'^[0-9a-f-]{36}$')));
        expect(body.toString(), isNot(contains('correct')));
        expect(body.toString(), isNot(contains('score')));
        return _json({
          'status': 'submitted',
          'attempt': {'attempt_id': 'attempt-1'},
        });
      });

      final receipt = await repository.submitAttempt('activity-1', fixture.$2);

      expect(receipt.attemptId, 'attempt-1');
    });
  }

  test('decodes learner-safe assessment feedback', () async {
    final repository = _repository(
      (_) async => _json({
        'status': 'assessed',
        'outcome': 'incorrect',
        'correct': false,
        'score': 0.0,
        'feedback_text': 'Not quite.',
      }),
    );

    final feedback = await repository.assessAttempt('attempt-1');

    expect(feedback.correct, isFalse);
    expect(feedback.outcome, ReviewAssessmentOutcome.incorrect);
    expect(feedback.feedbackText, 'Not quite.');
  });

  test(
    'decodes semantic uncertain feedback without fabricating a score',
    () async {
      final repository = _repository(
        (_) async => _json({
          'status': 'unassessed',
          'outcome': 'uncertain',
          'feedback_text': 'Unable to assess confidently — try again.',
        }),
      );

      final feedback = await repository.assessAttempt('attempt-1');

      expect(feedback.outcome, ReviewAssessmentOutcome.uncertain);
      expect(feedback.correct, isNull);
      expect(feedback.score, isNull);
    },
  );

  test(
    'decodes high-confidence partial semantic feedback distinctly',
    () async {
      final repository = _repository(
        (_) async => _json({
          'status': 'assessed',
          'outcome': 'partial',
          'correct': false,
          'score': 0.5,
          'feedback_text': 'Partly correct.',
        }),
      );

      final feedback = await repository.assessAttempt('attempt-1');

      expect(feedback.outcome, ReviewAssessmentOutcome.partial);
      expect(feedback.score, 0.5);
    },
  );

  test('decodes completed and empty sessions as product states', () async {
    var calls = 0;
    final repository = _repository((_) async {
      calls++;
      return _json(_session(status: calls == 1 ? 'completed' : 'nothing_due'));
    });

    expect(
      (await repository.getNextActivity('session-1')).status,
      ReviewSessionStatus.completed,
    );
    expect(
      (await repository.startOrResume()).status,
      ReviewSessionStatus.nothingDue,
    );
  });

  test('unknown activity decodes to safe unsupported model', () async {
    final repository = _repository(
      (_) async => _json(
        _session(activity: _activity('sentence_build', {'tokens': const []})),
      ),
    );

    final result = await repository.getNextActivity('session-1');

    expect(result.currentActivity, isA<UnknownActivity>());
  });

  test('HTTP and malformed responses surface typed failures', () async {
    final serverFailure = _repository(
      (_) async => _json({'detail': 'private'}, status: 503),
    );
    final malformed = _repository((_) async => _json({'status': 'active'}));

    await expectLater(
      serverFailure.startOrResume(),
      throwsA(isA<ServerFailure>()),
    );
    await expectLater(
      malformed.startOrResume(),
      throwsA(isA<UnknownFailure>()),
    );
  });
}
