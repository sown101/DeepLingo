import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/review/application/dictation_playback_controller.dart';
import 'package:deeplingo_app/features/review/application/review_bloc.dart';
import 'package:deeplingo_app/features/review/domain/activity_execution.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:deeplingo_app/features/review/presentation/screens/review_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

class _Repository implements ReviewRepository {
  _Repository(this.activity, {this.correct = false, this.feedback});

  final ActivityExecution activity;
  final bool correct;
  final ReviewAssessmentFeedback? feedback;
  ReviewAnswer? submitted;

  @override
  Future<ReviewAssessmentFeedback> assessAttempt(String attemptId) async =>
      feedback ??
      ReviewAssessmentFeedback(
        outcome: correct
            ? ReviewAssessmentOutcome.correct
            : ReviewAssessmentOutcome.incorrect,
        correct: correct,
        score: correct ? 1 : 0,
        feedbackText: correct ? 'Correct.' : 'Not quite.',
      );

  @override
  Future<ReviewSessionSnapshot> getNextActivity(String sessionId) async =>
      const ReviewSessionSnapshot(
        status: ReviewSessionStatus.completed,
        sessionId: 'session-1',
        progress: ReviewProgress(total: 1, completed: 1, remaining: 0),
      );

  @override
  Future<ReviewSessionSnapshot> getSessionState(String sessionId) =>
      startOrResume();

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async =>
      const ReviewQueuePreview(
        availableCount: 1,
        dueCount: 1,
        overdueCount: 0,
        newCount: 0,
      );

  @override
  Future<ReviewSessionSnapshot> startOrResume({int maxItems = 10}) async =>
      ReviewSessionSnapshot(
        status: ReviewSessionStatus.active,
        sessionId: 'session-1',
        progress: const ReviewProgress(
          total: 1,
          completed: 0,
          remaining: 1,
          currentPosition: 1,
        ),
        currentActivity: activity,
      );

  @override
  Future<AttemptReceipt> submitAttempt(
    String sessionActivityId,
    ReviewAnswer answer,
  ) async {
    submitted = answer;
    return const AttemptReceipt(attemptId: 'attempt-1');
  }

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) => null;
}

class _Playback extends ChangeNotifier implements DictationPlaybackController {
  int plays = 0;
  int pauses = 0;
  int replays = 0;

  @override
  DictationPlaybackSnapshot snapshot = const DictationPlaybackSnapshot(
    status: DictationPlaybackStatus.ready,
    current: Duration.zero,
    duration: Duration(milliseconds: 2500),
  );

  @override
  Widget buildHost() => const SizedBox.shrink();

  @override
  Future<void> pause() async {
    pauses++;
    snapshot = DictationPlaybackSnapshot(
      status: DictationPlaybackStatus.paused,
      current: snapshot.current,
      duration: snapshot.duration,
    );
    notifyListeners();
  }

  @override
  Future<void> play() async {
    plays++;
    snapshot = DictationPlaybackSnapshot(
      status: DictationPlaybackStatus.playing,
      current: snapshot.current,
      duration: snapshot.duration,
    );
    notifyListeners();
  }

  @override
  Future<void> replay() async {
    replays++;
  }
}

class _PlaybackFactory implements DictationPlaybackControllerFactory {
  final playback = _Playback();

  @override
  DictationPlaybackController create(SourceMediaWindow window) => playback;
}

Future<(ReviewBloc, _Repository)> _pump(
  WidgetTester tester,
  ActivityExecution activity, {
  DictationPlaybackControllerFactory? playbackFactory,
  bool correct = false,
  ReviewAssessmentFeedback? feedback,
}) async {
  final repository = _Repository(
    activity,
    correct: correct,
    feedback: feedback,
  );
  final bloc = ReviewBloc(repository: repository);
  await tester.pumpWidget(
    BlocProvider<ReviewBloc>.value(
      value: bloc,
      child: MaterialApp(
        theme: AppTheme.lightTheme,
        home: ReviewScreen(
          playbackFactory: playbackFactory ?? _PlaybackFactory(),
        ),
      ),
    ),
  );
  await tester.tap(find.text('Start Review Session'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  return (bloc, repository);
}

void main() {
  testWidgets('MCQ selection submits to Bloc and uses server feedback', (
    tester,
  ) async {
    final result = await _pump(
      tester,
      const McqActivity('mcq-1', 'ja', 'Meaning?', ['a', 'b', 'c', 'd']),
      correct: false,
    );

    await tester.tap(find.text('b'));
    await tester.pump();
    await tester.tap(find.text('Check'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect((result.$2.submitted as McqAnswer).selectedOption, 1);
    expect(find.text('Incorrect'), findsOneWidget);
    expect(find.text('Not quite.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(result.$1.close);
  });

  testWidgets('CLOZE input submits learner text and shows backend fixture', (
    tester,
  ) async {
    final result = await _pump(
      tester,
      const ClozeActivity('cloze-1', 'ja', 'A ___ sentence.'),
      correct: true,
    );

    await tester.enterText(find.byType(TextField), 'complete');
    await tester.pump();
    await tester.tap(find.text('Check'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect((result.$2.submitted as TextAnswer).text, 'complete');
    expect(find.text('Correct'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(result.$1.close);
  });

  testWidgets(
    'DICTATION wires play replay text and submit without timestamps',
    (tester) async {
      final factory = _PlaybackFactory();
      final result = await _pump(
        tester,
        const DictationActivity(
          'dictation-1',
          'ja',
          prompt: 'Type what you hear.',
          audio: SourceMediaWindow(
            provider: 'youtube',
            externalVideoId: 'video-id',
            startMs: 1000,
            endMs: 3500,
          ),
        ),
        playbackFactory: factory,
      );

      // The visible player sits above the controls in the card.
      expect(find.byKey(const Key('dictation-player-host')), findsOneWidget);
      await tester.ensureVisible(find.byIcon(Icons.play_arrow_rounded));
      await tester.tap(find.byIcon(Icons.play_arrow_rounded));
      await tester.pump();
      await tester.ensureVisible(find.byIcon(Icons.replay_rounded));
      await tester.tap(find.byIcon(Icons.replay_rounded));
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      await tester.enterText(find.byType(TextField), 'heard text');
      await tester.pump();
      await tester.tap(find.text('Check'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(factory.playback.plays, 1);
      expect(factory.playback.pauses, 1);
      expect(factory.playback.replays, 1);
      expect((result.$2.submitted as TextAnswer).toJson(), {
        'text': 'heard text',
      });
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(result.$1.close);
    },
  );

  testWidgets(
    'TRANSLATION submits trimmed text and shows uncertain feedback safely',
    (tester) async {
      final result = await _pump(
        tester,
        const TranslationActivity(
          'translation-1',
          'en',
          instruction:
              'Translate the highlighted expression as it is used here.',
          sourceText: 'I kept putting it off.',
          targetText: 'putting it off',
          responseLanguage: 'vi',
        ),
        feedback: const ReviewAssessmentFeedback(
          outcome: ReviewAssessmentOutcome.uncertain,
          correct: null,
          score: null,
          feedbackText: 'Unable to assess confidently — try again.',
        ),
      );

      expect(find.text('Answer in Vietnamese'), findsOneWidget);
      final check = tester.widget<ElevatedButton>(find.byType(ElevatedButton));
      expect(check.onPressed, isNull);
      await tester.enterText(find.byType(TextField), '  trì hoãn việc đó  ');
      await tester.pump();
      await tester.tap(find.text('Check'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect((result.$2.submitted as TextAnswer).toJson(), {
        'text': 'trì hoãn việc đó',
      });
      expect(find.text('Unable to assess'), findsOneWidget);
      expect(find.text('Incorrect'), findsNothing);
      expect(find.text('Correct'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(result.$1.close);
    },
  );

  testWidgets(
    'SENTENCE_BUILD requires non-empty text and submits text only for semantic grading',
    (tester) async {
      final result = await _pump(
        tester,
        const SentenceBuildActivity(
          'sentence-build-1',
          'en',
          instruction: 'Write your own sentence using the expression below.',
          targetExpression: 'put something off',
          meaningHint: 'to delay doing something',
          responseLanguage: 'en',
        ),
        feedback: const ReviewAssessmentFeedback(
          outcome: ReviewAssessmentOutcome.partial,
          correct: false,
          score: 0.5,
          feedbackText: 'Partly correct.',
        ),
      );

      expect(find.text('put something off'), findsOneWidget);
      expect(find.text('to delay doing something'), findsOneWidget);
      expect(find.text('Write your sentence in English'), findsOneWidget);
      expect(
        tester.widget<ElevatedButton>(find.byType(ElevatedButton)).onPressed,
        isNull,
      );
      await tester.enterText(find.byType(TextField), '  I delayed the task.  ');
      await tester.pump();
      await tester.tap(find.text('Check'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect((result.$2.submitted as TextAnswer).toJson(), {
        'text': 'I delayed the task.',
      });
      expect(find.text('Partly correct'), findsWidgets);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(result.$1.close);
    },
  );
}
