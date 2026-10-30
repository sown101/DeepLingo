import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import '../test/support/notebooks_profile_fixture.dart';
import '../test/support/quick_review_fixture.dart';

Future<void> press(WidgetTester tester, String key) async {
  FocusManager.instance.primaryFocus?.unfocus();
  await tester.pumpAndSettle();
  final target = find.byKey(Key(key));
  if (target.evaluate().isEmpty) {
    // A lazily built list may have scrolled the target away at 320dp with 2x text: scroll back until it is built.
    final scrollable = find.byType(Scrollable).first;
    await tester.scrollUntilVisible(target, -300, scrollable: scrollable);
  }
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'notebooks and Profile vi/en, 320dp/2x, MockClient and native export',
    (tester) async {
      await binding.setSurfaceSize(const Size(320, 740));
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      var converted = false;
      for (final support in ['vi', 'en']) {
        final f = NotebooksProfileFixture()
          ..support = support
          ..language = (support == 'en' ? 'zh' : 'en')
          ..level = (support == 'en' ? 'HSK2' : 'A2');
        final s = ReviewStrings(Locale(support));
        try {
          await f.pump(tester, textScale: 2);
          f.router.go('/words');
          await tester.pumpAndSettle();
          // At 320dp with 2x text the first rows fill the screen: the list builds the row lazily.
          await tester.scrollUntilVisible(
            find.byKey(Key('word-stage-${reviewId(20)}')),
            300,
            scrollable: find
                .descendant(
                  of: find.byType(ListView).first,
                  matching: find.byType(Scrollable),
                )
                .first,
          );
          expect(find.byKey(Key('word-stage-${reviewId(20)}')), findsOneWidget);
          final context = tester.element(find.byType(Scaffold).last);
          // On a device the surface override sizes the layout, not MediaQuery: check the real layout width.
          expect(tester.getSize(find.byType(Scaffold).last).width, 320);
          expect(MediaQuery.textScalerOf(context).scale(10), 20);
          expect(tester.takeException(), isNull);
          if (!converted) {
            await binding.convertFlutterSurfaceToImage();
            converted = true;
            await tester.pumpAndSettle();
          }
          await binding.takeScreenshot('group-c-$support-words-320-2x');
          await press(tester, 'open-notebooks');
          expect(find.text(s.t('Notebooks')), findsWidgets);
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('group-c-$support-notebooks-320-2x');
          await press(tester, 'topic-suggestions');
          await press(tester, 'topic-word-${reviewId(20)}');
          await press(tester, 'propose-groups');
          expect(f.requests('POST', '/apply-topic-proposal'), isEmpty);
          await tester.ensureVisible(find.byKey(const Key('confirm-group-0')));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('group-c-$support-proposal-320-2x');
          await press(tester, 'confirm-group-0');
          expect(f.requests('POST', '/apply-topic-proposal'), hasLength(1));
          await press(tester, 'discard-proposal');
          expect(f.requests('POST', '/apply-topic-proposal'), hasLength(1));
          f.router.go('/words/lists/${reviewId(700)}');
          await tester.pumpAndSettle();
          await tester.enterText(
            find.byKey(const Key('import-text')),
            'tea\nbank',
          );
          await press(tester, 'import-words');
          expect(f.requests('POST', '/import'), hasLength(1));
          await tester.ensureVisible(find.byKey(const Key('import-words')));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('group-c-$support-import-320-2x');
          f.router.go('/profile');
          await tester.pumpAndSettle();
          expect(find.text(s.t('Profile')), findsWidgets);
          await tester.ensureVisible(find.byKey(const Key('save-profile')));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('group-c-$support-profile-320-2x');
          await press(tester, 'voice-allow');
          await press(tester, 'voice-revoke');
          expect(f.consent, 'revoked');
          expect(f.calls.where((r) => r.method == 'DELETE'), isEmpty);
          await tester.ensureVisible(find.byKey(const Key('voice-consent')));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('group-c-$support-consent-320-2x');
          await press(tester, 'delete-signal-${reviewId(801)}');
          await press(tester, 'delete-all-signals');
          expect(f.signals, isEmpty);
          if (support == 'en') {
            binding.reportData ??= <String, dynamic>{};
            binding.reportData!['export_marker'] = f.exportMarker;
            final target = find.byKey(const Key('download-data'));
            await tester.ensureVisible(target);
            await tester.pumpAndSettle();
            await tester.tap(target);
            await tester.pump(const Duration(milliseconds: 200));
            // The host driver confirms Save in this task's isolated Android document picker.
            final deadline = DateTime.now().add(const Duration(seconds: 120));
            while (DateTime.now().isBefore(deadline)) {
              await tester.pump(const Duration(milliseconds: 100));
              final spinner = find.descendant(
                of: target,
                matching: find.byType(CircularProgressIndicator),
              );
              if (f.requests('GET', '/export').isNotEmpty &&
                  spinner.evaluate().isEmpty) {
                break;
              }
              await Future<void>.delayed(const Duration(milliseconds: 100));
            }
            expect(f.requests('GET', '/export'), hasLength(1));
            expect(
              find.descendant(
                of: target,
                matching: find.byType(CircularProgressIndicator),
              ),
              findsNothing,
            );
            expect(find.byKey(const Key('profile-data-message')), findsNothing);
            expect(tester.takeException(), isNull);
            await binding.takeScreenshot('group-c-en-export-saved-320-2x');
          }
          await press(tester, 'delete-account-open');
          await tester.enterText(
            find.byKey(const Key('delete-account-confirmation')),
            'DELETE',
          );
          FocusManager.instance.primaryFocus?.unfocus();
          await tester.pumpAndSettle();
          await tester.ensureVisible(
            find.byKey(const Key('delete-account-submit')),
          );
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot(
            'group-c-$support-account-confirmation-320-2x',
          );
          expect(f.requests('POST', '/account/delete'), isEmpty);
          await press(tester, 'delete-account-submit');
          expect(f.session.principalId, isNull);
        } finally {
          await f.dispose(tester);
        }
      }
      tester.platformDispatcher.clearTextScaleFactorTestValue();
      await binding.setSurfaceSize(null);
      // Let Android report that the UiAutomator accessibility connection has gone before the test ends.
      await Future<void>.delayed(const Duration(seconds: 6));
      await tester.pump(const Duration(seconds: 1));
    },
    // The host driver reads the system save dialog through UiAutomator, which turns accessibility on in the app.
    semanticsEnabled: false,
  );
}
