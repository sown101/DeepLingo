import 'package:deeplingo_app/core/l10n/review_strings.dart';

import 'dart:async';

import 'package:http/http.dart' as http;

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/notebooks_profile_fixture.dart';
import '../../support/quick_review_fixture.dart';

Future<void> press(WidgetTester tester, String key) async {
  await tester.pumpAndSettle();
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Future<NotebooksProfileFixture> open(
  WidgetTester tester,
  String path, {
  NotebooksProfileFixture? fixture,
}) async {
  final f = fixture ?? NotebooksProfileFixture();
  await f.pump(tester);
  addTearDown(() => f.dispose(tester));
  f.router.go(path);
  await tester.pumpAndSettle();
  return f;
}

void main() {
  testWidgets(
    'notebooks create and import server batches without local word resolution',
    (tester) async {
      final f = await open(tester, '/words/lists');
      expect(find.byKey(const Key('notebook-name')), findsOneWidget);
      expect(f.requests('POST', '/lists'), isEmpty);
      await tester.enterText(
        find.byKey(const Key('notebook-name')),
        'Travel 2',
      );
      await press(tester, 'create-notebook');
      expect(jsonDecode(f.requests('POST', '/lists').single.body), {
        'language_code': 'en',
        'name': 'Travel 2',
      });
      await tester.enterText(
        find.byKey(const Key('import-text')),
        List.generate(51, (i) => 'word-$i').join('\n'),
      );
      await press(tester, 'import-words');
      final batches = f.requests('POST', '/import');
      expect(batches, hasLength(2));
      expect(
        (jsonDecode(batches.first.body)['text'] as String).split('\n'),
        hasLength(50),
      );
      expect(jsonDecode(batches.last.body), {'text': 'word-50'});
      expect(f.imported, 51);
    },
  );
  testWidgets('failed import stops then safe retry sends the original text', (
    tester,
  ) async {
    final f = await open(tester, '/words/lists/${reviewId(700)}');
    f.failImport = true;
    await tester.enterText(find.byKey(const Key('import-text')), 'tea\nbank');
    await press(tester, 'import-words');
    expect(f.requests('POST', '/import'), hasLength(1));
    expect(find.byKey(const Key('import-error')), findsOneWidget);
    await press(tester, 'import-words');
    expect(
      f.requests('POST', '/import').map((r) => r.body).toSet(),
      hasLength(1),
    );
  });
  testWidgets(
    'waiting meaning and membership send only selectors; notebook review uses group id',
    (tester) async {
      final f = await open(tester, '/words/lists/${reviewId(700)}');
      await press(tester, 'choose-${reviewId(710)}-sense-bank');
      expect(
        jsonDecode(f.requests('PUT', '/lines/${reviewId(710)}').single.body),
        {'entry_id': reviewId(720), 'sense_id': 'sense-bank'},
      );
      await press(tester, 'remove-member-${reviewId(20)}');
      expect(
        f.requests('DELETE', '/lists/${reviewId(700)}/words/${reviewId(20)}'),
        hasLength(1),
      );
      expect(
        f.requests('DELETE', '/learner/me/words/${reviewId(20)}'),
        isEmpty,
      );
      await press(tester, 'review-notebook');
      expect(
        f.router.routeInformationProvider.value.uri.queryParameters['group_id'],
        reviewId(700),
      );
    },
  );
  testWidgets(
    'topic proposal never applies before a separate confirmation per group and retries identical selectors',
    (tester) async {
      final f = await open(tester, '/words/lists');
      await press(tester, 'topic-suggestions');
      await press(tester, 'topic-word-${reviewId(20)}');
      expect(f.requests('POST', '/topic-proposals'), isEmpty);
      await press(tester, 'propose-groups');
      expect(jsonDecode(f.requests('POST', '/topic-proposals').single.body), {
        'concept_ids': [reviewId(20)],
      });
      expect(f.requests('POST', '/apply-topic-proposal'), isEmpty);
      f.failApply = true;
      await press(tester, 'confirm-group-0');
      expect(f.requests('POST', '/apply-topic-proposal'), hasLength(1));
      await press(tester, 'confirm-group-0');
      expect(
        f.requests('POST', '/apply-topic-proposal').map((r) => r.body).toSet(),
        hasLength(1),
      );
      expect(
        jsonDecode(f.requests('POST', '/apply-topic-proposal').last.body),
        {
          'name': 'Food',
          'concept_ids': [reviewId(20)],
        },
      );
      await press(tester, 'discard-proposal');
      expect(f.requests('POST', '/apply-topic-proposal'), hasLength(2));
    },
  );
  testWidgets('invalid topic selectors cannot be confirmed', (tester) async {
    final f = await open(
      tester,
      '/words/lists',
      fixture: NotebooksProfileFixture()
        ..proposal = [
          {
            'name': 'Food',
            'concept_ids': [reviewId(666)],
          },
        ],
    );
    await press(tester, 'topic-suggestions');
    await press(tester, 'topic-word-${reviewId(20)}');
    await press(tester, 'propose-groups');
    expect(find.byKey(const Key('proposal-error')), findsOneWidget);
    expect(find.byKey(const Key('confirm-group-0')), findsNothing);
    expect(f.requests('POST', '/apply-topic-proposal'), isEmpty);
  });
  testWidgets('profile grants revokes and deletes signals independently', (
    tester,
  ) async {
    final f = await open(tester, '/profile');
    expect(find.byKey(const Key('voice-consent')), findsOneWidget);
    expect(f.requests('PUT', '/agent/consent'), isEmpty);
    await press(tester, 'voice-allow');
    expect(jsonDecode(f.requests('PUT', '/agent/consent').single.body), {
      'granted': true,
    });
    await press(tester, 'voice-revoke');
    expect(jsonDecode(f.requests('PUT', '/agent/consent').last.body), {
      'granted': false,
    });
    expect(f.calls.where((r) => r.method == 'DELETE'), isEmpty);
    await press(tester, 'delete-signal-${reviewId(801)}');
    expect(f.signals, hasLength(1));
    await press(tester, 'delete-all-signals');
    expect(f.requests('DELETE', '/agent/signals'), hasLength(1));
    expect(f.signals, isEmpty);
  });
  testWidgets(
    'profile language level save refreshes the app locale from server',
    (tester) async {
      final f = await open(tester, '/profile');
      expect(
        find.byKey(const Key('profile-learning-language')),
        findsOneWidget,
      );
      await press(tester, 'profile-learning-language');
      await tester.tap(find.text('Chinese').last);
      await tester.pumpAndSettle();
      await press(tester, 'profile-support-language');
      await tester.tap(find.text('English').last);
      await tester.pumpAndSettle();
      await press(tester, 'profile-declared-level');
      await tester.tap(find.text('HSK3').last);
      await tester.pumpAndSettle();
      await press(tester, 'save-profile');
      expect(jsonDecode(f.requests('PUT', '/language-profile').single.body), {
        'learning_language': 'zh',
        'support_language': 'en',
        'declared_level': 'HSK3',
      });
      expect(find.text('Profile'), findsWidgets);
      expect(find.text('Hồ sơ'), findsNothing);
    },
  );
  testWidgets(
    'download saves export JSON and account deletion requires exact DELETE then clears auth',
    (tester) async {
      Map<Object?, Object?>? saved;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('deeplingo/export'),
        (call) async {
          expect(call.method, 'saveExport');
          saved = call.arguments as Map<Object?, Object?>;
          return true;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          const MethodChannel('deeplingo/export'),
          null,
        ),
      );
      final f = await open(tester, '/profile');
      await press(tester, 'download-data');
      expect(
        jsonDecode(saved!['json'] as String)['format'],
        'deeplingo-learner-export-v1',
      );
      await press(tester, 'delete-account-open');
      await tester.enterText(
        find.byKey(const Key('delete-account-confirmation')),
        'DELETE ',
      );
      await tester.pump();
      expect(
        tester
            .widget<ElevatedButton>(
              find.byKey(const Key('delete-account-submit')),
            )
            .onPressed,
        isNull,
      );
      expect(f.requests('POST', '/account/delete'), isEmpty);
      f.failDelete = true;
      await tester.enterText(
        find.byKey(const Key('delete-account-confirmation')),
        'DELETE',
      );
      await tester.pump();
      await press(tester, 'delete-account-submit');
      expect(f.session.principalId, isNotNull);
      await press(tester, 'delete-account-submit');
      expect(jsonDecode(f.requests('POST', '/account/delete').last.body), {
        'confirm': 'DELETE',
      });
      expect(f.session.principalId, isNull);
    },
  );
  testWidgets(
    'My words renders server rung and pauses resumes with selectors only',
    (tester) async {
      final f = await open(tester, '/words');
      expect(find.byKey(Key('word-stage-${reviewId(20)}')), findsOneWidget);
      expect(find.textContaining('R3'), findsWidgets);
      expect(find.textContaining('Mastery'), findsNothing);
      await press(tester, 'pause-${reviewId(20)}');
      expect(
        jsonDecode(
          f.requests('PUT', '/words/${reviewId(20)}/status').single.body,
        ),
        {'status': 'suspended'},
      );
      await press(tester, 'resume-${reviewId(20)}');
      expect(
        jsonDecode(
          f.requests('PUT', '/words/${reviewId(20)}/status').last.body,
        ),
        {'status': 'active'},
      );
    },
  );

  testWidgets(
    'switching authenticated principals reloads the app profile and locale',
    (tester) async {
      final f = await open(tester, '/profile');
      expect(f.onboarding.state.profile.supportLanguageCode, 'vi');
      f.support = 'en';
      f.language = 'zh';
      f.level = 'HSK2';
      f.signals.clear();
      f.session.changePrincipal(reviewId(998));
      await tester.pumpAndSettle();
      expect(f.onboarding.state.profile.supportLanguageCode, 'en');
      f.router.go('/profile');
      await tester.pumpAndSettle();
      expect(find.text('Profile'), findsWidgets);
      expect(find.byKey(Key('delete-signal-${reviewId(801)}')), findsNothing);
    },
  );
  testWidgets(
    'an export from the previous account cannot reach the save picker',
    (tester) async {
      var saves = 0;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('deeplingo/export'),
        (call) async {
          saves++;
          return true;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          const MethodChannel('deeplingo/export'),
          null,
        ),
      );
      final f = await open(tester, '/profile');
      final pending = Completer<http.Response>();
      f.delayedExport = pending;
      await press(tester, 'download-data');
      expect(f.requests('GET', '/export'), hasLength(1));
      f.session.changePrincipal(reviewId(998));
      await tester.pumpAndSettle();
      pending.complete(
        f.response({
          'format': 'deeplingo-learner-export-v1',
          'private': 'old-account-fixture',
        }),
      );
      await tester.pumpAndSettle();
      expect(saves, 0);
      expect(find.textContaining('old-account-fixture'), findsNothing);
    },
  );
  testWidgets(
    'unknown personalization codes are not rendered and settings can retry',
    (tester) async {
      final fixture = NotebooksProfileFixture();
      fixture.signals[0]['code'] = 'private free text';
      final f = await open(tester, '/profile', fixture: fixture);
      expect(find.byKey(const Key('retry-agent-settings')), findsOneWidget);
      expect(find.textContaining('private free text'), findsNothing);
      f.signals.clear();
      await press(tester, 'retry-agent-settings');
      expect(find.byKey(const Key('voice-consent')), findsOneWidget);
      expect(f.calls.where((r) => r.method == 'DELETE'), isEmpty);
    },
  );
  testWidgets(
    'import respects both character and line bounds without changing pasted meanings',
    (tester) async {
      final f = await open(tester, '/words/lists/${reviewId(700)}');
      final lines = List.generate(
        60,
        (i) => 'word-$i, ${List.filled(280, 'g').join()}',
      );
      await tester.enterText(
        find.byKey(const Key('import-text')),
        lines.join('\n'),
      );
      await press(tester, 'import-words');
      final texts = f
          .requests('POST', '/import')
          .map((r) => jsonDecode(r.body)['text'] as String)
          .toList();
      expect(texts.length, greaterThan(2));
      expect(
        texts.every((t) => t.length <= 8000 && t.split('\n').length <= 50),
        isTrue,
      );
      expect(texts.expand((t) => t.split('\n')), lines);
    },
  );
  testWidgets(
    'full notebook stops remaining import batches and only explicit confirmation deletes a notebook',
    (tester) async {
      final f = await open(tester, '/words/lists/${reviewId(700)}');
      f.importFull = true;
      await tester.enterText(
        find.byKey(const Key('import-text')),
        List.generate(51, (i) => 'word-$i').join('\n'),
      );
      await press(tester, 'import-words');
      expect(f.requests('POST', '/import'), hasLength(1));
      await press(tester, 'dismiss-line-${reviewId(711)}');
      expect(f.requests('DELETE', '/lines/${reviewId(711)}'), hasLength(1));
      await press(tester, 'delete-notebook');
      expect(f.requests('DELETE', '/lists/${reviewId(700)}'), isEmpty);
      await press(tester, 'delete-notebook-confirm');
      expect(f.requests('DELETE', '/lists/${reviewId(700)}'), hasLength(1));
      expect(f.member, isTrue);
      expect(
        f.requests('DELETE', '/learner/me/words/${reviewId(20)}'),
        isEmpty,
      );
    },
  );
  for (final support in ['vi', 'en']) {
    testWidgets('notebooks and profile fit 320dp with text 2x in $support', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final f = NotebooksProfileFixture()
        ..support = support
        ..language = (support == 'en' ? 'zh' : 'en')
        ..level = (support == 'en' ? 'HSK2' : 'A2');
      await f.pump(tester, textScale: 2);
      addTearDown(() => f.dispose(tester));
      for (final path in [
        '/words',
        '/words/lists',
        '/words/lists/${reviewId(700)}',
        '/profile',
      ]) {
        f.router.go(path);
        await tester.pumpAndSettle();
        final context = tester.element(find.byType(Scaffold).last);
        expect(MediaQuery.sizeOf(context).width, 320);
        expect(MediaQuery.textScalerOf(context).scale(10), 20);
        expect(tester.takeException(), isNull, reason: path);
      }
    });
  }
  testWidgets(
    'a dictionary word above the declared level needs explicit acknowledgment',
    (tester) async {
      final f = await open(
        tester,
        '/words',
        fixture: NotebooksProfileFixture()..requireLevelAck = true,
      );
      await tester.enterText(find.byKey(const Key('add-word-query')), 'tea');
      await press(tester, 'add-word-search');
      await press(tester, 'add-sense-sense-tea');
      final original = jsonDecode(
        f.requests('POST', '/learner/me/words').single.body,
      ) as Map<String, dynamic>;
      expect(original.containsKey('acknowledge_above_level'), isFalse);
      expect(find.byKey(const Key('above-level-add')), findsOneWidget);
      await press(tester, 'above-level-cancel');
      expect(f.requests('POST', '/learner/me/words'), hasLength(1));
      await press(tester, 'add-sense-sense-tea');
      await press(tester, 'above-level-add');
      expect(jsonDecode(f.requests('POST', '/learner/me/words').last.body), {
        ...original,
        'acknowledge_above_level': true,
      });
    },
  );

  testWidgets(
    'language save uses the authoritative receipt even if subsequent reads fail and omits a stale level',
    (tester) async {
      final f = await open(tester, '/profile');
      f.failProfileReadAfterSave = true;
      await press(tester, 'profile-learning-language');
      await tester.tap(find.text('Chinese').last);
      await tester.pumpAndSettle();
      await press(tester, 'profile-support-language');
      await tester.tap(find.text('English').last);
      await tester.pumpAndSettle();
      await press(tester, 'save-profile');
      expect(jsonDecode(f.requests('PUT', '/language-profile').single.body), {
        'learning_language': 'zh',
        'support_language': 'en',
      });
      expect(f.onboarding.state.profile.supportLanguageCode, 'en');
      expect(find.text('Profile'), findsWidgets);
    },
  );
  testWidgets('clearing the declared level sends an explicit empty value', (
    tester,
  ) async {
    final f = await open(tester, '/profile');
    await press(tester, 'profile-declared-level');
    await tester.tap(
      find.text(const ReviewStrings(Locale('vi')).t('Not set')).last,
    );
    await tester.pumpAndSettle();
    await press(tester, 'save-profile');
    expect(
      jsonDecode(
        f.requests('PUT', '/language-profile').single.body,
      )['declared_level'],
      '',
    );
    expect(f.level, isNull);
  });
  for (final entry in {
    'list_name_taken': 'You already have a notebook with that name.',
    'too_many_lists':
        'You have reached the limit of notebooks. Delete one first.',
    'language_not_learned': 'Choose the language you are learning first.',
  }.entries) {
    testWidgets(
      'notebook creation reports ${entry.key} using the web message',
      (tester) async {
        final f = await open(
          tester,
          '/words/lists',
          fixture: NotebooksProfileFixture()..createErrorCode = entry.key,
        );
        await tester.enterText(
          find.byKey(const Key('notebook-name')),
          'Travel',
        );
        await press(tester, 'create-notebook');
        expect(
          find.text(const ReviewStrings(Locale('vi')).t(entry.value)),
          findsOneWidget,
        );
        expect(f.requests('POST', '/lists'), hasLength(1));
      },
    );
  }
}
