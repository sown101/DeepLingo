import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/library/presentation/screens/video_detail_screen.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../video/video_fakes.dart';
import 'fakes.dart';

GoRouter _router(FakeLibraryRepository repository, [VideoRepository? videos]) =>
    GoRouter(
      initialLocation: '/library/videos/library-1',
      routes: [
        GoRoute(
          path: '/library/videos/:libraryItemId',
          builder: (context, state) => MultiRepositoryProvider(
            providers: [
              RepositoryProvider<LibraryRepository>.value(value: repository),
              if (videos != null)
                RepositoryProvider<VideoRepository>.value(value: videos),
            ],
            child: VideoDetailScreen(
              libraryItemId: state.pathParameters['libraryItemId']!,
            ),
          ),
        ),
      ],
    );

Future<void> _pumpDetail(
  WidgetTester tester,
  LearningPreparationStatus learningStatus, {
  VideoRepository? videos,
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
  await tester.pumpWidget(
    MaterialApp.router(
      theme: AppTheme.lightTheme,
      routerConfig: _router(repository, videos),
    ),
  );
  await tester.pumpAndSettle();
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
    'a ready video offers Watch, Dictation and Shadowing and no video Practice',
    (tester) async {
      await _pumpDetail(tester, LearningPreparationStatus.ready);
      for (final action in ['Watch', 'Dictation', 'Shadowing']) {
        expect(find.text(action), findsOneWidget, reason: action);
      }
      // The server no longer builds video practice sessions; words go to Quick review.
      expect(find.text('Practice'), findsNothing);
    },
  );

  testWidgets('offers to continue where the learner stopped', (tester) async {
    final videos = FakeVideoRepository()
      ..workspace = const VideoWorkspace(
        libraryItemId: 'library-1',
        positionMs: 83000,
        region: null,
      );
    await _pumpDetail(tester, LearningPreparationStatus.ready, videos: videos);
    await tester.pumpAndSettle();
    expect(find.text('Continue 01:23'), findsOneWidget);
    expect(find.text('Pick up where you left off'), findsOneWidget);
    expect(find.text('Watch'), findsNothing);
  });

  testWidgets('a failed position read leaves the plain Watch action', (
    tester,
  ) async {
    final videos = FakeVideoRepository()..workspaceError = Exception('offline');
    await _pumpDetail(tester, LearningPreparationStatus.ready, videos: videos);
    await tester.pumpAndSettle();
    expect(find.text('Watch'), findsOneWidget);
    expect(find.text('With an interactive transcript'), findsOneWidget);
  });
}
