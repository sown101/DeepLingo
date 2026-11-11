import 'dart:async';

import 'package:deeplingo_app/features/video/domain/video_parts.dart';
import 'package:deeplingo_app/features/video/domain/session_summary.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

class _Parts extends FakeVideoRepository implements VideoPartsRepository {
  Completer<VideoParts>? pending;
  Object? failure;
  @override
  Future<VideoParts> loadParts(String id) async {
    if (failure != null) throw failure!;
    return pending?.future ??
        VideoParts([
          for (final segment in transcript.segments)
            VideoPart(
              SummaryPart(
                startSegmentId: segment.id,
                endSegmentId: segment.id,
                startMs: segment.startMs,
                endMs: segment.endMs,
                segmentCount: 1,
              ),
              segment.text,
            ),
        ]);
  }
}

void main() {
  test(
    'uses the AI part at the saved position and can choose the next part',
    () async {
      final repo = _Parts();
      final parts = await repo.loadParts('item');
      final chosen = parts.parts.last;
      repo.workspace = VideoWorkspace(
        libraryItemId: 'item',
        positionMs: chosen.range.startMs,
        region: null,
      );
      final sought = <int>[];
      final cubit = WatchWorkspaceCubit(
        repository: repo,
        libraryItemId: 'item',
        seek: sought.add,
      );
      await cubit.load();
      await Future<void>.delayed(Duration.zero);
      expect(repo.savedRegions, [
        (chosen.range.startSegmentId, chosen.range.endSegmentId),
      ]);
      expect(cubit.state.parts!.parts.length, parts.parts.length);
      await cubit.selectPart(parts.parts.first);
      expect(sought.last, parts.parts.first.range.startMs);
      // A legacy summary may propose a different boundary: use the next AI part instead.
      await cubit.studyNext(parts.parts.last.range);
      expect(repo.savedRegions.last, (
        parts.parts[1].range.startSegmentId,
        parts.parts[1].range.endSegmentId,
      ));
      expect(sought.last, parts.parts[1].range.startMs);
      await cubit.close();
    },
  );
  test('late AI parts do not overwrite manual selection and failures keep viewing available', () async {
    final repo = _Parts();
    final parts = await repo.loadParts('item');
    repo.pending = Completer<VideoParts>();
    final cubit = WatchWorkspaceCubit(
      repository: repo,
      libraryItemId: 'item',
      seek: (_) {},
    );
    await cubit.load();
    cubit.startPicking();
    repo.pending!.complete(parts);
    await Future<void>.delayed(Duration.zero);
    expect(repo.savedRegions, isEmpty);
    expect(cubit.state.picking, isTrue);
    await cubit.close();
    final failed = _Parts()..failure = StateError('unavailable');
    final another = WatchWorkspaceCubit(
      repository: failed,
      libraryItemId: 'item',
      seek: (_) {},
    );
    await another.load();
    await Future<void>.delayed(Duration.zero);
    expect(another.state.read, WorkspaceRead.loaded);
    expect(failed.savedRegions, isEmpty);
    await another.close();
  });
  test(
    'parts parser rejects unknown source, invalid range and malformed identity',
    () {
      const id = '11111111-1111-1111-1111-111111111111';
      final part = {
        'start_segment_id': id,
        'end_segment_id': id,
        'start_ms': 0,
        'end_ms': 1000,
        'segment_count': 1,
        'title': 'Hello',
      };
      final raw = {
        'transcript_id': id,
        'source': 'ai',
        'parts': [part],
      };
      expect(VideoParts.fromJson(raw).at(999).title, 'Hello');
      for (final bad in [
        {...raw, 'source': 'unknown'},
        {...raw, 'transcript_id': 'bad'},
        {...raw, 'parts': []},
        {
          ...raw,
          'parts': [
            {...part, 'end_ms': 0},
          ],
        },
      ]) {
        expect(() => VideoParts.fromJson(bad), throwsFormatException);
      }
    },
  );
}
