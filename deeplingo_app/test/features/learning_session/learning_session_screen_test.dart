import 'dart:collection';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/learning_session/application/learning_session_bloc.dart';
import 'package:deeplingo_app/features/learning_session/application/learning_session_state.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_models.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_repository.dart';
import 'package:deeplingo_app/features/learning_session/presentation/learning_session_screen.dart';
import 'package:deeplingo_app/features/shared/activity/application/dictation_playback_controller.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';
import 'package:deeplingo_app/features/shared/activity/presentation/renderers/cloze_activity_renderer.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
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
  AppFailure? startFailure;
  AppFailure? nextFailure;
  AppFailure? attemptFailure;
  int startCalls = 0;
  int nextCalls = 0;
  int attemptCalls = 0;
  int assessmentCalls = 0;
  final List<String> submittedActivityIds = [];
  final List<ActivityAnswer> submittedAnswers = [];

  final List<(String, String)> knownChecks = [];
  final List<String> examplePractices = [];
  AppFailure? examplePracticeFailure;

  /// False: the start answers a finished one-question session (the plain example practice cases).
  bool sessionFlow = true;

  @override
  Future<LearningSessionSummary> startExamplePractice(String conceptId) async {
    examplePractices.add(conceptId);
    if (examplePracticeFailure case final failure?) throw failure;
    if (!sessionFlow) {
      return const LearningSessionSummary(
        sessionId: 'session-1',
        sessionType: 'practice',
        status: LearningSessionStatus.completed,
        created: false,
        activityCount: 1,
      );
    }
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
      nextSessionActivityId: 'activity-cloze',
    );
  }

  @override
  Future<LearningSessionSummary> startKnownCheck(
    String libraryItemId,
    String learningObjectId,
  ) async {
    knownChecks.add((libraryItemId, learningObjectId));
    return const LearningSessionSummary(
      sessionId: 'session-1',
      sessionType: 'practice',
      status: LearningSessionStatus.completed,
      created: false,
      activityCount: 1,
    );
  }

  @override
  Future<LearningSessionNext> loadNext(String sessionId) async {
    nextCalls++;
    if (nextFailure case final failure?) {
      nextFailure = null;
      throw failure;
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
    return ActivityAssessmentFeedback(
      outcome: ActivityAssessmentOutcome.correct,
      correct: true,
      score: 1,
      feedbackText: 'Server feedback.',
    );
  }
}

class _Playback extends ChangeNotifier implements DictationPlaybackController {
  DictationPlaybackSnapshot _snapshot = const DictationPlaybackSnapshot(
    status: DictationPlaybackStatus.ready,
    current: Duration.zero,
    duration: Duration(seconds: 3),
  );
  int playCalls = 0;
  int pauseCalls = 0;
  int replayCalls = 0;

  @override
  DictationPlaybackSnapshot get snapshot => _snapshot;
  @override
  Widget buildHost() => const SizedBox(width: 1, height: 1);
  @override
  Future<void> play() async {
    playCalls++;
    _snapshot = const DictationPlaybackSnapshot(
      status: DictationPlaybackStatus.playing,
      current: Duration.zero,
      duration: Duration(seconds: 3),
    );
    notifyListeners();
  }

  @override
  Future<void> pause() async {
    pauseCalls++;
    _snapshot = const DictationPlaybackSnapshot(
      status: DictationPlaybackStatus.paused,
      current: Duration.zero,
      duration: Duration(seconds: 3),
    );
    notifyListeners();
  }

  @override
  Future<void> replay() async {
    replayCalls++;
    await play();
  }
}

class _PlaybackFactory implements DictationPlaybackControllerFactory {
  final List<SourceMediaWindow> windows = [];
  final List<_Playback> controllers = [];

  @override
  DictationPlaybackController create(SourceMediaWindow window) {
    windows.add(window);
    final controller = _Playback();
    controllers.add(controller);
    return controller;
  }
}

Future<LearningSessionBloc> _pumpSession(
  WidgetTester tester, {
  required _Repository repository,
  required _PlaybackFactory playbackFactory,
}) async {
  final bloc = LearningSessionBloc(
    repository: repository,
    examplePracticeConceptId: 'word-1',
  );
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.lightTheme,
      home: BlocProvider.value(
        value: bloc,
        child: LearningSessionScreen(
          libraryItemId: 'library-1',
          playbackFactory: playbackFactory,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return bloc;
}

void main() {
  testWidgets('renders CLOZE, feedback, DICTATION, feedback, completion', (
    tester,
  ) async {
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
    final factory = _PlaybackFactory();

    final bloc = await _pumpSession(
      tester,
      repository: repository,
      playbackFactory: factory,
    );
    expect(find.text('Fill in the missing word'), findsOneWidget);
    expect(find.byType(ClozeActivityWidget), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'put it off');
    await tester.pump();
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'put it off',
    );
    expect(bloc.state.canSubmit, isTrue);
    expect(
      tester.widget<ElevatedButton>(find.byType(ElevatedButton)).onPressed,
      isNotNull,
    );
    await tester.tap(find.text('Check'));
    await tester.pumpAndSettle();
    expect(bloc.state.stage, LearningSessionStage.showingFeedback);
    expect(find.text('Correct'), findsOneWidget);
    expect(find.text('Server feedback.'), findsOneWidget);
    expect(find.textContaining('Correct answer:'), findsNothing);

    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.text('Type what you hear.'), findsOneWidget);
    expect(find.byIcon(Icons.play_arrow_rounded), findsOneWidget);
    expect(find.byIcon(Icons.replay_rounded), findsOneWidget);
    expect(factory.windows.single.externalVideoId, 'video-1');
    expect(factory.windows.single.startMs, 1000);
    await tester.tap(find.byIcon(Icons.play_arrow_rounded));
    expect(factory.controllers.single.playCalls, 1);

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump();
    expect(factory.controllers.single.pauseCalls, 1);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();

    await tester.enterText(find.byType(TextField), 'spoken sentence');
    await tester.pump();
    await tester.tap(find.text('Check'));
    await tester.pumpAndSettle();
    expect(find.text('Server feedback.'), findsOneWidget);
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.text('Practice complete'), findsOneWidget);
    expect(find.text('Your progress has been saved.'), findsOneWidget);
    expect(repository.submittedActivityIds, [
      'activity-cloze',
      'activity-dictation',
    ]);
    expect(repository.assessmentCalls, 2);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('start failure and next failure have distinct retries', (
    tester,
  ) async {
    final repository = _Repository()
      ..startFailure = const ServerFailure(statusCode: 503)
      ..nextFailure = const ServerFailure(statusCode: 503)
      ..nextResults.add(_active(_cloze));
    final factory = _PlaybackFactory();

    await _pumpSession(
      tester,
      repository: repository,
      playbackFactory: factory,
    );
    expect(find.text('Practice paused'), findsOneWidget);
    await tester.tap(find.text('Retry Practice'));
    await tester.pumpAndSettle();
    expect(find.text('Practice paused'), findsOneWidget);
    await tester.tap(find.text('Retry loading'));
    await tester.pumpAndSettle();
    expect(find.text('Fill in the missing word'), findsOneWidget);
    expect(repository.startCalls, 2);
    expect(repository.nextCalls, 2);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('ambiguous Attempt failure pauses instead of offering resubmit', (
    tester,
  ) async {
    final repository = _Repository()
      ..nextResults.add(_active(_cloze))
      ..attemptFailure = const NetworkFailure();
    final factory = _PlaybackFactory();

    final bloc = await _pumpSession(
      tester,
      repository: repository,
      playbackFactory: factory,
    );
    await tester.enterText(find.byType(TextField), 'put it off');
    await tester.pump();
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'put it off',
    );
    expect(
      tester.widget<ElevatedButton>(find.byType(ElevatedButton)).onPressed,
      isNotNull,
    );
    await tester.tap(find.text('Check'));
    await tester.pumpAndSettle();

    expect(bloc.state.attemptOutcomeUnknown, isTrue);
    expect(find.text('Practice paused safely'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);
    expect(
      find.textContaining('could not confirm whether your answer was saved'),
      findsOneWidget,
    );
    expect(repository.attemptCalls, 1);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('unknown activity renders defensively and cannot submit', (
    tester,
  ) async {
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
    final factory = _PlaybackFactory();

    await _pumpSession(
      tester,
      repository: repository,
      playbackFactory: factory,
    );

    expect(find.text('Activity in development'), findsOneWidget);
    expect(find.text('Check'), findsNothing);
    expect(repository.attemptCalls, 0);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'known check runs on its own bloc and shows the server decision',
    (tester) async {
      final repository = _Repository();
      repository.nextResults.add(
        const LearningSessionNext(
          sessionId: 'session-1',
          status: LearningSessionStatus.completed,
          activityCount: 1,
          completedCount: 1,
          known: true,
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: RepositoryProvider<LearningSessionRepository>.value(
            value: repository,
            child: KnownCheckScreen(
              libraryItemId: 'library-1',
              learningObjectId: 'lo-1',
              playbackFactory: _PlaybackFactory(),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(repository.knownChecks, [('library-1', 'lo-1')]);
      expect(repository.startCalls, 0);
      // A completed start still asks the server for its decision.
      expect(repository.nextCalls, 1);
      expect(find.text('Quick check'), findsOneWidget);
      expect(find.text('Marked as known'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'example practice starts from the word id and never claims known',
    (tester) async {
      final repository = _Repository()..sessionFlow = false;
      repository.nextResults.add(
        const LearningSessionNext(
          sessionId: 'session-1',
          status: LearningSessionStatus.completed,
          activityCount: 1,
          completedCount: 1,
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: RepositoryProvider<LearningSessionRepository>.value(
            value: repository,
            child: ExamplePracticeScreen(
              conceptId: 'word-1',
              playbackFactory: _PlaybackFactory(),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(repository.examplePractices, ['word-1']);
      expect(repository.startCalls, 0);
      expect(repository.knownChecks, isEmpty);
      expect(find.text('Practise a word'), findsOneWidget);
      expect(find.text('Practice complete'), findsOneWidget);
      expect(find.text('Marked as known'), findsNothing);
      expect(find.text('Back to my words'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('example practice explains why a word cannot be practised', (
    tester,
  ) async {
    final repository = _Repository()
      ..sessionFlow = false
      ..examplePracticeFailure = const ValidationFailure(
        statusCode: 409,
        detail: {
          'detail': {'code': 'practice_needs_more_words', 'message': 'x'},
        },
      );
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: RepositoryProvider<LearningSessionRepository>.value(
          value: repository,
          child: ExamplePracticeScreen(
            conceptId: 'word-1',
            playbackFactory: _PlaybackFactory(),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('This word cannot be practised yet'), findsOneWidget);
    expect(
      find.text('Save a few more words to practise this one.'),
      findsOneWidget,
    );
    // A word-level conflict is final: nothing to retry.
    expect(find.text('Retry Practice'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('a non-boolean known flag is rejected', () {
    expect(
      () => LearningSessionNext.fromJson({
        'session_id': 's',
        'status': 'completed',
        'activity_count': 1,
        'completed_count': 1,
        'current_activity': null,
        'known': 'yes',
      }),
      throwsFormatException,
    );
  });
}
