import 'dart:collection';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/learning_session/application/learning_session_bloc.dart';
import 'package:deeplingo_app/features/learning_session/application/learning_session_state.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_models.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_repository.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';
import 'package:flutter_test/flutter_test.dart';

const _cloze = ClozeActivity('activity-cloze', 'en', 'We ______ it off.');
const _dictation = DictationActivity(
  'activity-dictation',
  'en',
  prompt: 'Type what you hear.',
  audio: SourceMediaWindow(
    provider: 'youtube',
    externalVideoId: 'video-1',
    startMs: 1000,
    endMs: 4000,
  ),
);

LearningSessionNext _active(ActivityExecution activity) => LearningSessionNext(
  sessionId: 'session-1',
  status: LearningSessionStatus.active,
  activityCount: 2,
  completedCount: activity == _cloze ? 0 : 1,
  currentActivity: activity,
);

class _Repository implements LearningSessionRepository {
  final Queue<LearningSessionNext> nextResults = Queue();
  final Queue<AppFailure> nextFailures = Queue();
  ActivityAssessmentFeedback feedback = const ActivityAssessmentFeedback(
    outcome: ActivityAssessmentOutcome.correct,
    correct: true,
    score: 1,
    feedbackText: 'Correct.',
  );
  AppFailure? startFailure;
  AppFailure? attemptFailure;
  int assessmentFailuresRemaining = 0;
  bool omitStartNextActivityId = false;
  int startCalls = 0;
  int nextCalls = 0;
  int attemptCalls = 0;
  int assessmentCalls = 0;
  final submittedActivityIds = <String>[];
  final submittedAnswers = <ActivityAnswer>[];
  final assessmentAttemptIds = <String>[];

  @override
  Future<LearningSessionSummary> startExamplePractice(String conceptId) async {
    startCalls++;
    if (startFailure case final failure?) {
      startFailure = null;
      throw failure;
    }
    return LearningSessionSummary(
      sessionId: 'session-1',
      sessionType: 'practice',
      status: LearningSessionStatus.active,
      created: startCalls == 1,
      activityCount: 2,
      nextSessionActivityId: omitStartNextActivityId ? null : 'activity-cloze',
    );
  }

  @override
  Future<LearningSessionSummary> startKnownCheck(
    String libraryItemId,
    String learningObjectId,
  ) => throw UnimplementedError();

  @override
  Future<LearningSessionNext> loadNext(String sessionId) async {
    nextCalls++;
    if (nextFailures.isNotEmpty) throw nextFailures.removeFirst();
    if (nextResults.isEmpty) {
      throw const UnknownFailure(detail: 'No fake next response configured');
    }
    return nextResults.removeFirst();
  }

  @override
  Future<ActivityAttemptReceipt> submitAttempt(
    String sessionActivityId,
    ActivityAnswer answer,
  ) async {
    attemptCalls++;
    if (attemptFailure case final failure?) throw failure;
    submittedActivityIds.add(sessionActivityId);
    submittedAnswers.add(answer);
    return ActivityAttemptReceipt(attemptId: 'attempt-$attemptCalls');
  }

  @override
  Future<ActivityAssessmentFeedback> assessAttempt(String attemptId) async {
    assessmentCalls++;
    assessmentAttemptIds.add(attemptId);
    if (assessmentFailuresRemaining > 0) {
      assessmentFailuresRemaining--;
      throw const NetworkFailure();
    }
    return feedback;
  }
}

Future<LearningSessionState> _waitFor(
  LearningSessionBloc bloc,
  bool Function(LearningSessionState) predicate,
) async {
  if (predicate(bloc.state)) return bloc.state;
  return bloc.stream.firstWhere(predicate).timeout(const Duration(seconds: 2));
}

void main() {
  test(
    'happy path shows server feedback before requesting each next activity',
    () async {
      final repository = _Repository()
        ..nextResults.addAll([
          _active(_cloze),
          _active(_dictation),
          const LearningSessionNext(
            sessionId: 'session-1',
            status: LearningSessionStatus.completed,
            activityCount: 2,
            completedCount: 2,
          ),
        ]);
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      );
      final stages = <LearningSessionStage>[];
      final subscription = bloc.stream.listen(
        (state) => stages.add(state.stage),
      );

      bloc.add(const LearningSessionStarted('library-1'));
      expect(
        (await _waitFor(
          bloc,
          (s) => s.stage == LearningSessionStage.ready,
        )).activity,
        isA<ClozeActivity>(),
      );
      bloc.add(
        const LearningSessionAttemptSubmitted(TextActivityAnswer('put it off')),
      );
      await _waitFor(
        bloc,
        (s) => s.stage == LearningSessionStage.showingFeedback,
      );
      expect(repository.nextCalls, 1);

      bloc.add(const LearningSessionContinued());
      expect(
        (await _waitFor(
          bloc,
          (s) => s.stage == LearningSessionStage.ready,
        )).activity,
        isA<DictationActivity>(),
      );
      bloc.add(
        const LearningSessionAttemptSubmitted(
          TextActivityAnswer('spoken sentence'),
        ),
      );
      await _waitFor(
        bloc,
        (s) => s.stage == LearningSessionStage.showingFeedback,
      );
      expect(repository.nextCalls, 2);

      bloc.add(const LearningSessionContinued());
      await _waitFor(bloc, (s) => s.stage == LearningSessionStage.completed);

      expect(repository.submittedActivityIds, [
        'activity-cloze',
        'activity-dictation',
      ]);
      expect(repository.submittedAnswers, [
        const TextActivityAnswer('put it off'),
        const TextActivityAnswer('spoken sentence'),
      ]);
      expect(
        stages,
        containsAllInOrder([
          LearningSessionStage.starting,
          LearningSessionStage.loadingNext,
          LearningSessionStage.ready,
          LearningSessionStage.submittingAttempt,
          LearningSessionStage.assessing,
          LearningSessionStage.showingFeedback,
          LearningSessionStage.loadingNext,
          LearningSessionStage.ready,
          LearningSessionStage.submittingAttempt,
          LearningSessionStage.assessing,
          LearningSessionStage.showingFeedback,
          LearningSessionStage.loadingNext,
          LearningSessionStage.completed,
        ]),
      );
      await subscription.cancel();
      await bloc.close();
    },
  );

  test(
    'start/resume keeps one session identity and reuses server next',
    () async {
      final repository = _Repository()
        ..nextResults.addAll([_active(_cloze), _active(_cloze)]);
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      );

      bloc.add(const LearningSessionStarted('library-1'));
      final first = await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.ready,
      );
      bloc.add(const LearningSessionStarted('library-1'));
      final resumed = await _waitFor(
        bloc,
        (state) =>
            repository.startCalls == 2 &&
            state.stage == LearningSessionStage.ready,
      );

      expect(repository.startCalls, 2);
      expect(repository.nextCalls, 2);
      expect(first.sessionId, resumed.sessionId);
      expect(resumed.activity?.sessionActivityId, 'activity-cloze');
      expect(resumed.sessionCreated, isFalse);
      await bloc.close();
    },
  );

  test(
    'active start without next ID defers completion to server /next',
    () async {
      final repository = _Repository()
        ..omitStartNextActivityId = true
        ..nextResults.add(
          const LearningSessionNext(
            sessionId: 'session-1',
            status: LearningSessionStatus.completed,
            activityCount: 2,
            completedCount: 2,
          ),
        );
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      )..add(const LearningSessionStarted('library-1'));

      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.completed,
      );

      expect(repository.nextCalls, 1);
      await bloc.close();
    },
  );

  test(
    'assessment retry reuses receipt Attempt without another submission',
    () async {
      final repository = _Repository()
        ..nextResults.add(_active(_cloze))
        ..assessmentFailuresRemaining = 1;
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      )..add(const LearningSessionStarted('library-1'));
      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.ready,
      );

      bloc.add(
        const LearningSessionAttemptSubmitted(TextActivityAnswer('answer')),
      );
      final error = await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.error,
      );
      expect(error.retryAction, LearningSessionRetryAction.assess);
      bloc.add(const LearningSessionRetryRequested());
      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.showingFeedback,
      );

      expect(repository.attemptCalls, 1);
      expect(repository.assessmentCalls, 2);
      expect(repository.assessmentAttemptIds, ['attempt-1', 'attempt-1']);
      await bloc.close();
    },
  );

  test(
    'leaving to another video preserves the pending assessment Attempt',
    () async {
      final repository = _Repository()
        ..nextResults.addAll([_active(_cloze), _active(_dictation)])
        ..assessmentFailuresRemaining = 1;
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      )..add(const LearningSessionStarted('library-1'));
      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.ready,
      );
      bloc.add(
        const LearningSessionAttemptSubmitted(TextActivityAnswer('answer')),
      );
      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.error,
      );

      bloc.add(const LearningSessionStarted('library-2'));
      await _waitFor(
        bloc,
        (state) =>
            state.libraryItemId == 'library-2' &&
            state.stage == LearningSessionStage.ready,
      );
      bloc.add(const LearningSessionStarted('library-1'));
      final restored = await _waitFor(
        bloc,
        (state) =>
            state.libraryItemId == 'library-1' &&
            state.stage == LearningSessionStage.error,
      );
      expect(restored.retryAction, LearningSessionRetryAction.assess);
      expect(restored.activity?.sessionActivityId, 'activity-cloze');
      bloc.add(const LearningSessionRetryRequested());
      await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.showingFeedback,
      );

      expect(repository.attemptCalls, 1);
      expect(repository.assessmentAttemptIds, ['attempt-1', 'attempt-1']);
      await bloc.close();
    },
  );

  test('ambiguous Attempt creation failure never automatically or manually resubmits', () async {
    final repository = _Repository()
      ..nextResults.add(_active(_cloze))
      ..attemptFailure = const NetworkFailure();
    final bloc = LearningSessionBloc(
      repository: repository,
      examplePracticeConceptId: 'word-1',
    )..add(const LearningSessionStarted('library-1'));
    await _waitFor(bloc, (state) => state.stage == LearningSessionStage.ready);

    bloc.add(
      const LearningSessionAttemptSubmitted(TextActivityAnswer('answer')),
    );
    final paused = await _waitFor(
      bloc,
      (state) => state.stage == LearningSessionStage.error,
    );
    expect(paused.attemptOutcomeUnknown, isTrue);
    expect(paused.retryAction, isNull);
    bloc.add(const LearningSessionRetryRequested());
    bloc.add(const LearningSessionStarted('library-1'));
    await Future<void>.delayed(const Duration(milliseconds: 30));

    expect(repository.attemptCalls, 1);
    expect(repository.startCalls, 1);
    expect(repository.nextCalls, 1);
    expect(bloc.state.attemptOutcomeUnknown, isTrue);
    await bloc.close();
  });

  test('start and next transport failures expose separate retries', () async {
    final repository = _Repository()
      ..startFailure = const ServerFailure(statusCode: 503)
      ..nextResults.add(_active(_cloze));
    final bloc = LearningSessionBloc(
      repository: repository,
      examplePracticeConceptId: 'word-1',
    );

    bloc.add(const LearningSessionStarted('library-1'));
    expect(
      (await _waitFor(
        bloc,
        (s) => s.stage == LearningSessionStage.error,
      )).retryAction,
      LearningSessionRetryAction.start,
    );
    bloc.add(const LearningSessionRetryRequested());
    await _waitFor(bloc, (s) => s.stage == LearningSessionStage.ready);
    await bloc.close();

    final nextRepository = _Repository()
      ..nextFailures.add(const ServerFailure(statusCode: 503))
      ..nextResults.add(_active(_cloze));
    final nextBloc = LearningSessionBloc(
      repository: nextRepository,
      examplePracticeConceptId: 'word-1',
    )..add(const LearningSessionStarted('library-1'));
    final nextError = await _waitFor(
      nextBloc,
      (s) => s.stage == LearningSessionStage.error,
    );
    expect(nextError.retryAction, LearningSessionRetryAction.loadNext);
    nextBloc.add(const LearningSessionRetryRequested());
    await _waitFor(nextBloc, (s) => s.stage == LearningSessionStage.ready);
    expect(nextRepository.startCalls, 1);
    expect(nextRepository.nextCalls, 2);
    await nextBloc.close();
  });

  test(
    'materialization failure retries the same server-owned next endpoint',
    () async {
      final repository = _Repository()
        ..nextResults.addAll([
          const LearningSessionNext(
            sessionId: 'session-1',
            status: LearningSessionStatus.materializationFailed,
            activityCount: 2,
            completedCount: 0,
          ),
          _active(_cloze),
        ]);
      final bloc = LearningSessionBloc(
        repository: repository,
        examplePracticeConceptId: 'word-1',
      )..add(const LearningSessionStarted('library-1'));
      final error = await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.error,
      );

      expect(error.retryAction, LearningSessionRetryAction.loadNext);
      bloc.add(const LearningSessionRetryRequested());
      final ready = await _waitFor(
        bloc,
        (state) => state.stage == LearningSessionStage.ready,
      );

      expect(ready.activity?.sessionActivityId, 'activity-cloze');
      expect(repository.startCalls, 1);
      expect(repository.nextCalls, 2);
      await bloc.close();
    },
  );

  test('unknown execution is blocked from Attempt submission', () async {
    final repository = _Repository()
      ..nextResults.add(
        const LearningSessionNext(
          sessionId: 'session-1',
          status: LearningSessionStatus.active,
          activityCount: 2,
          completedCount: 0,
          currentActivity: UnknownActivity('activity-x', 'en', 'future_type'),
        ),
      );
    final bloc = LearningSessionBloc(
      repository: repository,
      examplePracticeConceptId: 'word-1',
    )..add(const LearningSessionStarted('library-1'));

    final state = await _waitFor(
      bloc,
      (state) => state.stage == LearningSessionStage.unsupportedActivity,
    );
    bloc.add(
      const LearningSessionAttemptSubmitted(TextActivityAnswer('answer')),
    );

    expect(state.canSubmit, isFalse);
    expect(repository.attemptCalls, 0);
    await bloc.close();
  });
}
