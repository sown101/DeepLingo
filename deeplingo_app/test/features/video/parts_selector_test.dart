import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/video_parts.dart';
import 'package:deeplingo_app/features/video/domain/session_summary.dart';
import 'package:deeplingo_app/features/video/presentation/watch_region_bar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

class _Repository extends FakeVideoRepository implements VideoPartsRepository {
  @override
  Future<VideoParts> loadParts(String id) async => VideoParts([
    for (final (i, segment) in transcript.segments.indexed)
      VideoPart(
        SummaryPart(
          startSegmentId: segment.id,
          endSegmentId: segment.id,
          startMs: segment.startMs,
          endMs: segment.endMs,
          segmentCount: 1,
        ),
        'Part ${i + 1}',
      ),
  ]);
}

void main() {
  testWidgets(
    'Watch shows server part titles and choosing one saves selectors and seeks',
    (tester) async {
      final repo = _Repository();
      final sought = <int>[];
      final cubit = WatchWorkspaceCubit(
        repository: repo,
        libraryItemId: 'item',
        seek: sought.add,
      );
      await cubit.load();
      await tester.pump();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: BlocProvider.value(
                value: cubit,
                child: WatchRegionBar(onPlayPart: (_) {}, onFinish: () {}),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Part 1'), findsOneWidget);
      await tester.tap(find.byType(DropdownButtonFormField<String>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Part 2').last);
      await tester.pumpAndSettle();
      expect(repo.savedRegions.last, ('1', '1'));
      expect(sought.last, 2000);
      expect(find.text('Part 2'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(cubit.close);
    },
  );
}
