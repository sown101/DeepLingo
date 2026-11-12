import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/design_system/components/app_icon.dart';
import 'package:deeplingo_app/design_system/components/app_tab_bar.dart';
import 'package:deeplingo_app/features/companion/presentation/agent_dock.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/app_locale_fixture.dart';

void main() {
  Future<AppLocaleFixture> openHome(WidgetTester tester) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fixture = AppLocaleFixture()..support = 'vi';
    await fixture.pump(tester);
    addTearDown(() => fixture.dispose(tester));
    fixture.router.go(AppRoutes.home);
    await tester.pumpAndSettle();
    return fixture;
  }

  final tabs = find.byType(AppTabBar);
  Finder inside(Finder child) => find.descendant(of: tabs, matching: child);

  testWidgets(
    'phone tabs are 24dp icons with Vietnamese labels and 48dp targets',
    (tester) async {
      final semantics = tester.ensureSemantics();
      await openHome(tester);
      expect(tester.getSize(tabs), const Size(344, 64));
      expect(inside(find.byType(Text)), findsNothing);
      for (final label in ['Trang chủ', 'Sổ tay', 'Tata', 'Tiến bộ']) {
        final target = inside(find.byTooltip(label));
        expect(target, findsOneWidget);
        expect(inside(find.bySemanticsLabel(label)), findsOneWidget);
        final size = tester.getSize(target);
        expect(size.width, greaterThanOrEqualTo(48));
        expect(size.height, greaterThanOrEqualTo(48));
      }
      expect(
        tester
            .widgetList<AppIcon>(inside(find.byType(AppIcon)))
            .map((icon) => icon.size),
        everyElement(24),
      );
      expect(find.text('Nói chuyện với Tata'), findsOneWidget);
      expect(find.text('Chạm để nói với agent'), findsOneWidget);
      expect(
        tester.getRect(find.byType(AgentDock)).bottom,
        lessThan(tester.getRect(tabs).top),
      );
      semantics.dispose();
    },
  );

  testWidgets(
    'vertical scroll collapses both capsules and scrolling back expands',
    (tester) async {
      await openHome(tester);
      final list = find.byType(ListView).first;
      await tester.drag(list, const Offset(0, -320));
      await tester.pumpAndSettle();
      expect(tester.widget<AppTabBar>(tabs).collapsed, isTrue);
      expect(inside(find.byType(Tooltip)), findsOneWidget);
      expect(find.text('Chạm để nói với agent'), findsNothing);
      expect(
        tester.getRect(find.byType(AgentDock)).top,
        tester.getRect(tabs).top,
      );

      await tester.drag(list, const Offset(0, 200));
      await tester.pumpAndSettle();
      expect(tester.widget<AppTabBar>(tabs).collapsed, isFalse);
      expect(inside(find.byType(Tooltip)), findsNWidgets(4));
      expect(find.text('Chạm để nói với agent'), findsOneWidget);
    },
  );

  testWidgets(
    'the actual Watch route replaces bottom navigation with its own Tata button',
    (tester) async {
      final fixture = await openHome(tester);
      fixture.router.go(
        AppRoutes.libraryWatchPath('11111111-1111-1111-1111-111111111111'),
      );
      await tester.pumpAndSettle();
      expect(tabs, findsNothing);
      expect(find.byType(AgentDock), findsNothing);
      expect(find.byKey(const Key('watch-agent')), findsOneWidget);
    },
  );
}
