import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import '../test/support/grammar_review_fixture.dart';
import '../test/support/quick_review_fixture.dart';

Future<void> _waitFor(WidgetTester tester, Finder finder) async {
  final deadline = DateTime.now().add(const Duration(seconds: 30));
  while (finder.evaluate().isEmpty && DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 100));
    await Future<void>.delayed(const Duration(milliseconds: 50));
  }
  expect(finder, findsOneWidget);
}

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Grammar review on Android uses only mocked HTTP at 320dp and 2x text',
    (tester) async {
      final f = GrammarReviewFixture()..language = 'zh';
      await binding.setSurfaceSize(const Size(320, 740));
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      try {
        await f.pump(tester);
        await _waitFor(tester, find.byKey(const Key('grammar-start')));
        expect(
          f.calls.any(
            (r) =>
                r.url.path.contains('/quick-review') ||
                r.url.path.contains('/lists'),
          ),
          isFalse,
        );
        await tapReview(tester, 'grammar-topic');
        await tester.tap(find.text('Sentence forms').last);
        await tester.pumpAndSettle();
        await tapReview(tester, 'grammar-point');
        await tester.tap(find.text('Synthetic grammar point').last);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        await binding.convertFlutterSurfaceToImage();
        await tester.pumpAndSettle();
        await binding.takeScreenshot('grammar-catalog-320-large');
        await tapReview(tester, 'grammar-start');
        await _waitFor(tester, find.byKey(const Key('grammar-option-a')));
        expect(f.calls.last.url.queryParameters, {
          'level': 'HSK1',
          'topic_key': 'sentences',
          'grammar_key': 'zh.hsk1.test',
        });
        await tapReview(tester, 'grammar-option-a');
        await tester.ensureVisible(find.byKey(const Key('grammar-check')));
        await binding.takeScreenshot('grammar-question-320-large');
        f.loseAnswer = true;
        await tapReview(tester, 'grammar-check');
        expect(
          find.text('Chưa nhận được kết quả. Bấm Kiểm tra để gửi lại.'),
          findsOneWidget,
        );
        await tapReview(tester, 'grammar-check');
        await _waitFor(tester, find.text('Stored explanation.'));
        final posts = f.calls.where((r) => r.method == 'POST').toList();
        expect(posts, hasLength(2));
        expect(posts.first.body, posts.last.body);
        expect(f.attempts, hasLength(1));
        expect(find.text('Đáp án: Option b'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.ensureVisible(find.byKey(const Key('grammar-next')));
        await binding.takeScreenshot('grammar-feedback-320-large');
        await tapReview(tester, 'grammar-next');
        await tapReview(tester, 'grammar-option-c');
        await tapReview(tester, 'grammar-check');
        await tapReview(tester, 'grammar-next');
        expect(find.text('Đã hoàn thành lượt ôn.'), findsOneWidget);
        expect(f.attempts, hasLength(2));
        await tapReview(tester, 'grammar-another-set');
        await tapReview(tester, 'grammar-start');
        f.bankHash = 'b' * 64;
        await tapReview(tester, 'grammar-option-a');
        await tapReview(tester, 'grammar-check');
        expect(
          find.text(
            'Lựa chọn ôn tập của bạn đã thay đổi. Hãy bắt đầu lại để tiếp tục.',
          ),
          findsOneWidget,
        );
        await tester.ensureVisible(
          find.byKey(const Key('grammar-another-set')),
        );
        await binding.takeScreenshot('grammar-bank-conflict-320-large');
        f.support = 'en';
        f.session.changePrincipal(reviewId(998));
        await _waitFor(
          tester,
          find.text('Content for your language is being prepared.'),
        );
        expect(find.byKey(const Key('grammar-start')), findsNothing);
        expect(tester.takeException(), isNull);
        await binding.takeScreenshot('grammar-preparing-320-large');
      } finally {
        await f.dispose(tester);
        tester.platformDispatcher.clearTextScaleFactorTestValue();
        await binding.setSurfaceSize(null);
      }
    },
  );
}
