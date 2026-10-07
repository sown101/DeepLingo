import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/review/application/review_bloc.dart';
import 'package:deeplingo_app/features/review/application/review_ui_state.dart';
import 'package:deeplingo_app/features/review/domain/activity_execution.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:flutter_test/flutter_test.dart';

const _progress = ReviewProgress(
  total: 2,
  completed: 0,
  remaining: 2,
  currentPosition: 1,
);
const _mcq = McqActivity('activity-1', 'ja', 'Meaning?', ['a', 'b', 'c', 'd']);
const _cloze = ClozeActivity('activity-2', 'ja', 'A ___ sentence.');
const _translation = TranslationActivity(
  'activity-2',
  'en',
  instruction: 'Translate the highlighted expression as it is used here.',
  sourceText: 'I kept putting it off.',
  targetText: 'putting it off',
  responseLanguage: 'vi',
);
const _dictation = DictationActivity(
  'activity-4',
  'en',
  prompt: 'Type what you hear.',
  audio: SourceMediaWindow(
    provider: 'youtube',
    externalVideoId: 'video-1',
    startMs: 0,
    endMs: 1000,
  ),
);
const _sentenceBuild = SentenceBuildActivity(
  'activity-3',
  'en',
  instruction: 'Write your own sentence using the expression below.',
  targetExpression: 'put something off',
  meaningHint: 'to delay doing something',
  responseLanguage: 'en',
);
const _finalCloze = ClozeActivity('activity-5', 'en', 'Finish the ___.');

ReviewSessionSnapshot _active(ActivityExecution activity) =>
    ReviewSessionSnapshot(
      status: ReviewSessionStatus.active,
      sessionId: 'session-1',
      progress: _progress,
      currentActivity: activity,
    );

class _Repository implements ReviewRepository {
  ReviewSessionSnapshot start = _active(_mcq);
  ReviewAssessmentFeedback feedback = const ReviewAssessmentFeedback(
    outcome: ReviewAssessmentOutcome.correct,
    correct: true,
    score: 1,
    feedbackText: 'Correct.',
  );
  final List<ReviewSessionSnapshot> next = [];
  AppFailure? startFailure;
  AppFailure? attemptFailure;
  AppFailure? assessmentFailure;
  ReviewAnswer? submitted;
  final List<String> submittedActivityIds = [];
  int assessmentCalls = 0;
  int stateCalls = 0;

  @override
  Future<ReviewAssessmentFeedback> assessAttempt(String attemptId) async {
    assessmentCalls++;
    final failure = assessmentFailure;
    if (failure != null) {
      assessmentFailure = null;
      throw failure;
    }
    return feedback;
  }

  @override
  Future<ReviewSessionSnapshot> getNextActivity(String sessionId) async =>
      next.removeAt(0);

  @override
  Future<ReviewSessionSnapshot> getSessionState(String sessionId) async {
    stateCalls++;
    return start;
  }

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async =>
      const ReviewQueuePreview(
        availableCount: 1,
        dueCount: 1,
        overdueCount: 0,
        newCount: 0,
      );

  @override
  Future<ReviewSessionSnapshot> startOrResume({int maxItems = 10}) async {
    if (startFailure case final failure?) throw failure;
    return start;
  }

  @override
  Future<AttemptReceipt> submitAttempt(
    String sessionActivityId,
    ReviewAnswer answer,
  ) async {
    submitted = answer;
    submittedActivityIds.add(sessionActivityId);
    if (attemptFailure case final failure?) throw failure;
    return const AttemptReceipt(attemptId: 'attempt-1');
  }

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) => null;
}

Future<ReviewUiState> _waitFor(ReviewBloc bloc, ReviewUiStage stage) async {
  if (bloc.state.stage == stage) return bloc.state;
  return bloc.stream.firstWhere((state) => state.stage == stage);
}

void main() {
  test(
    'idle -> loadingSession -> ready with backend session identity',
    () async {
      final repository = _Repository();
      final bloc = ReviewBloc(repository: repository);
      final stages = <ReviewUiStage>[];
      final subscription = bloc.stream.listen(
        (state) => stages.add(state.stage),
      );

      bloc.add(const ReviewStarted());
      final ready = await _waitFor(bloc, ReviewUiStage.ready);

      expect(
        stages,
        containsAllInOrder([ReviewUiStage.loadingSession, ReviewUiStage.ready]),
      );
      expect(ready.sessionId, 'session-1');
      await subscription.cancel();
      await bloc.close();
    },
  );

  test(
    'submit assesses, shows server feedback, and loads mixed next type',
    () async {
      final repository = _Repository()..next.add(_active(_cloze));
      final bloc = ReviewBloc(repository: repository);
      bloc.add(const ReviewStarted());
      await _waitFor(bloc, ReviewUiStage.ready);
      final stages = <ReviewUiStage>[];
      final subscription = bloc.stream.listen(
        (state) => stages.add(state.stage),
      );

      bloc.add(const ReviewSubmissionRequested(McqAnswer(2)));
      final feedback = await _waitFor(bloc, ReviewUiStage.showingFeedback);
      bloc.add(const ReviewContinueRequested());
      final next = await _waitFor(bloc, ReviewUiStage.ready);

      expect(
        stages,
        containsAllInOrder([
          ReviewUiStage.submittingAttempt,
          ReviewUiStage.assessing,
          ReviewUiStage.showingFeedback,
          ReviewUiStage.loadingNext,
          ReviewUiStage.ready,
        ]),
      );
      expect((repository.submitted as McqAnswer).selectedOption, 2);
      expect(feedback.feedback?.correct, isTrue);
      expect(next.activity, isA<ClozeActivity>());
      await subscription.cancel();
      await bloc.close();
    },
  );

  test(
    'server completion and nothing due produce distinct completion states',
    () async {
      final completeRepository = _Repository()
        ..start = const ReviewSessionSnapshot(
          status: ReviewSessionStatus.completed,
          sessionId: 'session-1',
          progress: ReviewProgress(total: 2, completed: 2, remaining: 0),
        );
      final completeBloc = ReviewBloc(repository: completeRepository)
        ..add(const ReviewStarted());
      expect(
        (await _waitFor(completeBloc, ReviewUiStage.completed)).completion,
        ReviewCompletion.sessionCompleted,
      );
      await completeBloc.close();

      final emptyRepository = _Repository()
        ..start = const ReviewSessionSnapshot(
          status: ReviewSessionStatus.nothingDue,
          progress: ReviewProgress.empty(),
        );
      final emptyBloc = ReviewBloc(repository: emptyRepository)
        ..add(const ReviewStarted());
      expect(
        (await _waitFor(emptyBloc, ReviewUiStage.completed)).completion,
        ReviewCompletion.nothingDue,
      );
      await emptyBloc.close();
    },
  );

  test('assessment retry reuses the same attempt id safely', () async {
    final repository = _Repository()
      ..assessmentFailure = const NetworkFailure();
    final bloc = ReviewBloc(repository: repository)..add(const ReviewStarted());
    await _waitFor(bloc, ReviewUiStage.ready);

    bloc.add(const ReviewSubmissionRequested(McqAnswer(0)));
    final error = await _waitFor(bloc, ReviewUiStage.error);
    expect(error.retryAction, ReviewRetryAction.assess);
    bloc.add(const ReviewRetryRequested());
    await _waitFor(bloc, ReviewUiStage.showingFeedback);

    expect(repository.assessmentCalls, 2);
    await bloc.close();
  });

  for (final fixture in <ReviewAssessmentFeedback>[
    const ReviewAssessmentFeedback(
      outcome: ReviewAssessmentOutcome.correct,
      correct: true,
      score: 1,
      feedbackText: 'Correct.',
    ),
    const ReviewAssessmentFeedback(
      outcome: ReviewAssessmentOutcome.incorrect,
      correct: false,
      score: 0,
      feedbackText: 'Not quite.',
    ),
    const ReviewAssessmentFeedback(
      outcome: ReviewAssessmentOutcome.partial,
      correct: false,
      score: 0.5,
      feedbackText: 'Partly correct.',
    ),
    const ReviewAssessmentFeedback(
      outcome: ReviewAssessmentOutcome.uncertain,
      correct: null,
      score: null,
      feedbackText: 'Unable to assess confidently.',
    ),
  ]) {
    test(
      'SENTENCE_BUILD follows submit, assess, feedback for ${fixture.outcome.name}',
      () async {
        final repository = _Repository()
          ..start = _active(_sentenceBuild)
          ..feedback = fixture;
        final bloc = ReviewBloc(repository: repository)
          ..add(const ReviewStarted());
        await _waitFor(bloc, ReviewUiStage.ready);
        final stages = <ReviewUiStage>[];
        final subscription = bloc.stream.listen(
          (state) => stages.add(state.stage),
        );

        bloc.add(
          const ReviewSubmissionRequested(TextAnswer('I delayed the task.')),
        );
        final result = await _waitFor(bloc, ReviewUiStage.showingFeedback);

        expect(
          stages,
          containsAllInOrder([
            ReviewUiStage.submittingAttempt,
            ReviewUiStage.assessing,
            ReviewUiStage.showingFeedback,
          ]),
        );
        expect(result.feedback?.outcome, fixture.outcome);
        expect(
          (repository.submitted as TextAnswer).text,
          'I delayed the task.',
        );
        await subscription.cancel();
        await bloc.close();
      },
    );
  }

  test('one Bloc completes a mixed MCQ, TRANSLATION, SENTENCE_BUILD, DICTATION, CLOZE session', () async {
    final repository = _Repository()
      ..next.addAll([
        _active(_translation),
        _active(_sentenceBuild),
        _active(_dictation),
        _active(_finalCloze),
        const ReviewSessionSnapshot(
          status: ReviewSessionStatus.completed,
          sessionId: 'session-1',
          progress: ReviewProgress(total: 5, completed: 5, remaining: 0),
        ),
      ]);
    final bloc = ReviewBloc(repository: repository)..add(const ReviewStarted());
    await _waitFor(bloc, ReviewUiStage.ready);

    for (final answer in const <ReviewAnswer>[
      McqAnswer(1),
      TextAnswer('trì hoãn'),
      TextAnswer('I put the task off.'),
      TextAnswer('heard text'),
      TextAnswer('word'),
    ]) {
      bloc.add(ReviewSubmissionRequested(answer));
      await _waitFor(bloc, ReviewUiStage.showingFeedback);
      bloc.add(const ReviewContinueRequested());
      if (repository.submittedActivityIds.length < 5) {
        await _waitFor(bloc, ReviewUiStage.ready);
      }
    }

    expect(
      (await _waitFor(bloc, ReviewUiStage.completed)).completion,
      ReviewCompletion.sessionCompleted,
    );
    expect(repository.submittedActivityIds, [
      'activity-1',
      'activity-2',
      'activity-3',
      'activity-4',
      'activity-5',
    ]);
    await bloc.close();
  });

  test(
    'ambiguous attempt failure reloads state and never auto-resubmits',
    () async {
      final repository = _Repository()
        ..attemptFailure = const NetworkFailure()
        ..next.add(_active(_mcq));
      final bloc = ReviewBloc(repository: repository)
        ..add(const ReviewStarted());
      await _waitFor(bloc, ReviewUiStage.ready);

      bloc.add(const ReviewSubmissionRequested(McqAnswer(0)));
      final error = await _waitFor(bloc, ReviewUiStage.error);
      expect(error.retryAction, ReviewRetryAction.reloadSession);
      repository.attemptFailure = null;
      bloc.add(const ReviewRetryRequested());
      await _waitFor(bloc, ReviewUiStage.ready);

      expect(repository.stateCalls, 1);
      expect(repository.assessmentCalls, 0);
      await bloc.close();
    },
  );
}
