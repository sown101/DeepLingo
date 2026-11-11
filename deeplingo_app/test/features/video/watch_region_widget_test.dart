import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

RegionPreparation _prep(
  RegionPreparationState status, {
  bool retryable = false,
  DateTime? resetAt,
}) => RegionPreparation(
  status: status,
  usableCount: 0,
  retryable: retryable,
  resetAt: resetAt,
);

void main() {
  late FakeVideoRepository repository;
  late FakeVideoMedia media;
  late VideoCubit video;
  late WatchWorkspaceCubit workspace;

  setUp(() {
    repository = FakeVideoRepository();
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
  tearDown(() async {
    if (!video.isClosed) await video.close();
    if (!workspace.isClosed) await workspace.close();
  });

  void regionTest(
    String name,
    Future<void> Function(WidgetTester tester) body,
  ) => testWidgets(name, (tester) async {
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
          child: const VideoPlayerView(),
        ),
      ),
    );
    await tester.pump();
    await tester.pump();
    try {
      await body(tester);
    } finally {
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
    }
  });

  regionTest('without a part it asks the learner to choose one', (
    tester,
  ) async {
    expect(find.text('Choose a few sentences to study.'), findsOneWidget);
    expect(find.byKey(const Key('region-choose')), findsOneWidget);
  });

  regionTest(
    'choosing the first and then the last sentence saves the part in order',
    (tester) async {
      await tester.tap(find.byKey(const Key('region-choose')));
      await tester.pump();
      expect(
        find.text('Choose the first sentence of the part.'),
        findsOneWidget,
      );

      // The later sentence first: the part is still saved first-to-last.
      await tester.tap(find.byKey(const ValueKey('segment-2')));
      await tester.pump();
      expect(
        find.text('Now choose the last sentence of the part.'),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const ValueKey('segment-0')));
      await tester.pump();
      await tester.pump();

      expect(repository.savedRegions, [('0', '2')]);
      expect(find.byKey(const Key('region-picking-hint')), findsNothing);
      expect(find.textContaining('Study part'), findsOneWidget);
      expect(find.textContaining('00:00–00:06 · 3 sentences'), findsOneWidget);
      expect(media.sought, Duration.zero);
      expect(media.plays, 1);
      expect(repository.lookups, isEmpty);
    },
  );

  regionTest('cancelling leaves the part as it was', (tester) async {
    await tester.tap(find.byKey(const Key('region-choose')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('region-cancel')));
    await tester.pump();
    expect(repository.savedRegions, isEmpty);
    expect(find.byKey(const Key('region-choose')), findsOneWidget);
  });

  regionTest('a refused part says why and can be chosen again', (tester) async {
    repository.saveError = const ValidationFailure(
      statusCode: 422,
      detail: {
        'detail': {'code': 'region_invalid'},
      },
    );
    await tester.tap(find.byKey(const Key('region-choose')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('segment-0')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('segment-1')));
    await tester.pump();
    await tester.pump();
    expect(
      find.text(
        'That part is too long. Choose up to 40 sentences (about 5 minutes).',
      ),
      findsOneWidget,
    );
    expect(find.text('Choose the first sentence of the part.'), findsOneWidget);

    repository.saveError = Exception('offline');
    await tester.tap(find.byKey(const ValueKey('segment-0')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('segment-1')));
    await tester.pump();
    await tester.pump();
    expect(
      find.text('We could not save your part. Please try again.'),
      findsOneWidget,
    );
  });

  regionTest(
    'manual selection plays from the part start without a separate button',
    (tester) async {
      await tester.tap(find.byKey(const Key('region-choose')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('segment-1')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('segment-1')));
      await tester.pump();
      await tester.pump();
      expect(repository.savedRegions, [('1', '1')]);
      expect(find.byKey(const Key('region-play')), findsNothing);
      expect(media.sought, const Duration(milliseconds: 2000));
      expect(media.plays, 1);
    },
  );

  regionTest('shows how far the words of the part are prepared', (
    tester,
  ) async {
    for (final (status, text) in [
      (RegionPreparationState.processing, '· Preparing words for this part…'),
      (RegionPreparationState.ready, '· Words ready'),
      (RegionPreparationState.noContent, '· No new words to learn here'),
      (
        RegionPreparationState.failed,
        '· We could not prepare words for this part.',
      ),
    ]) {
      repository.preparationAfterSave = _prep(status);
      await workspace.saveRegion('1', '3');
      await tester.pump();
      await tester.pump();
      expect(find.textContaining(text), findsOneWidget, reason: status.name);
    }
  });

  regionTest('a failed preparation that can be retried offers Try again', (
    tester,
  ) async {
    repository.preparationAfterSave = _prep(
      RegionPreparationState.failed,
      retryable: true,
    );
    await workspace.saveRegion('1', '3');
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('region-retry')), findsOneWidget);

    repository.preparationAfterSave = _prep(RegionPreparationState.processing);
    await tester.tap(find.byKey(const Key('region-retry')));
    await tester.pump();
    await tester.pump();
    expect(repository.savedRegions, [('1', '3'), ('1', '3')]);
    expect(find.byKey(const Key('region-retry')), findsNothing);

    // A failure that the server says cannot be retried shows no button.
    repository.preparationAfterSave = _prep(RegionPreparationState.failed);
    await workspace.saveRegion('1', '3');
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('region-retry')), findsNothing);
  });

  regionTest(
    'practice tools use the study part, or the whole video without one',
    (tester) async {
      await tester.tap(find.byKey(const Key('watch-mode-dictation')));
      await tester.pump();
      expect(find.text('Practising the whole video'), findsOneWidget);
      await tester.tap(find.byKey(const Key('watch-mode-transcript')));
      await tester.pump();

      await workspace.saveRegion('1', '3');
      await tester.pump();
      await tester.pump();
      await tester.tap(find.byKey(const Key('watch-mode-dictation')));
      await tester.pump();
      expect(find.text('Practising your study part'), findsOneWidget);
      // The panel is built for this part, so a new part starts a new practice.
      expect(find.byKey(const ValueKey('watch-dictation-1-3')), findsOneWidget);
    },
  );
}
