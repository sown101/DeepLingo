import 'dart:async';

import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('V6A9_E2E_EMAIL');
const _password = String.fromEnvironment('V6A9_E2E_PASSWORD');
const _libraryItemId = String.fromEnvironment('V6A9_E2E_LIBRARY_ITEM_ID');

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
  throw TimeoutException('Server assessment feedback did not appear.');
}

Future<void> _waitForPracticeResult(WidgetTester tester, Finder target) async {
  final deadline = DateTime.now().add(const Duration(seconds: 120));
  var retries = 0;
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (target.evaluate().isNotEmpty) return;
    final retry = find.text('Retry loading');
    if (retry.evaluate().isNotEmpty && retries < 2) {
      retries++;
      await tester.tap(retry);
      await tester.pump();
    }
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Server did not advance Practice.');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  // Practice and Review below still use their legacy contracts. This scenario
  // remains live-unverified until those features are migrated and rerun.
  testWidgets(
    'real new learner sees agent Home and word progress around practice',
    (tester) async {
      if (_email.isEmpty || _password.isEmpty || _libraryItemId.isEmpty) {
        throw StateError('V6A9 E2E build-time credentials are required.');
      }
      await bootstrap();
      await _waitFor(tester, find.text('Email'));
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), _email);
      await tester.enterText(fields.at(1), _password);
      await tester.ensureVisible(find.text('Sign In'));
      await tester.tap(find.text('Sign In'));
      await _waitForHome(tester);

      await tester.tap(find.byTooltip('Progress'));
      await _waitForWordProgress(tester);
      expect(find.text('No tracked words yet.'), findsOneWidget);
      await tester.tap(find.text('Library'));
      final video = find.byKey(ValueKey('library-video-$_libraryItemId'));
      await _waitFor(tester, video);
      await tester.ensureVisible(video);
      await tester.tap(video);
      await _waitFor(tester, find.text('Practice'));
      await tester.tap(find.text('Practice'));

      await _waitForPracticeResult(
        tester,
        find.text('Fill in the missing word'),
      );
      await tester.enterText(find.byType(TextField), 'v6a9 learner response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _feedback(tester);
      await tester.tap(find.text('Continue'));

      await _waitForPracticeResult(tester, find.text('Type what you hear.'));
      await tester.enterText(find.byType(TextField), 'v6a9 dictated response');
      await tester.pump();
      await tester.ensureVisible(find.text('Check'));
      await tester.tap(find.text('Check'));
      await _feedback(tester);
      await tester.tap(find.text('Continue'));
      await _waitForPracticeResult(tester, find.text('Practice complete'));
      await tester.tap(find.text('Back to video'));
      await _waitFor(tester, find.text('Video details'));

      await tester.tap(find.byTooltip('Home'));
      await _waitForHome(tester);
      await tester.tap(find.byTooltip('Progress'));
      await _waitForWordProgress(tester);
      // Completing a legacy practice item is not evidence that a saved word was
      // used when speaking. Display only the stages returned by the server.
      expect(find.text('Progress starts with practice'), findsNothing);
      expect(find.text('Speaking · en'), findsNothing);
      expect(find.text('Pronunciation · en'), findsNothing);

      await tester.tap(find.text('Review').last);
      await _waitFor(tester, find.text('Ready to Review'));
    },
  );
}
