import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/presentation/dictation_panel.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';

import 'video_fakes.dart';

void main() {
  late FakeVideoRepository repository;
  late FakeVideoMedia media;
  late VideoCubit cubit;
  late WatchWorkspaceCubit workspace;
  setUp(() {
    repository = FakeVideoRepository();
    media = FakeVideoMedia();
    cubit = VideoCubit(
      repository: repository,
      libraryItemId: 'item',
      mediaFactory: (_) => media,
    );
    workspace = WatchWorkspaceCubit(
      repository: repository,
      libraryItemId: 'item',
      seek: (ms) => cubit.seekTo(ms),
    );
  });
  tearDown(() async {
    if (!cubit.isClosed) await cubit.close();
    if (!workspace.isClosed) await workspace.close();
  });
  Future<void> mount(WidgetTester tester, {bool load = true}) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    if (load) await cubit.load();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: MultiBlocProvider(
          providers: [
            BlocProvider.value(value: cubit),
            BlocProvider.value(value: workspace),
          ],
          child: const VideoPlayerView(),
        ),
      ),
    );
    await tester.pump();
  }

  testWidgets(
    'renders, highlights actual time, seeks and toggles support text',
    (tester) async {
      await mount(tester);
      expect(find.text('Everyday Japanese'), findsOneWidget);
      expect(find.text('Translation 0'), findsOneWidget);
      expect(find.text('Reading 0'), findsNothing);
      final initial = tester
          .widget<Material>(find.byKey(const ValueKey('segment-0')))
          .color;
      media.update(2300);
      await tester.pumpAndSettle();
      expect(
        tester.widget<Material>(find.byKey(const ValueKey('segment-0'))).color,
        isNot(initial),
      );
      // Words are tappable for lookups; the row's timestamp seeks the video.
      await tester.tap(find.text('0:02'));
      expect(media.sought, const Duration(seconds: 2));
      await tester.tap(find.byKey(const Key('segment-menu-0')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('transcript-translation')));
      await tester.pumpAndSettle();
      expect(find.text('Translation 0'), findsNothing);
      await tester.tap(find.byKey(const Key('segment-menu-0')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('transcript-romanization')));
      await tester.pumpAndSettle();
      expect(find.text('Reading 0'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'dictation mode plays one sentence on the same player and checks it',
    (tester) async {
      await mount(tester);
      await tester.tap(find.byKey(const Key('watch-mode-dictation')));
      await tester.pump();
      expect(find.byKey(const Key('transcript-follow')), findsNothing);
      await tester.tap(find.text('0.75×'));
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
      expect(media.rate, .75);
      expect(media.sought, Duration.zero);
      expect(media.plays, 1);
      expect(find.text('Listening…'), findsOneWidget);

      // The clip pauses just before the sentence end and the answer opens.
      final pauses = media.pauses;
      media.update(1900);
      await tester.pump();
      expect(media.pauses, pauses + 1);
      expect(find.text('Listen again'), findsOneWidget);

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
      expect(find.text('Translation 0'), findsOneWidget);

      await tester.tap(find.byKey(const Key('watch-mode-transcript')));
      await tester.pump();
      expect(media.rate, 1);
      expect(find.byKey(const ValueKey('segment-0')), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  test('watch mode comes from the route query', () {
    expect(WatchMode.parse('dictation'), WatchMode.dictation);
    expect(WatchMode.parse('shadowing'), WatchMode.shadowing);
    expect(WatchMode.parse('anything'), WatchMode.transcript);
    expect(WatchMode.parse(null), WatchMode.transcript);
  });

  testWidgets('active segment and trusted occurrence emphasis coexist', (
    tester,
  ) async {
    repository.transcript = VideoTranscript(
      libraryItemId: 'item',
      segments: [
        const TranscriptSegmentView(
          id: 'annotated',
          sequence: 1,
          text: 'I put it off, then put it off again.',
          startMs: 0,
          endMs: 2000,
          translation: 'Translation 0',
          romanization: 'Reading 0',
          learningObjects: [
            TranscriptOccurrence(
              learningObjectId: 'lo-1',
              startCodepoint: 2,
              endCodepoint: 12,
            ),
            TranscriptOccurrence(
              learningObjectId: 'lo-2',
              startCodepoint: 19,
              endCodepoint: 29,
            ),
          ],
        ),
      ],
    );
    await mount(tester);
    media.update(500);
    await tester.pumpAndSettle();
    expect(cubit.state.activeIndex, 0);
    expect(find.byType(OccurrenceText), findsOneWidget);
    expect(find.text('Translation 0'), findsOneWidget);
    await tester.tap(find.byKey(const Key('segment-menu-0')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('transcript-romanization')));
    await tester.pumpAndSettle();
    expect(find.text('Reading 0'), findsOneWidget);
    await tester.tap(find.text('0:00'));
    expect(media.sought, Duration.zero);
    expect(tester.takeException(), isNull);
  });
  testWidgets('manual scrolling suspends follow; explicit follow catches up', (
    tester,
  ) async {
    await mount(tester);
    media.update(500);
    await tester.pumpAndSettle();
    await tester.drag(find.text('Original sentence 1'), const Offset(0, -160));
    await tester.pumpAndSettle();
    expect(cubit.state.follow, isFalse);
    media.update(40000);
    await tester.pumpAndSettle();
    expect(find.text('Original sentence 20'), findsNothing);
    await tester.tap(
      find
          .byWidgetPredicate(
            (widget) =>
                widget is IconButton &&
                widget.tooltip ==
                    MaterialLocalizations.of(
                      tester.element(find.byType(VideoPlayerView)),
                    ).moreButtonTooltip,
          )
          .hitTestable()
          .first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('transcript-follow')));
    await tester.pumpAndSettle();
    expect(find.text('Original sentence 20'), findsOneWidget);
    expect(cubit.state.follow, isTrue);
  });
  testWidgets('loading video and transcript independently', (tester) async {
    await mount(tester, load: false);
    expect(find.text('Loading video…'), findsOneWidget);
    expect(find.text('Loading transcript…'), findsOneWidget);
  });
  testWidgets('safe errors and transcript retry leave usable video', (
    tester,
  ) async {
    repository.transcriptError = const NetworkFailure();
    await mount(tester);
    expect(find.text('Transcript unavailable'), findsOneWidget);
    expect(find.byIcon(Icons.play_circle_outline), findsOneWidget);
    media.update(0, VideoMediaStatus.error);
    await tester.pumpAndSettle();
    expect(find.text('Video is temporarily unavailable.'), findsOneWidget);
    expect(find.text('Retry video'), findsOneWidget);
  });
  testWidgets('landscape and large text remain bounded', (tester) async {
    await mount(tester);
    tester.view.physicalSize = const Size(844, 390);
    tester.platformDispatcher.textScaleFactorTestValue = 1.5;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
  testWidgets('app lifecycle pauses and does not autoplay on resume', (
    tester,
  ) async {
    await mount(tester);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump();
    expect(media.pauses, greaterThan(0));
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(media.plays, 0);
  });
}
