import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import '../test/support/quick_review_fixture.dart';

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Quick review on Android: read-only cards, notebook MCQ, safe retry and Hanzi cloze at 320dp with enlarged text',
    (tester) async {
      final f = QuickReviewFixture()
        ..language = 'zh'
        ..mode = 'familiarize';
      await binding.setSurfaceSize(const Size(320, 740));
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      await f.pump(tester);
      expect(find.text('茶'), findsOneWidget);
      await tapReview(tester, 'flip-card');
      expect(find.text('I drink tea.'), findsOneWidget);
      expect(f.calls.every((r) => r.method == 'GET'), isTrue);
      expect(tester.takeException(), isNull);
      await binding.convertFlutterSurfaceToImage();
      await tester.pumpAndSettle();
      await binding.takeScreenshot('quick-review-familiarize-320-large');
      await tapReview(tester, 'notebook-filter');
      await tester.tap(find.text('Travel').last);
      await tester.pumpAndSettle();
      expect(find.text('1 / 1'), findsOneWidget);
      await tapReview(tester, 'mode-review');
      await tapReview(tester, 'option-0');
      f.loseAnswer = true;
      await tapReview(tester, 'answer-submit');
      await tapReview(tester, 'answer-retry');
      expect(f.answers, hasLength(1));
      expect(find.text('Chưa đúng'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await binding.takeScreenshot('quick-review-feedback-320-large');
      await tapReview(tester, 'question-type');
      await tester.tap(find.text('Điền từ').last);
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const Key('cloze-answer')));
      await tester.enterText(find.byKey(const Key('cloze-answer')), '茶');
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<FilledButton>(find.byKey(const Key('answer-submit')))
            .onPressed,
        isNotNull,
      );
      await tester.pump(const Duration(milliseconds: 200));
      await binding.takeScreenshot('quick-review-cloze-320-large');
      await tapReview(tester, 'answer-submit');
      expect(f.answers.values.last['raw_response'], {'text': '茶'});
      expect(find.text('Chưa đúng'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await f.dispose(tester);
      tester.platformDispatcher.clearTextScaleFactorTestValue();
      await binding.setSurfaceSize(null);
    },
  );
}
