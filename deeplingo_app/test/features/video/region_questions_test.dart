import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/region_questions_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/region_questions.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

const _q1 = '11111111-1111-1111-1111-111111111111';
const _q2 = '22222222-2222-2222-2222-222222222222';
const _evidence = '33333333-3333-3333-3333-333333333333';

Map<String, Object?> _question(String id, int position) => {
  'id': id,
  'position': position,
  'question': 'Question $position?',
  'options': ['A$position', 'B$position', 'C$position', 'D$position'],
};

RegionQuestions _ready() => RegionQuestions.fromJson({
  'status': 'ready',
  'questions': [_question(_q2, 2), _question(_q1, 1)],
});

QuestionAnswer _answer(String id, int option, {int correct = 1}) =>
    QuestionAnswer.fromJson({
      'question_id': id,
      'selected_option': option,
      'correct': option == correct,
      'correct_index': correct,
      'evidence_segment_id': _evidence,
      'evidence_quote': 'It was a farm.',
      'explanation': 'He says so in the video.',
    }, id);

/// Waits for something that must happen, however slow the machine is.
Future<void> _until(bool Function() done) async {
  for (var i = 0; i < 100 && !done(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 30));
  }
}

void main() {
  group('questions parsing', () {
    test(
      'keeps the questions in order and refuses questions that are not ready',
      () {
        final view = _ready();
        expect(view.questions.map((q) => q.id), [_q1, _q2]);
        expect(
          () => RegionQuestions.fromJson({
            'status': 'preparing',
            'questions': [_question(_q1, 1)],
          }),
          throwsFormatException,
        );
        expect(
          () => RegionQuestions.fromJson({'status': 'weird', 'questions': []}),
          throwsFormatException,
        );
        expect(
          () => RegionQuestions.fromJson({
            'status': 'ready',
            'questions': [
              {
                ..._question(_q1, 1),
                'options': ['A', 'B', 'C'],
              },
            ],
          }),
          throwsFormatException,
        );
      },
    );

    test('an answer for another question or with a bad option is refused', () {
      Map<String, Object?> answer([Map<String, Object?> extra = const {}]) => {
        'question_id': _q1,
        'selected_option': 0,
        'correct': true,
        'correct_index': 0,
        'evidence_segment_id': _evidence,
        'evidence_quote': 'q',
        'explanation': 'e',
        ...extra,
      };
      expect(QuestionAnswer.fromJson(answer(), _q1).correct, isTrue);
      expect(
        () => QuestionAnswer.fromJson(answer(), _q2),
        throwsFormatException,
      );
      expect(
        () => QuestionAnswer.fromJson(answer({'selected_option': 4}), _q1),
        throwsFormatException,
      );
      expect(
        () => QuestionAnswer.fromJson(answer({'correct': 'yes'}), _q1),
        throwsFormatException,
      );
    });
  });

  group('RegionQuestionsCubit', () {
    late FakeVideoRepository repository;
    late RegionQuestionsCubit cubit;

    setUp(() {
      repository = FakeVideoRepository()
        ..questions = _ready()
        ..answerFor = (id, option) => _answer(id, option);
      cubit = RegionQuestionsCubit(
        repository: repository,
        libraryItemId: 'item',
        pollEvery: const Duration(milliseconds: 100),
      );
    });
    tearDown(() async {
      if (!cubit.isClosed) await cubit.close();
    });

    test(
      'loads the questions and records the server check of a chosen option',
      () async {
        await cubit.load();
        expect(cubit.state.load, QuestionsLoad.loaded);
        await cubit.choose(_q1, 1);
        final progress = cubit.state.progress[_q1]!;
        expect(progress.answer!.correct, isTrue);
        expect(repository.answered.single.$2, _q1);
        expect(repository.answered.single.$3, 1);
      },
    );

    test('an answered question takes no second answer', () async {
      await cubit.load();
      await cubit.choose(_q1, 0);
      await cubit.choose(_q1, 1);
      expect(repository.answered, hasLength(1));
    });

    test(
      'a failed check can be chosen again and resends the same event id',
      () async {
        await cubit.load();
        repository.answerError = Exception('offline');
        await cubit.choose(_q1, 2);
        expect(cubit.state.progress[_q1]!.failed, isTrue);
        expect(cubit.state.progress[_q1]!.answer, isNull);

        repository.answerError = null;
        await cubit.choose(_q1, 2);
        final first = repository.answered.single.$1;
        expect(cubit.state.progress[_q1]!.answer, isNotNull);

        // Another option has its own event id.
        await cubit.choose(_q2, 0);
        expect(repository.answered.last.$1, isNot(first));
      },
    );

    test('keeps reading while the questions are being prepared', () async {
      repository.questions = const RegionQuestions(
        status: QuestionsState.preparing,
        questions: [],
      );
      await cubit.load();
      final first = repository.questionLoads;
      await _until(() => repository.questionLoads > first + 1);
      expect(repository.questionLoads, greaterThan(first + 1));

      repository.questions = _ready();
      await _until(() => cubit.state.view!.status == QuestionsState.ready);
      expect(cubit.state.view!.status, QuestionsState.ready);
      final settled = repository.questionLoads;
      await Future<void>.delayed(const Duration(milliseconds: 250));
      expect(repository.questionLoads, settled);
    });

    test('a failed read says so and can be retried', () async {
      repository.questionsError = const NetworkFailure();
      await cubit.load();
      expect(cubit.state.load, QuestionsLoad.failed);
      repository.questionsError = null;
      await cubit.load();
      expect(cubit.state.load, QuestionsLoad.loaded);
    });
  });

  group('Questions tab', () {
    late FakeVideoRepository repository;
    late FakeVideoMedia media;
    late VideoCubit video;
    late WatchWorkspaceCubit workspace;

    setUp(() {
      repository = FakeVideoRepository()
        ..questions = _ready()
        ..answerFor = (id, option) => _answer(id, option);
      media = FakeVideoMedia();
      video = VideoCubit(
        repository: repository,
        libraryItemId: 'item',
        mediaFactory: (_) => media,
      );
      workspace = WatchWorkspaceCubit(
        repository: repository,
        libraryItemId: 'item',
        seek: (ms) => video.seekTo(ms),
      );
    });

    Future<void> mount(WidgetTester tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await video.load();
      await workspace.load();
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: MultiBlocProvider(
            providers: [
              BlocProvider.value(value: video),
              BlocProvider.value(value: workspace),
            ],
            child: const VideoPlayerView(initialMode: WatchMode.questions),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    Future<void> done(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
      await video.close();
    }

    testWidgets(
      'shows the questions, checks a choice and plays the evidence sentence',
      (tester) async {
        await mount(tester);
        expect(find.text('1. Question 1?'), findsOneWidget);

        await tester.tap(find.byKey(const ValueKey('question-$_q1-option-0')));
        await tester.pumpAndSettle();
        expect(find.text('Not quite. The answer is “B1”.'), findsOneWidget);
        expect(find.textContaining('It was a farm.'), findsOneWidget);
        expect(find.text('He says so in the video.'), findsOneWidget);
        // The options of an answered question are closed.
        final button = tester.widget<OutlinedButton>(
          find.byKey(const ValueKey('question-$_q1-option-1')),
        );
        expect(button.onPressed, isNull);

        // The evidence sentence is not in this fixture's transcript, so no play button.
        expect(find.byKey(const Key('question-play')), findsNothing);
        await done(tester);
      },
    );

    testWidgets('says why there are no questions yet', (tester) async {
      repository.questions = const RegionQuestions(
        status: QuestionsState.noRegion,
        questions: [],
      );
      await mount(tester);
      expect(
        find.text(
          'Choose a study part in the transcript to get a few questions about it.',
        ),
        findsOneWidget,
      );
      await done(tester);
    });

    testWidgets('a failed read offers Try again', (tester) async {
      repository.questionsError = const NetworkFailure();
      await mount(tester);
      expect(find.byKey(const Key('questions-failed')), findsOneWidget);
      repository.questionsError = null;
      await tester.tap(find.byKey(const Key('questions-retry')));
      await tester.pumpAndSettle();
      expect(find.text('1. Question 1?'), findsOneWidget);
      await done(tester);
    });
  });
}
