import 'dart:async';

import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('V6A8_E2E_EMAIL');
const _password = String.fromEnvironment('V6A8_E2E_PASSWORD');
const _libraryItemId = String.fromEnvironment('V6A8_E2E_LIBRARY_ITEM_ID');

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
  throw TimeoutException('Timed out waiting for learner UI element: $finder');
}

Future<void> _waitForAssessmentFeedback(WidgetTester tester) async {
  final correct = find.text('Correct');
  final incorrect = find.text('Incorrect');
  final deadline = DateTime.now().add(const Duration(seconds: 90));
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (correct.evaluate().isNotEmpty || incorrect.evaluate().isNotEmpty) {
      return;
    }
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Server assessment feedback did not appear.');
}

Future<void> _waitForPlaybackReady(WidgetTester tester, Finder button) async {
  final deadline = DateTime.now().add(const Duration(seconds: 45));
  while (DateTime.now().isBefore(deadline)) {
    if (button.evaluate().isNotEmpty &&
        tester.widget<IconButton>(button).onPressed != null) {
      return;
    }
    await tester.pump(const Duration(milliseconds: 500));
    await Future<void>.delayed(const Duration(milliseconds: 250));
  }
  final text = tester
      .widgetList<Text>(find.byType(Text))
      .map((item) => item.data ?? '')
      .join(' | ');
  throw TimeoutException('Dictation source window was not playable: $text');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
    'real authenticated Video Detail practice completes CLOZE and DICTATION',
    (tester) async {
      if (_email.isEmpty || _password.isEmpty || _libraryItemId.isEmpty) {
        throw StateError('V6A8 E2E build-time credentials are required.');
      }
      await bootstrap();
      await _waitFor(tester, find.text('Email'));

      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), _email);
      await tester.enterText(fields.at(1), _password);
      await tester.ensureVisible(find.text('Sign In'));
      await tester.tap(find.text('Sign In'));
      await _waitFor(tester, find.byTooltip('Home'));

      await tester.tap(find.text('Library'));
      final libraryVideo = find.byKey(
        ValueKey('library-video-$_libraryItemId'),
      );
      await _waitFor(tester, libraryVideo);
      await tester.ensureVisible(libraryVideo);
      await tester.tap(libraryVideo);
      await _waitFor(tester, find.text('Video details'));
      await _waitFor(tester, find.text('Practice'));

      await tester.ensureVisible(find.text('Practice'));
      await tester.tap(find.text('Practice'));
      await _waitFor(tester, find.text('Fill in the missing word'));
      await tester.enterText(find.byType(TextField), 'v6a8 learner response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _waitForAssessmentFeedback(tester);
      await _waitFor(tester, find.text('Continue'));
      expect(find.textContaining('Correct answer:'), findsNothing);

      await tester.tap(find.text('Continue'));
      await _waitFor(tester, find.text('Type what you hear.'));
      final replay = find.byTooltip('Replay audio segment');
      await _waitFor(tester, replay);
      final replayButton = find.ancestor(
        of: replay,
        matching: find.byType(IconButton),
      );
      await _waitForPlaybackReady(tester, replayButton);
      await tester.tap(find.byIcon(Icons.play_arrow_rounded));
      await _waitFor(
        tester,
        find.byIcon(Icons.pause_rounded),
        timeout: const Duration(seconds: 25),
      );
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await _waitFor(tester, find.byIcon(Icons.play_arrow_rounded));
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.tap(replayButton);
      await _waitFor(
        tester,
        find.byIcon(Icons.pause_rounded),
        timeout: const Duration(seconds: 25),
      );
      await tester.enterText(find.byType(TextField), 'v6a8 dictated response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _waitForAssessmentFeedback(tester);
      await tester.tap(find.text('Continue'));
      await _waitFor(tester, find.text('Practice complete'));
      expect(find.text('Your progress has been saved.'), findsOneWidget);

      await tester.tap(find.text('Back to video'));
      await _waitFor(tester, find.text('Video details'));
    },
  );
}
