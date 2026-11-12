import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/dictation.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:deeplingo_app/features/video/presentation/dictation_panel.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

const _item = '11111111-1111-1111-1111-111111111111';

VideoWorkspace _workspace(int position) =>
    VideoWorkspace(libraryItemId: _item, positionMs: position, region: null);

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

  // The workspace cubit's save timer must be gone before the test body ends.
  void watchTest(
    String name,
    Future<void> Function(WidgetTester tester) body,
  ) => testWidgets(name, (tester) async {
    try {
      await body(tester);
    } finally {
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
    }
  });

  Future<void> mount(
    WidgetTester tester, {
    WatchMode mode = WatchMode.transcript,
  }) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await video.load();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: MultiBlocProvider(
          providers: [
            BlocProvider.value(value: video),
            BlocProvider.value(value: workspace),
          ],
          child: VideoPlayerView(initialMode: mode),
        ),
      ),
    );
    await tester.pump();
  }

  watchTest('continues at the saved position and can start over', (
    tester,
  ) async {
    repository.workspace = _workspace(83000);
    await mount(tester);
    await workspace.load();
    await tester.pump();
    await tester.pump();
    expect(media.sought, const Duration(milliseconds: 83000));
    expect(find.text('Continuing from 01:23'), findsOneWidget);

    await tester.tap(find.byKey(const Key('resume-start-over')));
    await tester.pump();
    expect(media.sought, Duration.zero);
    expect(find.byKey(const Key('resume-note')), findsNothing);
  });

  watchTest('offers the saved position when the learner has already started', (
    tester,
  ) async {
    repository.workspace = _workspace(83000);
    await mount(tester);
    media.update(12000);
    await tester.pump();
    await workspace.load();
    await tester.pump();
    expect(find.text('You were at 01:23'), findsOneWidget);
    expect(media.sought, isNull);

    await tester.tap(find.byKey(const Key('resume-accept')));
    await tester.pump();
    expect(media.sought, const Duration(milliseconds: 83000));
    expect(find.byKey(const Key('resume-note')), findsNothing);
  });

  watchTest('staying where they are keeps the position and hides the offer', (
    tester,
  ) async {
    repository.workspace = _workspace(83000);
    await mount(tester);
    media.update(12000);
    await tester.pump();
    await workspace.load();
    await tester.pump();
    await tester.pump();
    await tester.tap(find.byKey(const Key('resume-decline')));
    await tester.pump();
    expect(media.sought, isNull);
    expect(repository.savedPositions, [12000]);
  });

  watchTest(
    'closing a practice tool returns the player to where the learner was watching',
    (tester) async {
      await mount(tester);
      media.update(5000);
      await tester.pump();
      await tester.tap(find.byKey(const Key('watch-mode-dictation')));
      await tester.pump();
      media.update(1500);
      await tester.pump();
      await tester.tap(find.byKey(const Key('watch-mode-transcript')));
      await tester.pump();
      expect(media.sought, const Duration(milliseconds: 5000));
    },
  );

  watchTest('a checked dictation answer is reported to the practice log', (
    tester,
  ) async {
    await mount(tester);
    await tester.tap(find.byKey(const Key('watch-mode-dictation')));
    await tester.pump();
    await tester.scrollUntilVisible(
      find.byKey(const Key('dictation-start')),
      100,
      scrollable: find
          .descendant(
            of: find.byType(DictationPanel),
            matching: find.byType(Scrollable),
          )
          .first,
    );
    await tester.ensureVisible(find.byKey(const Key('dictation-start')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('dictation-start')));
    await tester.pump();
    media.update(1900);
    await tester.pump();
    for (final word in ['Original', 'sentence', '0']) {
      await tester.tap(
        find.descendant(
          of: find.byKey(const Key('dictation-pool')),
          matching: find.text(word),
        ),
      );
      await tester.pump();
    }
    await tester.ensureVisible(find.byKey(const Key('dictation-check')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('dictation-check')));
    await tester.pump();

    final check = repository.recordedDictations.single;
    expect(check.segmentId, '0');
    expect(check.level, DictationLevel.easy);
    expect(check.answer, 'Original sentence 0');
    expect(check.hintShown, isFalse);
    expect(check.id, matches(RegExp(r'^[0-9a-f-]{36}$')));
  });

  watchTest('a failed practice log never interrupts practice', (tester) async {
    repository.recordError = Exception('offline');
    await mount(tester);
    await tester.tap(find.byKey(const Key('watch-mode-dictation')));
    await tester.pump();
    await tester.scrollUntilVisible(
      find.byKey(const Key('dictation-start')),
      100,
      scrollable: find
          .descendant(
            of: find.byType(DictationPanel),
            matching: find.byType(Scrollable),
          )
          .first,
    );
    await tester.ensureVisible(find.byKey(const Key('dictation-start')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('dictation-start')));
    await tester.pump();
    media.update(1900);
    await tester.pump();
    for (final word in ['Original', 'sentence', '0']) {
      await tester.tap(
        find.descendant(
          of: find.byKey(const Key('dictation-pool')),
          matching: find.text(word),
        ),
      );
      await tester.pump();
    }
    await tester.ensureVisible(find.byKey(const Key('dictation-check')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('dictation-check')));
    await tester.pump();
    expect(find.text('Perfect!'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  watchTest(
    'looking a word up is reported once and does not wait for the log',
    (tester) async {
      await mount(tester);
      final rich = find
          .descendant(
            of: find.byType(OccurrenceText).first,
            matching: find.byType(RichText),
          )
          .first;
      final paragraph = tester.renderObject<RenderParagraph>(rich);
      final boxes = paragraph.getBoxesForSelection(
        const TextSelection(baseOffset: 2, extentOffset: 3),
      );
      await tester.tapAt(paragraph.localToGlobal(boxes.first.toRect().center));
      await tester.pump(const Duration(milliseconds: 50));

      final logged = repository.recordedLookups.single;
      expect(logged.$2, '0');
      expect(logged.$1, matches(RegExp(r'^[0-9a-f-]{36}$')));
      expect(logged.$4, greaterThan(logged.$3));
      expect(media.pauses, greaterThan(0));
    },
  );
}
