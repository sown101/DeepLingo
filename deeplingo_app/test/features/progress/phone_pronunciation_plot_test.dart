import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import '../../support/quick_review_fixture.dart';

class _ProgressFixture extends QuickReviewFixture {
  @override
  Future<http.Response> respond(http.Request request) async {
    if (request.url.path.endsWith('/progress/pronunciation')) {
      calls.add(request);
      return response({
        'days': [
          {
            'date': '2026-11-09',
            'sessions': 2,
            'pronunciation': 72,
            'accuracy': 82,
          },
          {
            'date': '2026-11-11',
            'sessions': 1,
            'pronunciation': 86,
            'accuracy': 90,
          },
        ],
      });
    }
    return super.respond(request);
  }
}

void main() {
  testWidgets(
    'daily scores paint lines and points, and sessions paint narrow columns',
    (tester) async {
      final fixture = _ProgressFixture()
        ..support = 'en'
        ..mode = 'familiarize';
      await fixture.pump(tester);
      addTearDown(() => fixture.dispose(tester));
      fixture.router.go('/progress');
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.text('Pronunciation score'),
        240,
        scrollable: find
            .descendant(
              of: find.byType(ListView),
              matching: find.byType(Scrollable),
            )
            .last,
      );
      final line = find.byKey(const Key('pronunciation-plot-pronunciation'));
      expect(line, findsOneWidget);
      expect(
        line,
        paints
          ..line()
          ..circle(),
      );
      expect(find.text('09/11'), findsWidgets);
      expect(find.text('11/11'), findsWidgets);
      await tester.scrollUntilVisible(
        find.text('Speaking sessions'),
        240,
        scrollable: find
            .descendant(
              of: find.byType(ListView),
              matching: find.byType(Scrollable),
            )
            .last,
      );
      final bars = find.byKey(const Key('pronunciation-plot-sessions'));
      expect(bars, paints..rrect());
      expect(
        find.text('Shown from your next speaking practice.'),
        findsWidgets,
      );
      expect(
        fixture.calls.where(
          (r) => r.url.path.endsWith('/progress/pronunciation'),
        ),
        hasLength(1),
      );
    },
  );
}
