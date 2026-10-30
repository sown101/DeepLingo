import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import '../../support/grammar_review_fixture.dart';
import '../../support/quick_review_fixture.dart';

void main() {
  Future<GrammarReviewFixture> mount(
    WidgetTester tester, [
    GrammarReviewFixture? fixture,
  ]) async {
    final f = fixture ?? GrammarReviewFixture();
    await f.pump(tester);
    addTearDown(() => f.dispose(tester));
    return f;
  }

  Future<void> choose(WidgetTester tester, String key, String label) async {
    await tapReview(tester, key);
    await tester.tap(find.text(label).last);
    await tester.pumpAndSettle();
  }

  testWidgets(
    'Review opens grammar through the real router and preserves the vocabulary scope',
    (tester) async {
      final f = await mount(tester);
      f.router.go(
        '/review?mode=familiarize&group_id=${reviewId(10)}&question_type=cloze',
      );
      await tester.pumpAndSettle();
      await tapReview(tester, 'grammar-review-open');
      expect(find.byKey(const Key('grammar-start')), findsOneWidget);
      final before = f.calls.length;
      await tapReview(tester, 'grammar-vocabulary');
      expect(
        f.router.routeInformationProvider.value.uri.queryParameters,
        containsPair('group_id', reviewId(10)),
      );
      expect(
        f.router.routeInformationProvider.value.uri.queryParameters,
        containsPair('question_type', 'cloze'),
      );
      expect(
        f.calls
            .skip(before)
            .any((r) => r.url.path.endsWith('/quick-review/sessions')),
        isTrue,
      );
    },
  );
  testWidgets(
    'catalog is read-only and questions are fetched only after choosing a level and Start',
    (tester) async {
      final f = await mount(tester);
      expect(find.text('Ôn tập ngữ pháp'), findsOneWidget);
      expect(
        find.text('Synthetic grammar point: 0 đúng, 0 sai'),
        findsOneWidget,
      );
      expect(find.text('Synthetic grammar question 1'), findsNothing);
      final requests = f.calls
          .where((r) => r.url.path.endsWith('/grammar-review'))
          .toList();
      expect(requests, hasLength(1));
      expect(requests.single.url.queryParameters, isEmpty);
      expect(
        f.calls.any(
          (r) =>
              r.url.path.contains('/lists') ||
              r.url.path.contains('/quick-review'),
        ),
        isFalse,
      );
      await choose(tester, 'grammar-topic', 'Sentence forms');
      await choose(tester, 'grammar-point', 'Synthetic grammar point');
      await tapReview(tester, 'grammar-start');
      expect(f.calls.last.url.queryParameters, {
        'level': 'A1',
        'topic_key': 'sentences',
        'grammar_key': 'en.a1.test',
      });
      expect(find.text('Synthetic grammar question 1'), findsOneWidget);
      expect(f.calls.every((r) => r.method == 'GET'), isTrue);
      expect(find.text('Stored explanation.'), findsNothing);
    },
  );
  testWidgets(
    'topic changes reset the point selector before starting another set',
    (tester) async {
      final f = await mount(tester);
      await choose(tester, 'grammar-topic', 'Sentence forms');
      await choose(tester, 'grammar-point', 'Synthetic grammar point');
      await choose(tester, 'grammar-topic', 'Verb forms');
      expect(find.text('Tất cả điểm'), findsOneWidget);
      await tapReview(tester, 'grammar-start');
      expect(f.calls.last.url.queryParameters, {
        'level': 'A1',
        'topic_key': 'verbs',
      });
    },
  );
  testWidgets(
    'server result alone reveals correctness, answer and explanation, then refreshes private totals',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      expect(
        tester
            .widget<FilledButton>(find.byKey(const Key('grammar-check')))
            .onPressed,
        isNull,
      );
      await tapReview(tester, 'grammar-option-a');
      f.answerPending = Completer<http.Response>();
      await tester.ensureVisible(find.byKey(const Key('grammar-check')));
      await tester.tap(find.byKey(const Key('grammar-check')));
      await tester.pump();
      expect(find.text('Chưa đúng'), findsNothing);
      expect(find.text('Stored explanation.'), findsNothing);
      final body = jsonDecode(f.calls.last.body) as Map<String, dynamic>;
      expect(body.keys.toSet(), {
        'question_id',
        'selected_option_id',
        'attempt_id',
        'bank_hash',
      });
      expect(body['selected_option_id'], 'a');
      expect(body['bank_hash'], 'a' * 64);
      expect(
        body['attempt_id'],
        matches(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'),
      );
      f.answerPending!.complete(f.grade(body));
      await tester.pumpAndSettle();
      expect(find.text('Chưa đúng'), findsOneWidget);
      expect(find.text('Đáp án: Option b'), findsOneWidget);
      expect(find.text('Stored explanation.'), findsOneWidget);
      await tapReview(tester, 'grammar-another-set');
      expect(
        find.text('Synthetic grammar point: 0 đúng, 1 sai'),
        findsOneWidget,
      );
      expect(
        f.calls
            .where((r) => r.method == 'POST')
            .every((r) => r.url.path.endsWith('/grammar-review/answers')),
        isTrue,
      );
    },
  );
  testWidgets(
    'lost response locks the original selection and retries the identical attempt and hash',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-a');
      f.loseAnswer = true;
      await tapReview(tester, 'grammar-check');
      expect(
        find.text('Chưa nhận được kết quả. Bấm Kiểm tra để gửi lại.'),
        findsOneWidget,
      );
      final other = tester.widget<OutlinedButton>(
        find.byKey(const Key('grammar-option-c')),
      );
      expect(other.onPressed, isNull);
      await tapReview(tester, 'grammar-check');
      final requests = f.calls.where((r) => r.method == 'POST').toList();
      expect(requests, hasLength(2));
      expect(requests.first.body, requests.last.body);
      expect(f.attempts, hasLength(1));
      expect(find.text('Stored explanation.'), findsOneWidget);
    },
  );
  testWidgets(
    'each next question gets a new attempt and completion has no local grade computation',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      for (var n = 1; n <= 2; n++) {
        expect(find.text('Câu $n/2'), findsOneWidget);
        await tapReview(tester, 'grammar-option-a');
        await tapReview(tester, 'grammar-check');
        await tapReview(tester, 'grammar-next');
      }
      expect(f.attempts, hasLength(2));
      expect(find.text('Đã hoàn thành lượt ôn.'), findsOneWidget);
      expect(find.byKey(const Key('grammar-check')), findsNothing);
    },
  );
  testWidgets(
    '409 attempt conflict never changes the selection or retries with a new attempt silently',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-a');
      f.conflict = 'attempt_conflict';
      await tapReview(tester, 'grammar-check');
      expect(
        find.text(
          'Bài nộp ban đầu xung đột với phản hồi đã lưu. Nó chưa bị thay thế.',
        ),
        findsOneWidget,
      );
      expect(
        tester
            .widget<OutlinedButton>(find.byKey(const Key('grammar-option-b')))
            .onPressed,
        isNull,
      );
      expect(
        tester
            .widget<FilledButton>(find.byKey(const Key('grammar-check')))
            .onPressed,
        isNull,
      );
      expect(f.calls.where((r) => r.method == 'POST'), hasLength(1));
      expect(find.text('Stored explanation.'), findsNothing);
    },
  );
  testWidgets(
    '409 bank mismatch requires an explicit new set with a fresh hash and attempt',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-a');
      f.bankHash = 'b' * 64;
      await tapReview(tester, 'grammar-check');
      expect(
        find.text(
          'Lựa chọn ôn tập của bạn đã thay đổi. Hãy bắt đầu lại để tiếp tục.',
        ),
        findsOneWidget,
      );
      final old = jsonDecode(f.calls.last.body) as Map<String, dynamic>;
      await tapReview(tester, 'grammar-another-set');
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-c');
      await tapReview(tester, 'grammar-check');
      final fresh = jsonDecode(
        f.calls.lastWhere((r) => r.method == 'POST').body,
      ) as Map<String, dynamic>;
      expect(fresh['bank_hash'], 'b' * 64);
      expect(fresh['attempt_id'], isNot(old['attempt_id']));
      expect(f.attempts, hasLength(1));
    },
  );
  testWidgets(
    'non-Vietnamese support cannot start or answer even if a bank is unexpectedly returned',
    (tester) async {
      final f = await mount(
        tester,
        GrammarReviewFixture()
          ..support = 'en'
          ..forceUnsupportedBank = true,
      );
      expect(
        find.text('Content for your language is being prepared.'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('grammar-start')), findsNothing);
      expect(f.calls.every((r) => r.method == 'GET'), isTrue);
    },
  );
  testWidgets(
    'unapproved banks and empty batches show honest preparation and completion states',
    (tester) async {
      final f = await mount(tester, GrammarReviewFixture()..approved = false);
      expect(
        find.text('Nội dung cho ngôn ngữ của bạn đang được chuẩn bị.'),
        findsOneWidget,
      );
      f.approved = true;
      f.emptyBatch = true;
      f.router.go('/library');
      await tester.pumpAndSettle();
      f.router.go('/review?mode=grammar');
      await tester.pumpAndSettle();
      // Re-enter through Vocabulary so the screen is rebuilt rather than relying on a hidden tab refresh.
      await tapReview(tester, 'grammar-vocabulary');
      await tapReview(tester, 'grammar-review-open');
      await tapReview(tester, 'grammar-start');
      expect(find.text('Đã hoàn thành lượt ôn.'), findsOneWidget);
      expect(f.attempts, isEmpty);
    },
  );
  testWidgets(
    'catalog and batch read failures retry without writing learner state',
    (tester) async {
      final f = await mount(tester, GrammarReviewFixture()..failCatalog = true);
      expect(find.byKey(const Key('grammar-retry')), findsOneWidget);
      f.failCatalog = false;
      await tapReview(tester, 'grammar-retry');
      f.failBatch = true;
      await tapReview(tester, 'grammar-start');
      expect(find.text('Không tải được câu hỏi. Hãy thử lại.'), findsOneWidget);
      f.failBatch = false;
      await tapReview(tester, 'grammar-start');
      expect(find.text('Synthetic grammar question 1'), findsOneWidget);
      expect(f.attempts, isEmpty);
    },
  );
  testWidgets(
    'malformed catalog or grade fails closed with the pending choice locked',
    (tester) async {
      final f = await mount(
        tester,
        GrammarReviewFixture()..malformedCatalog = true,
      );
      expect(find.byKey(const Key('grammar-start')), findsNothing);
      expect(find.byKey(const Key('grammar-retry')), findsOneWidget);
      f.malformedCatalog = false;
      await tapReview(tester, 'grammar-retry');
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-a');
      f.malformedGrade = true;
      await tapReview(tester, 'grammar-check');
      expect(find.text('Stored explanation.'), findsNothing);
      expect(
        tester
            .widget<OutlinedButton>(find.byKey(const Key('grammar-option-b')))
            .onPressed,
        isNull,
      );
    },
  );
  testWidgets(
    'changing accounts discards pending grammar state and ignores late grading responses',
    (tester) async {
      final f = await mount(tester);
      await tapReview(tester, 'grammar-start');
      await tapReview(tester, 'grammar-option-a');
      f.answerPending = Completer<http.Response>();
      await tester.ensureVisible(find.byKey(const Key('grammar-check')));
      await tester.tap(find.byKey(const Key('grammar-check')));
      await tester.pump();
      final body = jsonDecode(f.calls.last.body) as Map<String, dynamic>;
      f.session.changePrincipal(reviewId(998));
      await tester.pump();
      f.answerPending!.complete(f.grade(body));
      await tester.pumpAndSettle();
      expect(find.text('Stored explanation.'), findsNothing);
      expect(
        find.text('Synthetic grammar point: 0 đúng, 0 sai'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('grammar-start')), findsOneWidget);
    },
  );
  testWidgets(
    'Chinese grammar at 320dp and 2x text remains scrollable and answerable',
    (tester) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
        tester.platformDispatcher.clearTextScaleFactorTestValue();
      });
      final f = await mount(tester, GrammarReviewFixture()..language = 'zh');
      await tapReview(tester, 'grammar-start');
      expect(f.calls.last.url.queryParameters, {'level': 'HSK1'});
      await tapReview(tester, 'grammar-option-d');
      await tapReview(tester, 'grammar-check');
      await tapReview(tester, 'grammar-next');
      expect(tester.takeException(), isNull);
    },
  );
}
