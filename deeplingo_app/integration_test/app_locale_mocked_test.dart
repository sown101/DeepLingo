import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import '../test/support/app_locale_fixture.dart';

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Home, nav and retired links vi/en at 320dp with text 2x, MockClient only',
    (tester) async {
      await binding.setSurfaceSize(const Size(320, 740));
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      var converted = false;
      for (final support in ['vi', 'en']) {
        final f = AppLocaleFixture()..support = support;
        final s = ReviewStrings(Locale(support));
        try {
          await f.pump(tester, textScale: 2);
          f.router.go('/home');
          await tester.pumpAndSettle();
          final context = tester.element(
            find.byKey(const Key('home-plan-intro')),
          );
          expect(MediaQuery.sizeOf(context).width, 320);
          expect(MediaQuery.textScalerOf(context).scale(10), 20);
          for (final key in ['Home', 'Notebook']) {
            expect(find.text(s.t(key)), findsWidgets);
          }
          expect(find.text(s.t('Start')), findsWidgets);
          for (final key in ['Start', 'Not today']) {
            expect(
              tester
                  .renderObject<RenderParagraph>(find.text(s.t(key)).first)
                  .didExceedMaxLines,
              isFalse,
            );
          }
          expect(find.text(s.t('{n}-day streak', {'n': 3})), findsOneWidget);
          expect(
            find.text('Chào bạn! Hôm nay mình cùng luyện một chút nhé.'),
            findsOneWidget,
          );
          expect(tester.takeException(), isNull);
          if (!converted) {
            await binding.convertFlutterSurfaceToImage();
            converted = true;
            await tester.pumpAndSettle();
          }
          await binding.takeScreenshot('locale-$support-home-320-2x');
          await tester.scrollUntilVisible(
            find.text(s.t('Talk about a topic')),
            250,
            scrollable: find.byType(Scrollable).first,
          );
          await tester.drag(
            find.byType(Scrollable).first,
            const Offset(0, -230),
          );
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await binding.takeScreenshot('locale-$support-home-actions-320-2x');
          f.router.go('/learning-progress');
          await tester.pumpAndSettle();
          expect(f.router.routeInformationProvider.value.uri.path, '/home');
          expect(find.byKey(const Key('home-plan-intro')), findsOneWidget);
          expect(find.byIcon(Icons.insights_outlined), findsNothing);
          expect(
            f.calls.any(
              (r) =>
                  r.url.path.endsWith('/skills') ||
                  r.url.path.endsWith('/mastery-summary'),
            ),
            isFalse,
          );
          expect(tester.takeException(), isNull);
        } finally {
          await f.dispose(tester);
        }
      }
      tester.platformDispatcher.clearTextScaleFactorTestValue();
      await binding.setSurfaceSize(null);
    },
  );
}
