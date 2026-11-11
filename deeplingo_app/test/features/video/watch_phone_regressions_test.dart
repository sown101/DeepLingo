import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

Future<void> _withWatch(
  WidgetTester tester, {
  required double width,
  required bool offer,
  required bool resume,
  required void Function() check,
}) async {
  tester.view.physicalSize = Size(width, 800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final repo = FakeVideoRepository();
  if (resume) {
    repo.workspace = const VideoWorkspace(
      libraryItemId: 'item',
      positionMs: 114000,
      region: null,
    );
  }
  final media = FakeVideoMedia();
  final video = VideoCubit(
    repository: repo,
    libraryItemId: 'item',
    mediaFactory: (_) => media,
  );
  final workspace = WatchWorkspaceCubit(
    repository: repo,
    libraryItemId: 'item',
    seek: video.seekTo,
  );
  try {
    await video.load();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme,
        locale: const Locale('vi'),
        supportedLocales: const [Locale('vi')],
        localizationsDelegates: const [
          ReviewStrings.delegate,
          ...GlobalMaterialLocalizations.delegates,
        ],
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context)
              .copyWith(textScaler: const TextScaler.linear(1.3)),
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
    await tester.pump();
    if (offer) {
      media.update(12000);
      await tester.pump();
    }
    await workspace.load();
    await tester.pumpAndSettle();
    check();
  } finally {
    await tester.pumpWidget(const SizedBox.shrink());
    await workspace.close();
    await video.close();
  }
}

void main() {
  testWidgets(
    'Watch localizes the resumed time, restart and transcript controls',
    (tester) async {
      await _withWatch(
        tester,
        width: 390,
        offer: false,
        resume: true,
        check: () {
          expect(find.text('Tiếp tục từ 01:54'), findsOneWidget);
          expect(find.text('Làm lại từ đầu'), findsOneWidget);
          expect(find.text('Bản dịch'), findsOneWidget);
          expect(find.text('Phiên âm La-tinh'), findsOneWidget);
        },
      );
    },
  );
  testWidgets('Watch localizes the saved-position offer and both actions', (
    tester,
  ) async {
    await _withWatch(
      tester,
      width: 390,
      offer: true,
      resume: true,
      check: () {
        expect(find.text('Bạn đã dừng ở 01:54'), findsOneWidget);
        expect(find.text('Tiếp tục 01:54'), findsOneWidget);
        expect(find.text('Ở lại đây'), findsOneWidget);
      },
    );
  });
  for (final width in [360.0, 411.0]) {
    testWidgets('transcript tools fit at ${width.round()}dp with 1.3x text', (
      tester,
    ) async {
      await _withWatch(
        tester,
        width: width,
        offer: false,
        resume: false,
        check: () {
          for (final key in [
            'select-lookup',
            'select-grammar',
            'analyse-sentence',
            'transcript-follow',
          ]) {
            final control = find.byKey(Key(key));
            expect(control.hitTestable(), findsOneWidget, reason: key);
            expect(
              tester.getRect(control).left,
              greaterThanOrEqualTo(0),
              reason: key,
            );
            expect(
              tester.getRect(control).right,
              lessThanOrEqualTo(width),
              reason: key,
            );
          }
        },
      );
    });
  }
}
