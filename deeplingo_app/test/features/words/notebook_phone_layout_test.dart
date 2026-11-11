import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/quick_review_fixture.dart';

void main() {
  testWidgets(
    'notebook shelf shows all five levels, due review and Tata at phone width',
    (tester) async {
      tester.view.physicalSize = const Size(360, 780);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final fixture = QuickReviewFixture()
        ..mode = 'familiarize'
        ..support = 'en';
      await fixture.pump(tester, textScale: 1.3);
      addTearDown(() => fixture.dispose(tester));
      fixture.router.go('/words/lists');
      await tester.pumpAndSettle();
      expect(find.text('Memory by level'), findsOneWidget);
      for (var level = 0; level < 5; level++) {
        final bar = find.byKey(ValueKey('notebook-memory-level-$level'));
        expect(bar, findsOneWidget);
        expect(tester.getSize(bar).height, greaterThanOrEqualTo(48));
      }
      expect(find.text('Practise with Tata'), findsOneWidget);
      expect(find.text('Travel'), findsOneWidget);
      await tapReview(tester, 'notebook-review-due');
      expect(find.text('Review settings'), findsOneWidget);
      expect(find.text('Words: 1'), findsOneWidget);
      expect(
        find.byKey(ValueKey('review-word-${reviewId(1)}')),
        findsOneWidget,
      );
      expect(find.byKey(ValueKey('review-word-${reviewId(8)}')), findsNothing);
    },
  );
}
