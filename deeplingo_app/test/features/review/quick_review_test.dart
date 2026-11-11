import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';
import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';

import '../../support/quick_review_fixture.dart';

void main() {
  Future<QuickReviewFixture> mount(
    WidgetTester tester, [
    QuickReviewFixture? fixture,
  ]) async {
    final f = fixture ?? QuickReviewFixture();
    await f.pump(tester);
    addTearDown(() => f.dispose(tester));
    return f;
  }

  testWidgets(
    'Familiarize flips, switches direction and orders only eligible saved words without writes',
    (tester) async {
      final f = await mount(tester, QuickReviewFixture()..mode = 'familiarize');
      final reviewReads = f.calls
          .where(
            (r) =>
                r.method == 'GET' &&
                r.url.path.endsWith('/words') &&
                r.url.queryParameters['recognition_only'] == 'true',
          )
          .toList();
      expect(reviewReads, hasLength(1));
      final reviewRead = reviewReads.single;
      final reviewReadIndex = f.calls.indexOf(reviewRead);
      expect(reviewRead.url.queryParameters['language_code'], f.language);
      expect(find.text('tea'), findsOneWidget);
      expect(find.text('1 / 3'), findsOneWidget);
      await tapReview(tester, 'flip-card');
      expect(find.text('I drink tea.'), findsOneWidget);
      expect(find.textContaining('Fixture dictionary'), findsOneWidget);
      await tapReview(tester, 'card-next');
      expect(find.text('word-2'), findsOneWidget);
      await tapReview(tester, 'card-next');
      expect(find.text('word-3'), findsOneWidget);
      await tapReview(tester, 'card-previous');
      expect(find.text('word-2'), findsOneWidget);
      await tapReview(tester, 'card-direction');
      expect(find.text('meaning-2'), findsOneWidget);
      expect(f.calls.every((r) => r.method == 'GET'), isTrue);
      expect(f.calls.any((r) => r.url.path.contains('/sessions')), isFalse);
      final exampleReads = f.calls.where(
        (r) => r.url.path.endsWith('/examples'),
      );
      expect(exampleReads, isNotEmpty);
      expect(f.calls.indexOf(exampleReads.first), greaterThan(reviewReadIndex));
    },
  );
  testWidgets('notebook filters Familiarize and both graded question types', (
    tester,
  ) async {
    final f = await mount(tester, QuickReviewFixture()..mode = 'familiarize');
    await tapReview(tester, 'notebook-filter');
    await tester.tap(find.text('Travel').last);
    await tester.pumpAndSettle();
    expect(find.text('1 / 1'), findsOneWidget);
    await tapReview(tester, 'mode-review');
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    expect(
      f.calls
          .lastWhere((r) => r.method == 'POST')
          .url
          .queryParameters['group_id'],
      reviewId(10),
    );
    await tapReview(tester, 'question-type');
    await tester.tap(find.text('Điền từ').last);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    expect(f.calls.lastWhere((r) => r.method == 'POST').url.queryParameters, {
      'group_id': reviewId(10),
      'question_type': 'cloze',
    });
    expect(
      f.calls
          .lastWhere((r) => r.url.path.endsWith('/quick-review'))
          .url
          .queryParameters['question_type'],
      'cloze',
    );
  });
  testWidgets(
    'Quick review shares the serialized pending store and preserves another feature record',
    (tester) async {
      final f = await mount(tester);
      final store = tester
          .element(find.byKey(const Key('answer-submit')))
          .read<PendingAttemptStore?>();
      expect(
        store,
        isNotNull,
        reason: 'Use the same pending store as the other activity flows.',
      );
      final other = await store!.prepare(
        'practice:fixture',
        reviewId(800),
        reviewId(801),
        const TextActivityAnswer('fixture response'),
      );
      f.loseAnswer = true;
      await tapReview(tester, 'option-0');
      await tapReview(tester, 'answer-submit');
      await tapReview(tester, 'answer-retry');
      expect(
        (await store.read('practice:fixture'))!.submissionId,
        other.submissionId,
      );
      expect(f.answers, hasLength(1));
    },
  );
  testWidgets(
    'the enabled submit label has readable contrast against its button',
    (tester) async {
      await mount(tester);
      await tapReview(tester, 'option-0');
      final label = tester.element(find.text('Kiểm tra'));
      final rendered = tester.renderObject<RenderParagraph>(
        find.text('Kiểm tra'),
      );
      final style = rendered.text.style ?? DefaultTextStyle.of(label).style;
      final foreground = style.foreground?.color ?? style.color!;
      final material = tester.widget<Material>(
        find
            .descendant(
              of: find.byKey(const Key('answer-submit')),
              matching: find.byType(Material),
            )
            .first,
      );
      final a = foreground.computeLuminance();
      final b = material.color!.computeLuminance();
      final contrast =
          (a > b ? a + 0.05 : b + 0.05) / (a > b ? b + 0.05 : a + 0.05);
      expect(contrast, greaterThanOrEqualTo(4.5));
    },
  );
  testWidgets('MCQ uses one-step server grading and continues across batches', (
    tester,
  ) async {
    final f = await mount(tester);
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    await tapReview(tester, 'option-0');
    await tapReview(tester, 'answer-submit');
    expect(find.text('Chưa đúng'), findsOneWidget);
    expect(f.answers.values.single['raw_response'], {'selected_option': 0});
    await tapReview(tester, 'review-continue');
    expect(f.batch, 2);
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    await tapReview(tester, 'option-2');
    await tapReview(tester, 'answer-submit');
    expect(f.answers, hasLength(2));
    f.exhausted = true;
    await tapReview(tester, 'review-continue');
    expect(find.text('Đã ôn nhanh xong'), findsOneWidget);
    expect(
      f.calls.any(
        (r) =>
            r.url.path.contains('/attempts') || r.url.path.contains('/assess'),
      ),
      isFalse,
    );
  });
  testWidgets('lost answer retries the same body after leaving and returning', (
    tester,
  ) async {
    final f = await mount(tester);
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    f.loseAnswer = true;
    await tapReview(tester, 'option-1');
    await tapReview(tester, 'answer-submit');
    expect(find.byKey(const Key('answer-retry')), findsOneWidget);
    f.router.go('/library');
    await tester.pumpAndSettle();
    f.router.go('/review');
    await tester.pumpAndSettle();
    await tapReview(tester, 'answer-retry');
    final requests = f.calls
        .where((r) => r.url.path.endsWith('/answer'))
        .toList();
    expect(requests, hasLength(2));
    expect(requests.first.body, requests.last.body);
    expect(f.answers, hasLength(1));
    expect(find.text('Chưa đúng'), findsOneWidget);
  });
  testWidgets(
    'Cloze sends Hanzi unchanged and displays server result, not local grading',
    (tester) async {
      final f = await mount(tester, QuickReviewFixture()..language = 'zh');
      await tapReview(tester, 'question-type');
      await tester.tap(find.text('Điền từ').last);
      await tester.pumpAndSettle();
      expect(
        find.text('Tiếng Trung: nhập chữ Hán, không dùng pinyin.'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('answer-submit')), findsOneWidget);
      await tester.enterText(find.byKey(const Key('cloze-answer')), '茶');
      await tester.pump();
      await tapReview(tester, 'answer-submit');
      expect(f.answers.values.single['raw_response'], {'text': '茶'});
      expect(find.text('Chưa đúng'), findsOneWidget);
    },
  );
  testWidgets(
    'skip and restore use only the approved selectors, with no answer',
    (tester) async {
      final f = await mount(tester);
      expect(find.byKey(const Key('answer-submit')), findsOneWidget);
      await tapReview(tester, 'review-skip');
      expect(f.skipped, contains(reviewId(1)));
      expect(f.answers, isEmpty);
      await tapReview(tester, 'skips-toggle');
      await tapReview(tester, 'restore-${reviewId(1)}');
      expect(f.skipped, isNot(contains(reviewId(1))));
      expect(
        f.calls.lastWhere((r) => r.method == 'DELETE').url.path,
        endsWith('/skips/${reviewId(1)}'),
      );
    },
  );
  testWidgets(
    'read errors retry without writes and wrong-language notebooks fail closed',
    (tester) async {
      final f = await mount(
        tester,
        QuickReviewFixture()
          ..mode = 'familiarize'
          ..failWords = true,
      );
      expect(find.byKey(const Key('cards-retry')), findsOneWidget);
      f.failWords = false;
      await tapReview(tester, 'cards-retry');
      expect(find.text('tea'), findsOneWidget);
      f.badNotebookLanguage = true;
      await tapReview(tester, 'notebook-filter');
      await tester.tap(find.text('Travel').last);
      await tester.pumpAndSettle();
      expect(
        find.text('Không tải được sổ tay cho ngôn ngữ này.'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('flip-card')), findsNothing);
      expect(f.calls.every((r) => r.method == 'GET'), isTrue);
    },
  );
  testWidgets('notebooks and saved examples have independent retries', (
    tester,
  ) async {
    final f = await mount(tester, QuickReviewFixture()..failLists = true);
    expect(find.byKey(const Key('notebooks-retry')), findsOneWidget);
    f.failLists = false;
    await tapReview(tester, 'notebooks-retry');
    f.failExamples = true;
    await tapReview(tester, 'mode-familiarize');
    await tapReview(tester, 'flip-card');
    expect(find.byKey(const Key('example-retry')), findsOneWidget);
    f.failExamples = false;
    await tapReview(tester, 'example-retry');
    expect(find.text('I drink tea.'), findsOneWidget);
  });
  testWidgets('malformed questions never expose answer controls', (
    tester,
  ) async {
    final f = await mount(tester, QuickReviewFixture()..malformed = true);
    expect(find.byKey(const Key('answer-submit')), findsNothing);
    expect(find.byKey(const Key('review-retry')), findsOneWidget);
    expect(f.answers, isEmpty);
  });
  testWidgets(
    'a rebuilt app replays the durable pending submission before starting another batch',
    (tester) async {
      final first = QuickReviewFixture();
      await first.pump(tester);
      first.loseAnswer = true;
      await tapReview(tester, 'option-2');
      await tapReview(tester, 'answer-submit');
      final request = first.calls
          .singleWhere((r) => r.url.path.endsWith('/answer'))
          .body;
      expect(first.storage.value, isNotNull);
      await first.dispose(tester);
      final restarted = QuickReviewFixture(storage: first.storage);
      restarted.answers.addAll(first.answers);
      await restarted.pump(tester);
      expect(
        restarted.calls.singleWhere((r) => r.url.path.endsWith('/answer')).body,
        request,
      );
      expect(
        restarted.calls.any(
          (r) => r.method == 'POST' && r.url.path.endsWith('/sessions'),
        ),
        isFalse,
      );
      expect(restarted.answers, hasLength(1));
      expect(restarted.storage.value, isNull);
      expect(find.text('Chưa đúng'), findsOneWidget);
      await restarted.dispose(tester);
    },
  );
  testWidgets('409 answered moves on, submission conflict keeps retry safe', (
    tester,
  ) async {
    final f = await mount(tester);
    expect(find.byKey(const Key('answer-submit')), findsOneWidget);
    f.answerConflict = 'submission_conflict';
    await tapReview(tester, 'option-0');
    await tapReview(tester, 'answer-submit');
    expect(find.byKey(const Key('answer-retry')), findsOneWidget);
    f.answerConflict = 'activity_answered';
    f.finished = true;
    f.exhausted = true;
    await tapReview(tester, 'answer-retry');
    expect(find.byKey(const Key('answer-retry')), findsNothing);
  });
  testWidgets(
    'late answer from another principal is hidden and pending data cleared',
    (tester) async {
      final f = await mount(tester);
      expect(find.byKey(const Key('answer-submit')), findsOneWidget);
      f.delayedAnswer = Completer<http.Response>();
      await tapReview(tester, 'option-0');
      await tester.ensureVisible(find.byKey(const Key('answer-submit')));
      await tester.tap(find.byKey(const Key('answer-submit')));
      await tester.pump();
      f.session.changePrincipal(reviewId(998));
      await tester.pump();
      f.delayedAnswer!.complete(
        f.response({
          'outcome': 'correct',
          'correct': true,
          'score': 1,
          'feedback_text': 'Correct.',
        }),
      );
      await tester.pumpAndSettle();
      expect(find.text('Đúng'), findsNothing);
      expect(f.storage.value, isNull);
    },
  );
  testWidgets('English support and 320dp large text remain usable', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
      tester.platformDispatcher.clearTextScaleFactorTestValue();
    });
    await mount(tester, QuickReviewFixture()..support = 'en');
    expect(find.text('Quick review'), findsOneWidget);
    await tapReview(tester, 'mode-familiarize');
    await tapReview(tester, 'flip-card');
    await tapReview(tester, 'card-next');
    expect(tester.takeException(), isNull);
  });
}
