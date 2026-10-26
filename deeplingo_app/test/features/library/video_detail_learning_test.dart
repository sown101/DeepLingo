import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/library/presentation/screens/video_detail_screen.dart';
import 'package:deeplingo_app/features/learning_session/application/learning_session_bloc.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_models.dart';
import 'package:deeplingo_app/features/learning_session/domain/learning_session_repository.dart';
import 'package:deeplingo_app/features/learning_session/presentation/learning_session_screen.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'fakes.dart';

GoRouter _router(FakeLibraryRepository repository) => GoRouter(
  initialLocation: '/library/videos/library-1',
  routes: [
    GoRoute(
      path: '/library/videos/:libraryItemId',
      builder: (context, state) => RepositoryProvider<LibraryRepository>.value(
        value: repository,
        child: VideoDetailScreen(
          libraryItemId: state.pathParameters['libraryItemId']!,
        ),
      ),
    ),
    GoRoute(
      path: '/library/videos/:libraryItemId/practice',
      builder: (context, state) => LearningSessionScreen(
        libraryItemId: state.pathParameters['libraryItemId']!,
      ),
    ),
  ],
);

Future<_PracticeRepository> _pumpDetail(
  WidgetTester tester,
  LearningPreparationStatus learningStatus, {
  _PracticeRepository? practiceRepository,
}) async {
  final repository = FakeLibraryRepository()
    ..detailResponses.addAll([
      libraryDetail(
        status: VideoProcessingStatus.ready,
        learningStatus: learningStatus,
      ),
      libraryDetail(
        status: VideoProcessingStatus.ready,
        learningStatus: learningStatus,
      ),
    ]);
  final practice = practiceRepository ?? _PracticeRepository();
  await tester.pumpWidget(
    BlocProvider<LearningSessionBloc>(
      create: (_) => LearningSessionBloc(repository: practice),
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: _router(repository),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return practice;
}

class _PracticeRepository implements LearningSessionRepository {
  int startCalls = 0;
  int nextCalls = 0;

  @override
  Future<LearningSessionSummary> startOrResumeVideoSession(
    String libraryItemId,
  ) async {
    startCalls++;
    return LearningSessionSummary(
      sessionId: 'session-1',
      sessionType: 'practice',
      status: LearningSessionStatus.active,
      created: startCalls == 1,
      activityCount: 2,
      nextSessionActivityId: 'activity-1',
    );
  }

  @override
  Future<LearningSessionSummary> startKnownCheck(
    String libraryItemId,
    String learningObjectId,
  ) => throw UnimplementedError();

  @override
  Future<LearningSessionSummary> startExamplePractice(String conceptId) =>
      throw UnimplementedError();

  @override
  Future<LearningSessionNext> loadNext(String sessionId) async {
    nextCalls++;
    return const LearningSessionNext(
      sessionId: 'session-1',
      status: LearningSessionStatus.active,
      activityCount: 2,
      completedCount: 0,
      currentActivity: ClozeActivity('activity-1', 'en', 'I ______ it off.'),
    );
  }

  @override
  Future<ActivityAttemptReceipt> submitAttempt(
    String sessionActivityId,
    ActivityAnswer answer,
  ) => throw UnimplementedError();

  @override
  Future<ActivityAssessmentFeedback> assessAttempt(String attemptId) =>
      throw UnimplementedError();
}

void main() {
  testWidgets('not-started and processing learning states show preparation', (
    tester,
  ) async {
    for (final status in [
      LearningPreparationStatus.notStarted,
      LearningPreparationStatus.processing,
    ]) {
      await _pumpDetail(tester, status);
      expect(find.text('Preparing learning material.'), findsOneWidget);
      expect(find.text('Practice'), findsNothing);
    }
  });

  testWidgets('no-content and failed preparation never show Practice', (
    tester,
  ) async {
    await _pumpDetail(tester, LearningPreparationStatus.noContent);
    expect(
      find.text('No practice items are available for this video.'),
      findsOneWidget,
    );
    expect(find.text('Practice'), findsNothing);

    await _pumpDetail(tester, LearningPreparationStatus.failed);
    expect(
      find.text(
        'Learning material could not be prepared. Please try again later.',
      ),
      findsOneWidget,
    );
    expect(find.text('Practice'), findsNothing);
  });

  testWidgets(
    'Practice starts authoritatively and resumes same session after leaving',
    (tester) async {
      final practice = await _pumpDetail(
        tester,
        LearningPreparationStatus.ready,
      );
      expect(find.text('Practice'), findsOneWidget);

      await tester.ensureVisible(find.text('Practice'));
      await tester.tap(find.text('Practice'));
      await tester.pumpAndSettle();

      expect(find.text('Fill in the missing word'), findsOneWidget);
      expect(practice.startCalls, 1);
      expect(practice.nextCalls, 1);

      await tester.tap(find.byTooltip('Leave practice'));
      await tester.pumpAndSettle();
      expect(find.text('Leave practice?'), findsOneWidget);
      await tester.tap(find.text('Leave'));
      await tester.pumpAndSettle();
      expect(find.text('Video details'), findsOneWidget);

      await tester.ensureVisible(find.text('Practice'));
      await tester.tap(find.text('Practice'));
      await tester.pumpAndSettle();
      expect(find.text('Fill in the missing word'), findsOneWidget);
      expect(practice.startCalls, 2);
      expect(practice.nextCalls, 2);
    },
  );
}
