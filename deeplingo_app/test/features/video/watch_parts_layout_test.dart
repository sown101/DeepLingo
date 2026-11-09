import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/session_summary.dart';
import 'package:deeplingo_app/features/video/domain/video_parts.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

class _Parts extends FakeVideoRepository implements VideoPartsRepository {
  @override
  Future<VideoParts> loadParts(String id) async => VideoParts([
    for (final segment in transcript.segments)
      VideoPart(
        SummaryPart(
          startSegmentId: segment.id,
          endSegmentId: segment.id,
          startMs: segment.startMs,
          endMs: segment.endMs,
          segmentCount: 1,
        ),
        'A long server title for the selected study part',
      ),
  ]);
}

void main() {
  for (final size in [const Size(844, 390), const Size(320, 640)]) {
    testWidgets(
      'Watch with AI parts stays usable at $size with large Vietnamese text',
      (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final repo = _Parts();
        final media = FakeVideoMedia();
        final video = VideoCubit(
          repository: repo,
          libraryItemId: 'item',
          mediaFactory: (_) => media,
        );
        final workspace = WatchWorkspaceCubit(
          repository: repo,
          libraryItemId: 'item',
          seek: (_) {},
        );
        await video.load();
        await workspace.load();
        await tester.pump();
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            locale: const Locale('vi'),
            supportedLocales: const [Locale('vi')],
            localizationsDelegates: const [
              ReviewStrings.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
            ],
            builder: (context, child) => MediaQuery(
              data: MediaQuery.of(context)
                  .copyWith(textScaler: const TextScaler.linear(2)),
              child: child!,
            ),
            home: MultiBlocProvider(
              providers: [
                BlocProvider.value(value: video),
                BlocProvider.value(value: workspace),
              ],
              child: const VideoPlayerView(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.getSize(find.byType(Scaffold)), size);
        final layoutError = tester.takeException();
        await tester.ensureVisible(find.byKey(const Key('region-finish')));
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('region-finish')).hitTestable(),
          findsOneWidget,
        );
        final sentence = find.descendant(
          of: find.byKey(const ValueKey('segment-0')),
          matching: find.byType(OccurrenceText),
        );
        await Scrollable.ensureVisible(tester.element(sentence), alignment: .5);
        await tester.pumpAndSettle();
        expect(sentence.hitTestable(), findsOneWidget);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.runAsync(workspace.close);
        await tester.runAsync(video.close);
        expect(layoutError, isNull);
      },
    );
  }
}
