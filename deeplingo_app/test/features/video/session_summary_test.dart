import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/session_summary.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

const _a = '22222222-2222-2222-2222-222222222222';
const _b = '33333333-3333-3333-3333-333333333333';

Map<String, Object?> _part(int start, int end) => {
  'start_segment_id': _a,
  'end_segment_id': _b,
  'start_ms': start,
  'end_ms': end,
  'segment_count': 3,
};

Map<String, Object?> _raw(String id, {Object? next}) => {
  'id': id,
  'part': _part(2000, 8000),
  'dictation_sentences': 2,
  'dictation_words_right': 5,
  'dictation_words_total': 6,
  'dictation_hints': 1,
  'shadowing_sentences': 1,
  'questions_answered': 3,
  'questions_right': 2,
  'lookups': 4,
  'looked_up': ['tea', 'bank'],
  'companion_turns': 0,
  'completed': false,
  'next_part': next,
};

void main() {
  group('summary parsing', () {
    test(
      'lists one line per thing practised and nothing for what was not used',
      () {
        final summary = SessionSummary.fromJson(
          _raw('44444444-4444-4444-4444-444444444444'),
          '44444444-4444-4444-4444-444444444444',
        );
        expect(summary.lines, [
          'Dictation: 2 sentences, 5 of 6 words right, 1 hint',
          'Shadowing: 1 sentence',
          'Questions: 2 of 3 right',
          'Looked up: tea, bank',
        ]);
        final quiet = SessionSummary.fromJson({
          'id': '55555555-5555-5555-5555-555555555555',
          'part': _part(0, 1000),
        }, '55555555-5555-5555-5555-555555555555');
        expect(quiet.lines, isEmpty);
      },
    );

    test(
      'a summary for another request, a bad part or a bad count is refused',
      () {
        expect(
          () => SessionSummary.fromJson(_raw(_a), _b),
          throwsFormatException,
        );
        expect(
          () => SessionSummary.fromJson({..._raw(_a), 'part': _part(5, 5)}, _a),
          throwsFormatException,
        );
        expect(
          () => SessionSummary.fromJson({..._raw(_a), 'lookups': -1}, _a),
          throwsFormatException,
        );
      },
    );
  });

  group('Finish', () {
    late FakeVideoRepository repository;
    late FakeVideoMedia media;
    late VideoCubit video;
    late WatchWorkspaceCubit workspace;

    setUp(() {
      repository = FakeVideoRepository()
        ..summaryFor = (id) =>
            SessionSummary.fromJson(_raw(id, next: _part(8000, 14000)), id);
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

    testWidgets('pauses, shows what was practised and studies the next part', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      repository.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          for (final (i, id) in [_a, 'mid', _b].indexed)
            TranscriptSegmentView(
              id: id,
              sequence: i + 1,
              text: 'Sentence $i',
              startMs: 2000 + i * 2000,
              endMs: 4000 + i * 2000,
            ),
        ],
      );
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
      // Without a part there is nothing to finish.
      expect(find.byKey(const Key('region-finish')), findsNothing);
      await workspace.saveRegion(_a, _b);
      await tester.pump();
      await tester.pump();

      await tester.tap(find.byKey(const Key('region-finish')));
      await tester.pumpAndSettle();
      expect(media.pauses, greaterThan(0));
      expect(find.text('You practised 00:02–00:08'), findsOneWidget);
      expect(find.text('• Questions: 2 of 3 right'), findsOneWidget);
      expect(repository.summaryIds, hasLength(1));

      await tester.tap(find.byKey(const Key('summary-next')));
      await tester.pumpAndSettle();
      // The next part is saved by its segment ids and the video moves to its start.
      expect(repository.savedRegions.last, (_a, _b));
      expect(find.byKey(const Key('session-summary')), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
      await video.close();
    });

    test('a failed summary is asked again with the same id', () async {
      await workspace.load();
      repository.summaryError = const NetworkFailure();
      await workspace.finish();
      expect(
        workspace.state.finishError,
        'We could not make your summary. Please try again.',
      );
      repository.summaryError = null;
      await workspace.finish();
      expect(repository.summaryIds, hasLength(2));
      expect(repository.summaryIds.first, repository.summaryIds.last);
      expect(workspace.state.summary, isNotNull);

      // A finished summary is a new request next time.
      await workspace.finish();
      expect(repository.summaryIds.last, isNot(repository.summaryIds.first));
      await workspace.close();
    });

    test(
      'says to choose a part when the server has none to summarize',
      () async {
        repository.summaryError = const ValidationFailure(
          statusCode: 409,
          detail: {
            'detail': {'code': 'no_study_part'},
          },
        );
        await workspace.finish();
        expect(
          workspace.state.finishError,
          'Choose a part of the video first.',
        );
        await workspace.close();
      },
    );
  });
}
