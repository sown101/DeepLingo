import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/core/l10n/review_strings.dart';

import '../../support/app_locale_fixture.dart';
import '../../support/quick_review_fixture.dart';

void main() {
  for (final support in ['vi', 'en', 'zh']) {
    testWidgets('Home and nav use support $support', (tester) async {
      final f = AppLocaleFixture()..support = support;
      final s = ReviewStrings(Locale(support));
      await f.pump(tester);
      addTearDown(() => f.dispose(tester));
      f.router.go('/home');
      await tester.pumpAndSettle();
      for (final key in ['Home', 'Notebook', 'Tata', 'Progress']) {
        expect(find.byTooltip(s.t(key)), findsOneWidget);
      }
      expect(find.text(s.t('Resume this video')), findsOneWidget);
      expect(find.text(s.t('Words to review')), findsOneWidget);
      expect(
        find.textContaining(
          "${s.t('Current streak')} ${s.t('{n} days', {'n': 3})}",
        ),
        findsOneWidget,
      );
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
      expect(find.text('Ôn những từ đã đến hạn.'), findsNothing);
      // The old link opens the same Progress tab as the current address.
      f.router.go('/learning-progress');
      await tester.pumpAndSettle();
      expect(f.router.routeInformationProvider.value.uri.path, '/progress');
      expect(find.text(s.t('{n}-day streak', {'n': 3})), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
  for (final support in ['vi', 'en']) {
    testWidgets('Home fits 320dp at 2x in $support', (tester) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final f = AppLocaleFixture()..support = support;
      await f.pump(tester, textScale: 2);
      addTearDown(() => f.dispose(tester));
      for (final path in ['/home']) {
        f.router.go(path);
        await tester.pumpAndSettle();
        final context = tester.element(find.byType(Scaffold).last);
        expect(MediaQuery.sizeOf(context).width, 320);
        expect(MediaQuery.textScalerOf(context).scale(10), 20);
        if (path == '/home') {
          final s = ReviewStrings(Locale(support));
          for (final key in ['Resume this video']) {
            final paragraph = tester.renderObject<RenderParagraph>(
              find.text(s.t(key)).first,
            );
            expect(
              paragraph.didExceedMaxLines,
              isFalse,
              reason:
                  'Home action $support/$key must be readable: ${paragraph.constraints}.',
            );
          }
        }
        expect(tester.takeException(), isNull);
      }
    });
  }
  testWidgets('locale refreshes from profile after signing out and in', (
    tester,
  ) async {
    final f = AppLocaleFixture();
    await f.pump(tester);
    addTearDown(() => f.dispose(tester));
    f.router.go('/home');
    await tester.pumpAndSettle();
    expect(find.byTooltip('Trang chủ'), findsWidgets);
    f.session.changePrincipal(null);
    await tester.pumpAndSettle();
    f.support = 'en';
    f.session.changePrincipal(reviewId(998));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Home'), findsWidgets);
    expect(find.byTooltip('Profile'), findsOneWidget);
    expect(find.byTooltip('Trang chủ'), findsNothing);
  });
}
