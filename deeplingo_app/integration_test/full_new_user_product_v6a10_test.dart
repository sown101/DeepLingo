import 'dart:async';

import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:deeplingo_app/design_system/components/app_card.dart';
import 'package:deeplingo_app/features/concept/presentation/concept_sheet.dart';
import 'package:deeplingo_app/features/library/presentation/widgets/library_video_card.dart';
import 'package:deeplingo_app/features/shared/activity/presentation/renderers/mcq_activity_renderer.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('V6A10_E2E_EMAIL');
const _password = String.fromEnvironment('V6A10_E2E_PASSWORD');
const _onboarded = bool.fromEnvironment('V6A10_E2E_ONBOARDED');
const _practiceCompleted = bool.fromEnvironment('V6A10_E2E_PRACTICE_COMPLETED');
const _videoUrl = 'https://www.youtube.com/watch?v=arj7oStGLkU';

Future<void> _waitFor(
  WidgetTester tester,
  Finder finder, {
  Duration timeout = const Duration(seconds: 90),
}) async {
  final deadline = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (finder.evaluate().isNotEmpty) return;
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Timed out waiting for product UI: $finder');
}

Future<void> _waitForHome(WidgetTester tester) async {
  await _waitFor(tester, find.byKey(const Key('home-heading')));
  expect(find.text('Continue watching'), findsNothing);
  expect(find.text('Your progress'), findsNothing);
}

Future<void> _waitForWordProgress(WidgetTester tester) async {
  await _waitFor(tester, find.byKey(const Key('word-stage-0')));
  expect(find.text('Your word stages'), findsOneWidget);
  expect(find.text('Speaking history'), findsOneWidget);
  for (var rung = 0; rung < 6; rung++) {
    final count = tester.widget<Text>(find.byKey(Key('word-stage-$rung'))).data;
    expect(int.tryParse(count ?? ''), greaterThanOrEqualTo(0));
  }
  expect(find.text('Skills from your practice'), findsNothing);
}

Future<void> _nextPractice(WidgetTester tester, String title) async {
  final deadline = DateTime.now().add(const Duration(seconds: 120));
  var retries = 0;
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (find.text(title).evaluate().isNotEmpty) return;
    final retry = find.text('Retry loading');
    if (retry.evaluate().isNotEmpty && retries < 2) {
      retries++;
      await tester.tap(retry);
      await tester.pump();
    }
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Practice did not reach $title');
}

Future<void> _feedback(WidgetTester tester) async {
  final deadline = DateTime.now().add(const Duration(seconds: 90));
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (find.text('Correct').evaluate().isNotEmpty ||
        find.text('Incorrect').evaluate().isNotEmpty) {
      return;
    }
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Assessment feedback did not arrive');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  // Home and Progress use the current contracts. The untouched Practice/Review
  // portions remain legacy and this complete live loop has not been rerun.
  testWidgets('new confirmed learner completes Android product loop', (
    tester,
  ) async {
    if (_email.isEmpty || _password.isEmpty) {
      throw StateError('V6A10 E2E credentials are required');
    }
    await bootstrap();
    final initialDeadline = DateTime.now().add(const Duration(seconds: 90));
    while (find.text('Sign In').evaluate().isEmpty &&
        find.byKey(const Key('home-heading')).evaluate().isEmpty &&
        DateTime.now().isBefore(initialDeadline)) {
      await tester.pump(const Duration(milliseconds: 350));
    }
    if (find.text('Sign In').evaluate().isNotEmpty) {
      final signInFields = find.byType(TextFormField);
      await tester.enterText(signInFields.at(0), _email);
      await tester.enterText(signInFields.at(1), _password);
      await tester.ensureVisible(find.text('Sign In'));
      await tester.tap(find.text('Sign In'));
    }
    if (!_onboarded) {
      await _waitFor(tester, find.text('What language are you learning?'));
      await tester.tap(find.text('English').first);
      await tester.pump();
      await tester.tap(find.text('🇻🇳 Vietnamese'));
      await tester.pump();
      await tester.ensureVisible(find.text('Continue'));
      await tester.tap(find.text('Continue'));
    }
    await _waitForHome(tester);
    if (!_practiceCompleted) {
      expect(
        find.text('Practice evidence is available for your skills.'),
        findsNothing,
      );

      await tester.tap(find.text('Library'));
      final libraryDeadline = DateTime.now().add(const Duration(seconds: 90));
      while (find.text('No videos yet').evaluate().isEmpty &&
          find.byType(LibraryVideoCard).evaluate().isEmpty &&
          DateTime.now().isBefore(libraryDeadline)) {
        await tester.pump(const Duration(milliseconds: 350));
      }
      if (find.text('No videos yet').evaluate().isNotEmpty) {
        await tester.tap(find.text('Add a YouTube video').last);
        await _waitFor(tester, find.byKey(const Key('library-import-url')));
        await tester.enterText(
          find.byKey(const Key('library-import-url')),
          _videoUrl,
        );
        await tester.tap(find.text('Add to Library'));
      }
      await _waitFor(tester, find.byType(LibraryVideoCard));
      final video = find.byType(LibraryVideoCard).first;
      await tester.ensureVisible(video);
      await tester.tap(video);
      await _waitFor(tester, find.text('Video details'));
      await _waitFor(tester, find.text('This video is ready.'));
      await _waitFor(tester, find.text('Transcript ready'));
      await _waitFor(tester, find.text('Practice'));

      await tester.ensureVisible(find.text('Watch'));
      await tester.tap(find.text('Watch'));
      await _waitFor(tester, find.byType(VideoPlayerView));
      final cubit = tester
          .element(find.byType(VideoPlayerView))
          .read<VideoCubit>();
      final transcriptDeadline = DateTime.now().add(
        const Duration(seconds: 60),
      );
      while (cubit.state.transcript == null &&
          DateTime.now().isBefore(transcriptDeadline)) {
        await tester.pump(const Duration(milliseconds: 350));
      }
      expect(cubit.state.transcript, isNotNull);
      expect(cubit.state.transcript!.segments, isNotEmpty);
      final mediaDeadline = DateTime.now().add(const Duration(seconds: 60));
      while (cubit.state.media.status == VideoMediaStatus.loading &&
          DateTime.now().isBefore(mediaDeadline)) {
        await tester.pump(const Duration(milliseconds: 350));
      }
      expect(cubit.state.media.status, isNot(VideoMediaStatus.error));
      await cubit.play();
      final playDeadline = DateTime.now().add(const Duration(seconds: 30));
      while (cubit.state.media.position.inMilliseconds < 1000 &&
          DateTime.now().isBefore(playDeadline)) {
        await tester.pump(const Duration(milliseconds: 350));
      }
      expect(
        cubit.state.media.position.inMilliseconds,
        greaterThanOrEqualTo(1000),
      );
      final activeDeadline = DateTime.now().add(const Duration(seconds: 45));
      while (cubit.state.activeIndex == null &&
          DateTime.now().isBefore(activeDeadline)) {
        await tester.pump(const Duration(milliseconds: 350));
      }
      expect(cubit.state.activeIndex, isNotNull);
      await cubit.pause();

      final occurrenceText = find.byType(OccurrenceText).first;
      await tester.ensureVisible(occurrenceText);
      final occurrence =
          cubit.state.transcript!.segments.first.learningObjects.first;
      final textFinder = find
          .descendant(of: occurrenceText, matching: find.byType(Text))
          .first;
      final paragraph = tester.renderObject<RenderParagraph>(textFinder);
      final segment = cubit.state.transcript!.segments.first.text;
      final start = String.fromCharCodes(
        segment.runes.take(occurrence.startCodepoint),
      ).length;
      final end = String.fromCharCodes(
        segment.runes.take(occurrence.endCodepoint),
      ).length;
      final boxes = paragraph.getBoxesForSelection(
        TextSelection(baseOffset: start, extentOffset: end),
      );
      expect(boxes, isNotEmpty);
      await tester.tapAt(
        tester.getTopLeft(textFinder) + boxes.first.toRect().center,
      );
      await _waitFor(
        tester,
        find.byKey(const Key('concept-loaded')),
        timeout: const Duration(seconds: 45),
      );
      final sheet = tester.widget<ConceptSheet>(find.byType(ConceptSheet));
      expect(sheet.learningObjectId, occurrence.learningObjectId);
      await tester.tap(find.byTooltip('Close explanation'));
      await tester.pump(const Duration(milliseconds: 500));
      expect(find.byType(ConceptSheet), findsNothing);
      await tester.pageBack();
      await _waitFor(tester, find.text('Video details'));

      await tester.ensureVisible(find.text('Practice'));
      await tester.tap(find.text('Practice'));
      await _nextPractice(tester, 'Fill in the missing word');
      await tester.enterText(find.byType(TextField), 'v6a10 learner response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _feedback(tester);
      await tester.tap(find.text('Continue'));
      await _nextPractice(tester, 'Type what you hear.');
      await tester.enterText(find.byType(TextField), 'v6a10 dictated response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _feedback(tester);
      await tester.tap(find.text('Continue'));
      await _nextPractice(tester, 'Practice complete');
      await tester.tap(find.text('Back to video'));
      await _waitFor(tester, find.text('Video details'));

      await tester.tap(find.byTooltip('Home'));
    }
    await _waitForHome(tester);
    await tester.tap(find.byTooltip('Progress'));
    await _waitForWordProgress(tester);
    expect(find.text('Progress starts with practice'), findsNothing);
    await tester.tap(find.text('Review').last);
    await _waitFor(tester, find.text('Ready to Review'));
    await tester.tap(find.text('Start Review Session'));
    final reviewDeadline = DateTime.now().add(const Duration(minutes: 4));
    var completedItems = 0;
    while (DateTime.now().isBefore(reviewDeadline)) {
      await tester.pump(const Duration(milliseconds: 350));
      if (find.text('Review complete').evaluate().isNotEmpty) break;
      if (find.text("You're all caught up").evaluate().isNotEmpty) {
        throw StateError(
          'No naturally due Review item; completedItems=$completedItems',
        );
      }
      if (find.text('Review paused').evaluate().isNotEmpty) {
        final retry = find.text('Retry');
        final reload = find.text('Reload Session');
        if (retry.evaluate().isNotEmpty) {
          await tester.tap(retry);
        } else if (reload.evaluate().isNotEmpty) {
          await tester.tap(reload);
        }
        continue;
      }
      if (find.text('Continue').evaluate().isNotEmpty &&
          find.text('Check').evaluate().isEmpty) {
        completedItems++;
        await tester.tap(find.text('Continue'));
        continue;
      }
      final check = find.text('Check');
      if (check.evaluate().isNotEmpty) {
        if (find.byType(McqActivityWidget).evaluate().isNotEmpty) {
          final option = find
              .descendant(
                of: find.byType(McqActivityWidget),
                matching: find.byType(AppCard),
              )
              .first;
          await tester.ensureVisible(option);
          await tester.tap(option);
          await tester.pump();
        } else {
          final field = find.byType(TextField);
          if (field.evaluate().isEmpty) {
            throw StateError('Review activity has no learner input renderer');
          }
          await tester.enterText(field.first, 'v6a10 review response');
          await tester.pump();
        }
        await tester.ensureVisible(check);
        await tester.tap(check);
      }
      await Future<void>.delayed(const Duration(milliseconds: 200));
    }
    expect(completedItems, greaterThan(0));
    expect(find.text('Review complete'), findsOneWidget);
    await tester.tap(find.text('Back to Home'));
    await _waitForHome(tester);
    await tester.tap(find.byTooltip('Progress'));
    await _waitForWordProgress(tester);
    await tester.tap(find.text('Library'));
    await _waitFor(tester, find.byType(LibraryVideoCard));
  }, timeout: const Timeout(Duration(minutes: 15)));
}
