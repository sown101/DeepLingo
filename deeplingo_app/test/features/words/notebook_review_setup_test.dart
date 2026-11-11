import 'package:deeplingo_app/features/words/domain/notebook_review.dart';
import 'package:deeplingo_app/features/words/domain/notebooks.dart';
import 'package:deeplingo_app/features/words/presentation/notebook_review_setup.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/quick_review_fixture.dart';

NotebookReviewPlan plan(
  String scope,
  Set<NotebookReviewType> types, {
  int count = 2,
  bool whole = false,
}) => NotebookReviewPlan(
  scope: scope,
  conceptIds: [for (var n = 1; n <= count; n++) reviewId(n)],
  types: types,
  wholeScope: whole,
  showAnswer: true,
  images: true,
  reading: true,
);

void main() {
  final notebook = reviewId(10);
  test(
    'review href selects question types and keeps repeated concept selectors',
    () {
      final mcq = plan(notebook, {NotebookReviewType.mcq}).reviewHref!;
      expect(mcq.path, '/review/quick');
      expect(mcq.queryParametersAll, {
        'mode': ['review'],
        'group_id': [notebook],
        'concept_ids': [reviewId(1), reviewId(2)],
      });
      final cloze = plan(notebook, {NotebookReviewType.cloze}).reviewHref!;
      expect(cloze.queryParameters['question_type'], 'cloze');
      expect(cloze.queryParameters.containsKey('then'), isFalse);
      final both = plan(notebook, {
        NotebookReviewType.mcq,
        NotebookReviewType.cloze,
      }).reviewHref!;
      expect(both.queryParameters['then'], 'cloze');
      expect(both.queryParameters.containsKey('question_type'), isFalse);
      expect(plan(notebook, {NotebookReviewType.match}).reviewHref, isNull);
    },
  );

  test('partial selections and level scopes retain the first 50 words', () {
    const types = {NotebookReviewType.mcq};
    for (final scope in [notebook, 'level-4', 'all']) {
      final limited = plan(scope, types, count: 60).reviewHref!;
      expect(limited.queryParametersAll['concept_ids'], [
        for (var n = 1; n <= 50; n++) reviewId(n),
      ]);
      expect(notebookReviewIsCapped(scope, 60, false), isTrue);
    }
    for (final scope in [notebook, 'all']) {
      final unfiltered = plan(scope, types, count: 60, whole: true).reviewHref!;
      expect(unfiltered.queryParametersAll.containsKey('concept_ids'), isFalse);
      expect(
        unfiltered.queryParameters['group_id'],
        scope == 'all' ? null : notebook,
      );
      expect(notebookReviewIsCapped(scope, 60, true), isFalse);
    }
    final level = plan('level-4', types, count: 60, whole: true).reviewHref!;
    expect(level.queryParametersAll['concept_ids'], hasLength(50));
    expect(level.queryParameters.containsKey('group_id'), isFalse);
    expect(notebookReviewIsCapped('level-4', 60, true), isTrue);
  });

  testWidgets('settings select words, display options and question types', (
    tester,
  ) async {
    NotebookReviewPlan? result;
    final words = [
      for (var n = 1; n <= 6; n++)
        NotebookMember.fromJson({
          'concept_id': reviewId(n),
          'text': 'term $n',
          'status': 'active',
          'rung': 0,
        }),
    ];
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                result = await showModalBottomSheet<NotebookReviewPlan>(
                  context: context,
                  isScrollControlled: true,
                  builder: (_) =>
                      NotebookReviewSetup(scope: notebook, words: words),
                );
              },
              child: const Text('Open'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    expect(find.text('Review settings'), findsOneWidget);
    expect(find.text('Words: 5'), findsOneWidget);
    final start = find.byKey(const Key('review-settings-start'));
    bool enabled() => tester.widget<FilledButton>(start).onPressed != null;
    for (var n = 1; n <= 5; n++) {
      await tester.tap(find.byKey(ValueKey('review-word-${reviewId(n)}')));
      await tester.pump();
    }
    expect(enabled(), isFalse);
    await tester.tap(find.text('Select all'));
    await tester.pump();
    expect(find.text('Words: 6'), findsOneWidget);

    Future<void> toggle(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    for (final label in [
      'Show the answer right away',
      'Images',
      'Show reading',
    ]) {
      await toggle(find.text(label));
    }
    await toggle(find.byKey(const Key('review-type-mcq')));
    expect(enabled(), isFalse);
    await toggle(find.byKey(const Key('review-type-cloze')));
    await toggle(find.byKey(const Key('review-type-order')));
    expect(enabled(), isTrue);
    await tester.tap(start);
    await tester.pumpAndSettle();
    expect(result?.types, {NotebookReviewType.cloze, NotebookReviewType.order});
    expect(result?.conceptIds, hasLength(6));
    expect(result?.wholeScope, isTrue);
    expect(result?.showAnswer, isFalse);
    expect(result?.images, isFalse);
    expect(result?.reading, isFalse);
  });
}
