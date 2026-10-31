import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

const _item = '11111111-1111-1111-1111-111111111111';
const _a = '22222222-2222-2222-2222-222222222222';
const _b = '33333333-3333-3333-3333-333333333333';
const _transcript = '44444444-4444-4444-4444-444444444444';

Map<String, Object?> _region({Object? preparation}) => {
  'transcript_id': _transcript,
  'start_segment_id': _a,
  'end_segment_id': _b,
  'start_ms': 2000,
  'end_ms': 9000,
  'segment_count': 3,
  'preparation': ?preparation,
};

VideoWorkspace _workspace({int? position, bool region = false}) =>
    VideoWorkspace.fromJson({
      'library_item_id': _item,
      'position_ms': position,
      'region': region ? _region() : null,
    }, _item);

void main() {
  group('workspace parsing', () {
    test('accepts the server shape with a study part and its preparation', () {
      final workspace = VideoWorkspace.fromJson({
        'library_item_id': _item.toUpperCase(),
        'position_ms': 61000,
        'region': _region(
          preparation: {
            'status': 'processing',
            'usable_count': 0,
            'retryable': false,
            'reset_at': null,
            'questions_status': null,
          },
        ),
      }, _item);
      expect(workspace.positionMs, 61000);
      expect(workspace.region!.segmentCount, 3);
      expect(workspace.region!.preparation!.inProgress, isTrue);
      expect(formatClock(61000), '01:01');
      expect(formatClock(3725000), '1:02:05');
    });

    test(
      'refuses another item, a bad id, an empty part and an unknown status',
      () {
        Map<String, Object?> base() => {
          'library_item_id': _item,
          'position_ms': null,
          'region': null,
        };
        expect(
          () => VideoWorkspace.fromJson({
            ...base(),
            'library_item_id': _a,
          }, _item),
          throwsFormatException,
        );
        expect(
          () =>
              VideoWorkspace.fromJson({...base(), 'library_item_id': 'x'}, 'x'),
          throwsFormatException,
        );
        expect(
          () => VideoWorkspace.fromJson({...base(), 'position_ms': -1}, _item),
          throwsFormatException,
        );
        expect(
          () => VideoWorkspace.fromJson({
            ...base(),
            'region': {..._region(), 'end_ms': 2000},
          }, _item),
          throwsFormatException,
        );
        expect(
          () => VideoWorkspace.fromJson({
            ...base(),
            'region': _region(
              preparation: {
                'status': 'sleeping',
                'usable_count': 0,
                'retryable': false,
              },
            ),
          }, _item),
          throwsFormatException,
        );
      },
    );

    test('the part is the sentences between its two ids, or nothing', () {
      final segments = [
        for (var i = 0; i < 5; i++) segment(i, i * 1000, (i + 1) * 1000),
      ];
      // Segment ids in this fixture are not UUIDs, so build the part by hand.
      final part = StudyRegion(
        transcriptId: _transcript,
        startSegmentId: '1',
        endSegmentId: '3',
        startMs: 1000,
        endMs: 4000,
        segmentCount: 3,
      );
      expect(regionSegments(segments, part).map((s) => s.id), ['1', '2', '3']);
      expect(
        regionSegments(
          segments,
          StudyRegion(
            transcriptId: _transcript,
            startSegmentId: '3',
            endSegmentId: '1',
            startMs: 0,
            endMs: 1,
            segmentCount: 1,
          ),
        ),
        isEmpty,
      );
      expect(regionSegments(segments, null), isEmpty);
    });
  });

  group('WatchWorkspaceCubit', () {
    late FakeVideoRepository repository;
    late List<int> seeks;
    final open = <WatchWorkspaceCubit>[];

    // Short real timers; every check waits several times longer than the interval it tests.
    WatchWorkspaceCubit build({int? contextMs}) {
      final cubit = WatchWorkspaceCubit(
        repository: repository,
        libraryItemId: _item,
        contextMs: contextMs,
        seek: seeks.add,
        saveEvery: const Duration(milliseconds: 150),
        retryEvery: const Duration(milliseconds: 150),
        pollEvery: const Duration(milliseconds: 150),
      );
      open.add(cubit);
      return cubit;
    }

    Future<void> settle() =>
        Future<void>.delayed(const Duration(milliseconds: 30));
    Future<void> longer() =>
        Future<void>.delayed(const Duration(milliseconds: 450));

    /// Waits for something that must happen, however slow the machine is.
    Future<void> until(bool Function() done) async {
      for (var i = 0; i < 100 && !done(); i++) {
        await Future<void>.delayed(const Duration(milliseconds: 30));
      }
    }

    setUp(() {
      repository = FakeVideoRepository();
      seeks = [];
    });
    tearDown(() async {
      for (final cubit in open) {
        if (!cubit.isClosed) await cubit.close();
      }
      open.clear();
    });

    test(
      'resumes at the saved position when the learner has not started yet',
      () async {
        repository.workspace = _workspace(position: 83000);
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 0, playing: false, ready: true);
        expect(seeks, [83000]);
        expect(cubit.state.resumedAt, 83000);
        expect(cubit.state.offeredAt, isNull);
      },
    );

    test('offers the saved position once the learner has started, and moves only when asked', () async {
      repository.workspace = _workspace(position: 83000);
      final cubit = build()..load();
      await settle();
      cubit.playback(positionMs: 12000, playing: true, ready: true);
      expect(seeks, isEmpty);
      expect(cubit.state.offeredAt, 83000);
      cubit.acceptOffer();
      expect(seeks, [83000]);
      expect(cubit.state.offeredAt, isNull);
    });

    test(
      'declining the offer keeps watching and saves where the learner is',
      () async {
        repository.workspace = _workspace(position: 83000);
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 12000, playing: true, ready: true);
        cubit.declineOffer();
        await settle();
        expect(seeks, isEmpty);
        expect(repository.savedPositions, [12000]);
      },
    );

    test(
      'a position within a second of the saved one is not offered',
      () async {
        repository.workspace = _workspace(position: 83000);
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 83400, playing: true, ready: true);
        expect(cubit.state.offeredAt, isNull);
        expect(cubit.state.resumedAt, isNull);
      },
    );

    test(
      'a link with a start time opens there instead of at the saved position',
      () async {
        repository.workspace = _workspace(position: 83000);
        final cubit = build(contextMs: 5000)..load();
        await settle();
        cubit.playback(positionMs: 0, playing: false, ready: true);
        expect(seeks, [5000]);
      },
    );

    test('nothing is decided or saved before the video is ready', () async {
      repository.workspace = _workspace(position: 83000);
      final cubit = build()..load();
      await settle();
      cubit.playback(positionMs: 0, playing: false, ready: false);
      await longer();
      expect(seeks, isEmpty);
      expect(repository.savedPositions, isEmpty);
      cubit.playback(positionMs: 0, playing: false, ready: true);
      expect(seeks, [83000]);
    });

    test(
      'a failed read never overwrites the saved position and is retried',
      () async {
        repository.workspaceError = Exception('offline');
        final cubit = build()..load();
        await settle();
        expect(cubit.state.read, WorkspaceRead.failed);
        cubit.playback(positionMs: 40000, playing: true, ready: true);
        await longer();
        expect(repository.savedPositions, isEmpty);

        repository.workspaceError = null;
        repository.workspace = _workspace(position: 83000);
        await until(() => cubit.state.read == WorkspaceRead.loaded);
        expect(cubit.state.read, WorkspaceRead.loaded);
        expect(cubit.state.offeredAt, 83000);
        expect(repository.savedPositions, isEmpty);
      },
    );

    test(
      'saves while the position changes, not for a change under a second',
      () async {
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 0, playing: false, ready: true);
        cubit.playback(positionMs: 3000, playing: true, ready: true);
        expect(repository.savedPositions, isEmpty);
        await until(() => repository.savedPositions.isNotEmpty);
        expect(repository.savedPositions, [3000]);

        cubit.playback(positionMs: 7000, playing: true, ready: true);
        await until(() => repository.savedPositions.length == 2);
        expect(repository.savedPositions, [3000, 7000]);

        cubit.playback(positionMs: 7400, playing: true, ready: true);
        await longer();
        expect(repository.savedPositions, [3000, 7000]);
      },
    );

    test(
      'pausing saves at once, and a failed save is tried again later',
      () async {
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 0, playing: false, ready: true);
        cubit.playback(positionMs: 20000, playing: true, ready: true);
        repository.saveError = Exception('offline');
        cubit.playback(positionMs: 21000, playing: false, ready: true);
        await settle();
        expect(repository.savedPositions, isEmpty);

        repository.saveError = null;
        cubit.playback(positionMs: 21000, playing: false, ready: true);
        await until(() => repository.savedPositions.isNotEmpty);
        expect(repository.savedPositions, [21000]);
      },
    );

    test(
      'a practice tool keeps the position it will return to, not its clip',
      () async {
        final cubit = build()..load();
        await settle();
        cubit.playback(positionMs: 0, playing: false, ready: true);
        cubit.playback(positionMs: 30000, playing: true, ready: true);
        cubit.hold(30000);
        cubit.playback(positionMs: 5000, playing: true, ready: true);
        cubit.playback(positionMs: 5000, playing: false, ready: true);
        await settle();
        expect(repository.savedPositions, [30000]);
      },
    );

    test('leaving the screen saves the last position', () async {
      final cubit = build()..load();
      await settle();
      cubit.playback(positionMs: 0, playing: false, ready: true);
      cubit.playback(positionMs: 45000, playing: true, ready: true);
      await cubit.close();
      await settle();
      expect(repository.savedPositions, [45000]);
    });

    test('start over moves to the beginning and clears the note', () async {
      repository.workspace = _workspace(position: 83000);
      final cubit = build()..load();
      await settle();
      cubit.playback(positionMs: 0, playing: false, ready: true);
      cubit.startOver();
      expect(seeks, [83000, 0]);
      expect(cubit.state.resumedAt, isNull);
    });

    test('keeps reading while the study part is being prepared', () async {
      repository.workspace = VideoWorkspace.fromJson({
        'library_item_id': _item,
        'position_ms': null,
        'region': _region(
          preparation: {
            'status': 'pending',
            'usable_count': 0,
            'retryable': false,
          },
        ),
      }, _item);
      final cubit = build()..load();
      await settle();
      final first = repository.workspaceLoads;
      await until(() => repository.workspaceLoads > first + 1);
      expect(repository.workspaceLoads, greaterThan(first + 1));
      expect(cubit.state.region!.preparation!.inProgress, isTrue);
    });
  });
}
