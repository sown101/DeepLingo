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
                child: WatchRegionBar(
                  onStartPart: (region) => sought.add(region.startMs),
                  onFinish: () {},
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('Part 1 of ${repo.transcript.segments.length}'),
        findsOneWidget,
      );
      final summary = tester.widget<Text>(
        find.byKey(const Key('region-summary')),
      );
      expect(summary.textSpan!.toPlainText(), startsWith('Part 1 '));
      expect(find.byType(DropdownButtonFormField<String>), findsNothing);
      await tester.tap(find.byKey(const Key('watch-part-2')));
      await tester.pumpAndSettle();
      expect(repo.savedRegions.last, ('1', '1'));
      expect(sought.last, 2000);
      expect(
        find.text('Part 2 of ${repo.transcript.segments.length}'),
        findsOneWidget,
      );
      await tester.tap(find.byTooltip('Previous part'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Next part'));
      await tester.pumpAndSettle();
      expect(repo.savedRegions.reversed.take(2).toList(), [
        ('1', '1'),
        ('0', '0'),
      ]);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(cubit.close);
    },
  );

  testWidgets(
    'choosing a server part starts playback without a separate play button',
    (tester) async {
      final repo = _Repository();
      final sought = <int>[];
      final played = <int>[];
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
                child: WatchRegionBar(
                  onStartPart: (region) => played.add(region.startMs),
                  onFinish: () {},
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('Part 1 of ${repo.transcript.segments.length}'),
        findsOneWidget,
      );
      final summary = tester.widget<Text>(
        find.byKey(const Key('region-summary')),
      );
      expect(summary.textSpan!.toPlainText(), startsWith('Part 1 '));
      expect(find.byType(DropdownButtonFormField<String>), findsNothing);
      await tester.tap(find.byKey(const Key('watch-part-2')));
      await tester.pumpAndSettle();
      expect(repo.savedRegions.last, ('1', '1'));
      expect(sought, isEmpty);
      expect(played, [2000]);
      expect(find.byKey(const Key('region-play')), findsNothing);
      expect(
        find.text('Part 2 of ${repo.transcript.segments.length}'),
        findsOneWidget,
      );
      await tester.tap(find.byTooltip('Previous part'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Next part'));
      await tester.pumpAndSettle();
      expect(repo.savedRegions.reversed.take(2).toList(), [
        ('1', '1'),
        ('0', '0'),
      ]);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(cubit.close);
    },
  );
}
