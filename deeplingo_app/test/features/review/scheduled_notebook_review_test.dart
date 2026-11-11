import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import '../../support/quick_review_fixture.dart';

class _ReviewFixture extends QuickReviewFixture {
  _ReviewFixture() {
    mode = 'familiarize';
    support = 'en';
  }

  @override
  Map<String, Object?> get notebook => {
    ...super.notebook,
    'words': [
      {
        'concept_id': reviewId(1),
        'text': 'tea',
        'gloss': 'a hot drink',
        'status': 'active',
        'rung': 0,
      },
    ],
  };

  @override
  Future<http.Response> respond(http.Request request) async {
    if (request.url.path.endsWith('/words/images')) {
      calls.add(request);
      return response([]);
    }
    return super.respond(request);
  }
}

void main() {
  testWidgets(
    'scheduled review completes MCQ before starting cloze on the same words',
    (tester) async {
      final f = _ReviewFixture();
      await f.pump(tester);
      addTearDown(() => f.dispose(tester));
      final chosen = [reviewId(1), reviewId(2)];
      final route = Uri(
        path: '/review/quick',
        queryParameters: {
          'mode': 'review',
          'group_id': reviewId(10),
          'then': 'cloze',
          'concept_ids': chosen,
        },
      );
      f.router.go(route.toString());
      await tester.pumpAndSettle();
      Iterable<http.Request> starts() => f.calls.where(
        (request) =>
            request.method == 'POST' &&
            request.url.path.endsWith('/quick-review/sessions'),
      );
      expect(starts().single.url.queryParametersAll, {
        'group_id': [reviewId(10)],
        'question_type': ['mcq'],
        'concept_ids': chosen,
      });
      await tapReview(tester, 'option-0');
      await tapReview(tester, 'answer-submit');
      await tapReview(tester, 'review-continue');
      expect(starts(), hasLength(1));
      expect(find.text('Quick review done'), findsOneWidget);
      await tapReview(tester, 'review-continue-cloze');
      expect(starts(), hasLength(2));
      expect(starts().last.url.queryParametersAll, {
        'group_id': [reviewId(10)],
        'question_type': ['cloze'],
        'concept_ids': chosen,
      });
      expect(
        f.calls.indexOf(starts().last),
        greaterThan(
          f.calls.indexWhere((request) => request.url.path.endsWith('/answer')),
        ),
      );
      expect(find.text('I drink ______.'), findsOneWidget);
    },
  );

  testWidgets(
    'extra practice runs before the server review and honors display choices',
    (tester) async {
      final f = _ReviewFixture();
      await f.pump(tester);
      addTearDown(() => f.dispose(tester));
      f.router.go('/words/lists/${reviewId(10)}');
      await tester.pumpAndSettle();
      await tapReview(tester, 'review-notebook');
      for (final label in [
        'Show the answer right away',
        'Images',
        'Write the word',
      ]) {
        final option = find.text(label);
        await tester.ensureVisible(option);
        await tester.tap(option);
        await tester.pumpAndSettle();
      }
      await tapReview(tester, 'review-settings-start');
      expect(find.text('a hot drink'), findsOneWidget);
      expect(f.calls.where((request) => request.method != 'GET'), isEmpty);
      await tester.enterText(find.byType(TextField), 'incorrect');
      await tester.pump();
      await tester.tap(find.text('Check'));
      await tester.pumpAndSettle();
      expect(find.text('Not quite'), findsOneWidget);
      expect(find.textContaining('Answer: tea'), findsNothing);
      await tester.tap(find.text('Continue'));
      await tester.pumpAndSettle();
      expect(find.text('You finished this practice.'), findsOneWidget);
      expect(f.calls.where((request) => request.method != 'GET'), isEmpty);
      await tester.tap(find.text('Continue to scheduled review'));
      await tester.pumpAndSettle();
      final start = f.calls.singleWhere(
        (request) =>
            request.method == 'POST' &&
            request.url.path.endsWith('/quick-review/sessions'),
      );
      expect(start.url.queryParametersAll['concept_ids'], [reviewId(1)]);
      expect(start.url.queryParameters['group_id'], reviewId(10));
    },
  );
}
