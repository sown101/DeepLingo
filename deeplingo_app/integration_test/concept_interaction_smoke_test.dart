// Development-only real Auth/backend/YouTube/Concept smoke.
// Dart defines contain a disposable learner, never a service-role key.
import 'package:deeplingo_app/design_system/components/app_tab_bar.dart';
import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:deeplingo_app/features/concept/presentation/concept_sheet.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('real authenticated occurrence dispatch opens exact Concept', (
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
    await tester.tap(find.byIcon(Icons.local_library_outlined));
    final targetCard = find.byKey(
      ValueKey(
        'library-video-${const String.fromEnvironment('SMOKE_LIBRARY_ITEM')}',
      ),
    );
    await until(
      () => targetCard.evaluate().isNotEmpty,
      'Trusted YouTube Library item',
    );
    await tester.tap(targetCard);
    await until(() => find.text('Watch').evaluate().isNotEmpty, 'Video detail');
    await tester.ensureVisible(find.text('Watch'));
    await tester.tap(find.text('Watch'));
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
    final occurrence = cubit.state.transcript!.segments.first.learningObjects
        .singleWhere(
          (item) =>
              item.learningObjectId ==
              const String.fromEnvironment('SMOKE_LEARNING_OBJECT'),
        );
    await until(
      () => cubit.state.media.status != VideoMediaStatus.loading,
      'YouTube loaded',
    );
    expect(cubit.state.media.status, isNot(VideoMediaStatus.error));
    await cubit.play();
    await until(
      () => cubit.state.media.position.inMilliseconds >= 1200,
      'Real playback time',
    );
    final controller = cubit.player;
    await tester.ensureVisible(find.byType(OccurrenceText).first);
    await tester.pump(const Duration(milliseconds: 300));

    // Synthetic pointer events from integration_test do not reliably reach
    // RichText recognizers next to the Android YouTube platform view. Native
    // touch is checked separately with adb; dispatch this exact annotated span
    // here to exercise the real route, Auth, backend, and Concept rendering.
    final text = tester.widget<Text>(
      find
          .descendant(
            of: find.byType(OccurrenceText).first,
            matching: find.byType(Text),
          )
          .first,
    );
    final spans = (text.textSpan! as TextSpan).children!.cast<TextSpan>();
    final occurrenceText = String.fromCharCodes(
      cubit.state.transcript!.segments.first.text.runes
          .skip(occurrence.startCodepoint)
          .take(occurrence.endCodepoint - occurrence.startCodepoint),
    );
    final target = spans.singleWhere((span) => span.text == occurrenceText);
    final recognizer = target.recognizer! as TapGestureRecognizer;
    recognizer.onTap!();
    await until(
      () => find.byType(ConceptSheet).evaluate().isNotEmpty,
      'Concept sheet',
    );
    final sheet = tester.widget<ConceptSheet>(find.byType(ConceptSheet));
    expect(sheet.learningObjectId, occurrence.learningObjectId);
    await until(
      () => find.byKey(const Key('concept-loaded')).evaluate().isNotEmpty,
      'Hosted contextual meaning',
    );
    expect(find.text('những con voi trong cảnh này'), findsOneWidget);
    await until(
      () => cubit.state.media.status == VideoMediaStatus.paused,
      'Playback paused',
    );
    await tester.tap(find.byTooltip('Close explanation'));
    await until(
      () => find.byType(ConceptSheet).evaluate().isEmpty,
      'Concept sheet closes',
    );
    expect(identical(cubit.player, controller), isTrue);
    expect(cubit.state.media.status, VideoMediaStatus.paused);
    await tester.pageBack();
    await until(() => cubit.isClosed, 'Player route disposal');
    await Supabase.instance.client.auth.signOut();
  }, timeout: const Timeout(Duration(minutes: 4)));
}
