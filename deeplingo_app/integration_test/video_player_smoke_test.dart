// Development-only real Auth/backend/YouTube smoke. Temporary defines contain
// disposable learner credentials, never a service-role key.
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:deeplingo_app/design_system/components/app_tab_bar.dart';
import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:deeplingo_app/features/library/presentation/widgets/library_video_card.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('real authenticated Library to YouTube transcript', (
    tester,
  ) async {
    Future<void> until(
      bool Function() condition,
      String label, {
      int seconds = 40,
    }) async {
      final deadline = DateTime.now().add(Duration(seconds: seconds));
      while (!condition() && DateTime.now().isBefore(deadline)) {
        await tester.pump(const Duration(milliseconds: 250));
      }
      expect(condition(), isTrue, reason: label);
    }

    await bootstrap();
    await Supabase.instance.client.auth.signInWithPassword(
      email: const String.fromEnvironment('SMOKE_EMAIL'),
      password: const String.fromEnvironment('SMOKE_PASSWORD'),
    );
    await until(
      () => find.byType(AppTabBar).evaluate().isNotEmpty,
      'Authenticated shell',
    );
    await until(
      () => find.byType(LibraryVideoCard).evaluate().isNotEmpty,
      'Ready Library item',
    );
    await tester.ensureVisible(find.byType(LibraryVideoCard).first);
    await tester.tap(find.byType(LibraryVideoCard).first);
    await until(
      () => find.byType(VideoPlayerView).evaluate().isNotEmpty,
      'Player route',
    );
    final cubit = tester
        .element(find.byType(VideoPlayerView))
        .read<VideoCubit>();
    await until(() => cubit.state.transcript != null, 'Hosted transcript');
    expect(
      cubit.state.video?.libraryItemId,
      const String.fromEnvironment('SMOKE_LIBRARY_ITEM'),
    );
    await until(
      () => cubit.state.media.status != VideoMediaStatus.loading,
      'YouTube initialization',
    );
    expect(
      cubit.state.media.status,
      isNot(VideoMediaStatus.error),
      reason: 'Real YouTube must load',
    );
    await cubit.play();
    await until(
      () => cubit.state.media.position.inMilliseconds > 1000,
      'Real media time advances',
    );
    final segments = cubit.state.transcript!.segments;
    await until(
      () => cubit.state.activeIndex == 0,
      'Media time enters first persisted segment',
    );
    expect(
      cubit.state.media.position.inMilliseconds,
      greaterThanOrEqualTo(segments.first.startMs),
    );
    await cubit.pause();
    await until(
      () => cubit.state.media.status == VideoMediaStatus.paused,
      'Pause before transcript seek',
    );
    expect(
      cubit.state.media.position.inMilliseconds,
      lessThan(segments.last.startMs),
    );
    expect(cubit.state.activeIndex, 0);
    // WidgetTester intercepts native device taps in integration_test; the
    // physical row gesture is verified separately with the normal app/ADB.
    await cubit.seekSegment(segments.length - 1);
    // The iframe defers the paused-state position event until playback resumes.
    await cubit.play();
    await until(
      () => cubit.state.media.position.inMilliseconds >= segments.last.startMs,
      'Media controller seeks to persisted segment start',
      seconds: 4,
    );
    await until(
      () => cubit.state.activeIndex == segments.length - 1,
      'Seek reconciles to actual time',
      seconds: 4,
    );
    if (cubit.state.transcript!.hasTranslation) {
      final before = cubit.state.showTranslation;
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
      await tester.tap(find.byKey(const Key('transcript-translation')));
      await tester.pump();
      expect(cubit.state.showTranslation, !before);
    }
    await cubit.pause();
    await until(
      () => cubit.state.media.status == VideoMediaStatus.paused,
      'Pause',
    );
    await tester.pageBack();
    await until(() => cubit.isClosed, 'Route disposal');
    expect(find.text('Watch'), findsOneWidget);
    await Supabase.instance.client.auth.signOut();
  }, timeout: const Timeout(Duration(minutes: 4)));
}
