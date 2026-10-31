import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/companion/application/realtime_cubit.dart';
import 'package:deeplingo_app/features/companion/data/speaking_analysis_repository.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/domain/realtime_models.dart';
import 'package:deeplingo_app/features/companion/presentation/realtime_screen.dart';
import 'package:deeplingo_app/features/companion/presentation/session_report.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';
import 'package:deeplingo_app/features/privacy/data/account_settings_repository.dart';
import 'package:deeplingo_app/features/words/data/api_notebooks_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import '../../support/quick_review_fixture.dart';
import 'realtime_test.dart' show FakeChannel, FakePcmPlayer, buildCubit;

final _sessionId = reviewId(5000);

/// The development API's agent answers, served by a MockClient.
class _Server {
  String consent = 'ask';
  bool failConsentRead = false, failConsentWrite = false;
  int analysisReads = 0, analysisPendingReads = 2;
  final calls = <String>[];

  Future<http.Response> respond(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    calls.add('${request.method} $path');
    Object result;
    if (path == '/learner/me/agent/consent') {
      if (request.method == 'GET' && failConsentRead) {
        return http.Response('{}', 503);
      }
      if (request.method == 'PUT') {
        if (failConsentWrite) return http.Response('{}', 503);
        consent = (jsonDecode(request.body) as Map)['granted'] == true
            ? 'granted'
            : 'revoked';
      }
      result = {'status': consent, 'decided_at': null};
    } else if (path == '/learner/me/lists') {
      result = [
        {
          'id': reviewId(700),
          'language_code': 'en',
          'name': 'Travel',
          'word_count': 3,
          'waiting_count': 0,
        },
      ];
    } else if (path == '/learner/me/speaking-sessions/$_sessionId') {
      analysisReads++;
      final done = analysisReads > analysisPendingReads;
      result = {
        'session_id': _sessionId,
        'status': done ? 'completed' : 'processing',
        'events': done
            ? [
                {
                  'concept_id': reviewId(20),
                  'text': 'water',
                  'kind': 'spontaneous_use',
                },
                {
                  'concept_id': reviewId(21),
                  'text': 'book',
                  'kind': 'framed_use',
                },
              ]
            : <Object>[],
      };
    } else {
      return http.Response('{}', 404);
    }
    return http.Response(
      jsonEncode(result),
      200,
      headers: {'content-type': 'application/json'},
    );
  }
}

class _Profile implements OnboardingRepository {
  @override
  Future<LearnerLanguageProfile> loadProfile() async =>
      const LearnerLanguageProfile(
        learningLanguageCode: 'en',
        supportLanguageCode: 'vi',
        isComplete: true,
      );
  @override
  Future<List<SupportedLanguage>> loadSupportedLanguages() async => const [];
  @override
  Future<LearnerLanguageProfile> saveProfile(LanguageSelection selection) =>
      throw UnimplementedError();
}

Widget _app(
  RealtimeCubit cubit,
  _Server server, {
  String locale = 'en',
  Widget? home,
}) {
  final api = ApiClient(
    baseUrl: 'https://fixture.invalid/api/v1/v3',
    session: ReviewTestSession(),
    httpClient: MockClient(server.respond),
  );
  return MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      Provider<AccountSettingsRepository>.value(
        value: AccountSettingsRepository(api),
      ),
      Provider<ApiNotebooksRepository>.value(
        value: ApiNotebooksRepository(api),
      ),
      Provider<OnboardingRepository>.value(value: _Profile()),
    ],
    child: BlocProvider<RealtimeCubit>.value(
      value: cubit,
      child: MaterialApp(
        theme: AppTheme.lightTheme,
        locale: Locale(locale),
        supportedLocales: const [Locale('en'), Locale('vi')],
        localizationsDelegates: const [
          ReviewStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
        ],
        home: home ?? const RealtimeView(),
      ),
    ),
  );
}

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.runAsync(() => Future<void>.delayed(Duration.zero));
    await tester.pump(const Duration(milliseconds: 50));
  }
}

/// Scrolls the conversation list until the finder's widget is on screen.
Future<void> _see(WidgetTester tester, Finder finder) async {
  final list = find.byKey(const Key('realtime-log'));
  for (var i = 0; i < 30; i++) {
    if (finder.evaluate().isNotEmpty) {
      final y = tester.getCenter(finder).dy;
      if (y > 0 && y < 684) return;
    }
    await tester.drag(list, const Offset(0, -150));
    await tester.pump();
  }
  fail('Never scrolled $finder into view');
}

Future<void> _live(
  WidgetTester tester,
  RealtimeCubit cubit,
  FakeChannel c,
) async {
  await tester.runAsync(cubit.start);
  c.receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Travel'});
  await _settle(tester);
}

void main() {
  group('agent events', () {
    test('parse the help ladder step, ideas, natural and grammar events', () {
      final hint =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'hint',
                  'level': 2,
                  'frame': 'I like ___.',
                }),
              )!
              as RealtimeHint;
      expect(hint.level, 2);
      expect(
        (parseRealtimeEvent(jsonEncode({'type': 'hint'}))! as RealtimeHint)
            .level,
        1,
      );
      final ideas =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'suggestions',
                  'items': [
                    for (var i = 0; i < 5; i++)
                      {'sentence': 'Idea $i', 'explanation': 'Because $i'},
                    {'sentence': '', 'explanation': 'dropped'},
                  ],
                }),
              )!
              as RealtimeIdeas;
      expect(ideas.natural, isFalse);
      expect(ideas.items, hasLength(3));
      final natural =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'natural',
                  'items': [
                    {'sentence': 'I would like tea.', 'explanation': 'Polite.'},
                  ],
                }),
              )!
              as RealtimeIdeas;
      expect(natural.natural, isTrue);
      final grammar =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'grammar',
                  'explanation': 'Use the past tense.',
                  'example': 'I went home.',
                }),
              )!
              as RealtimeGrammar;
      expect(grammar.example, 'I went home.');
      for (final broken in [
        jsonEncode({'type': 'suggestions', 'items': <Object>[]}),
        jsonEncode({'type': 'natural', 'items': 'x'}),
        jsonEncode({'type': 'grammar', 'explanation': 'x' * 601}),
        jsonEncode({'type': 'grammar', 'explanation': '  '}),
        jsonEncode({
          'type': 'grammar',
          'explanation': 'ok',
          'example': 'x' * 301,
        }),
      ]) {
        expect(parseRealtimeEvent(broken), isNull, reason: broken);
      }
    });

    test('ended carries a checked summary and an analysis reference', () {
      final ended =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'ended',
                  'reason': 'learner_ended',
                  'follow_ups': <Object>[],
                  'analysis': {'session_id': _sessionId, 'status': 'queued'},
                  'summary': {
                    'spoken_turns': 3,
                    'corrections': 1,
                    'hints': 2,
                    'suggestions': 0,
                    'words_to_reuse': ['water', '', 'x' * 61],
                    'weak_words': ['read'],
                    'error_types': ['verb_tense', 'Bad Code'],
                    'grammar_notes': [
                      {
                        'code': 'verb_tense',
                        'note': 'Use past.',
                        'example': 'I went.',
                      },
                      {'code': 'BAD', 'note': 'dropped'},
                    ],
                  },
                }),
              )!
              as RealtimeEnded;
      expect(ended.analysis!.status, AnalysisStatus.queued);
      expect(ended.analysis!.status.pending, isTrue);
      final summary = ended.summary!;
      expect(summary.spokenTurns, 3);
      expect(summary.wordsToReuse, ['water']);
      expect(summary.weakWords, ['read']);
      expect(summary.errorTypes, ['verb_tense']);
      expect(summary.grammarNotes.single.example, 'I went.');
    });

    test('a malformed summary or analysis is dropped, not shown', () {
      final ended =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'ended',
                  'reason': 'time_limit',
                  'analysis': {'session_id': 'not-a-uuid', 'status': 'queued'},
                  'summary': {'spoken_turns': -1},
                }),
              )!
              as RealtimeEnded;
      expect(ended.summary, isNull);
      expect(ended.analysis, isNull);
      expect(
        parseAnalysisReference({'session_id': _sessionId, 'status': 'weird'}),
        isNull,
      );
    });

    test('failure messages name the new refusals', () {
      for (final code in [
        'voice_consent_required',
        'companion_topic_not_found',
        'companion_video_not_found',
        'companion_video_not_ready',
      ]) {
        expect(
          realtimeFailureMessage(code),
          isNot(realtimeFailureMessage('something_else')),
          reason: code,
        );
      }
    });
  });

  group('agent data checks', () {
    test('a speaking update with a bad row is refused as a whole', () {
      Map<String, Object?> row(Object? kind, [String text = 'water']) => {
        'concept_id': reviewId(20),
        'text': text,
        'kind': kind,
      };
      Map<String, Object?> update(List<Object> events, [String? id]) => {
        'session_id': id ?? _sessionId,
        'status': 'completed',
        'events': events,
      };
      expect(
        SpeakingAnalysis.fromJson(update([row('spontaneous_use')])).events,
        hasLength(1),
      );
      for (final bad in [
        update([row('guess')]),
        update([row('framed_use', '  ')]),
        update([for (var i = 0; i < 13; i++) row('framed_use')]),
        update([row('framed_use')], 'not-a-uuid'),
        {'session_id': _sessionId, 'status': 'completed'},
      ]) {
        expect(() => SpeakingAnalysis.fromJson(bad), throwsFormatException);
      }
    });

    test('the consent answer must be one of the three known states', () async {
      Future<String> read(String status) {
        final api = ApiClient(
          baseUrl: 'https://fixture.invalid/api/v1/v3',
          session: ReviewTestSession(),
          httpClient: MockClient(
            (_) async => http.Response(
              jsonEncode({'status': status}),
              200,
              headers: {'content-type': 'application/json'},
            ),
          ),
        );
        return AccountSettingsRepository(api).consentStatus();
      }

      expect(await read('granted'), 'granted');
      await expectLater(read('maybe'), throwsFormatException);
    });
  });

  group('RealtimeCubit controls', () {
    test('sends suggest, explain and natural as live controls only', () async {
      final channel = FakeChannel();
      final cubit = buildCubit(channel, FakePcmPlayer());
      cubit
        ..suggest()
        ..explain()
        ..natural();
      expect(channel.json, isEmpty);
      await cubit.start();
      channel.receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'});
      await Future<void>.delayed(Duration.zero);
      cubit
        ..suggest()
        ..explain()
        ..natural();
      expect(channel.json.skip(2).map((m) => m['type']).toList(), [
        'suggest',
        'explain',
        'natural',
      ]);
      await cubit.close();
    });

    test('follows the server help step and starts it again when the learner speaks', () async {
      final channel = FakeChannel();
      final cubit = buildCubit(channel, FakePcmPlayer());
      await cubit.start();
      channel.receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'});
      channel.receive({'type': 'hint', 'level': 1, 'question': 'Why?'});
      await Future<void>.delayed(Duration.zero);
      expect(cubit.state.helpStep, 1);
      channel.receive({'type': 'hint', 'level': 3, 'model_sentence': 'I did.'});
      await Future<void>.delayed(Duration.zero);
      expect(cubit.state.helpStep, 3);
      channel.receive({
        'type': 'transcript',
        'role': 'companion',
        'text': 'Hi',
      });
      await Future<void>.delayed(Duration.zero);
      expect(cubit.state.helpStep, 3);
      channel.receive({'type': 'transcript', 'role': 'learner', 'text': 'Ok'});
      await Future<void>.delayed(Duration.zero);
      expect(cubit.state.helpStep, 0);
      await cubit.close();
    });

    test('sends the chosen topic only for a free conversation', () async {
      final home = FakeChannel();
      final homeCubit = buildCubit(home, FakePcmPlayer())
        ..topicId = reviewId(700);
      await homeCubit.start();
      expect(home.json[1]['topic_id'], reviewId(700));
      await homeCubit.close();

      final video = FakeChannel();
      final videoCubit = buildCubit(
        video,
        FakePcmPlayer(),
        entry: CompanionEntry.video,
        libraryItemId: reviewId(30),
      )..topicId = reviewId(700);
      await videoCubit.start();
      expect(video.json[1].containsKey('topic_id'), isFalse);
      await videoCubit.close();

      final none = FakeChannel();
      final noneCubit = buildCubit(none, FakePcmPlayer());
      await noneCubit.start();
      expect(none.json[1].containsKey('topic_id'), isFalse);
      await noneCubit.close();
    });
  });

  group('agent screen', () {
    testWidgets('asks for voice consent once and starts only after it', (
      tester,
    ) async {
      final server = _Server();
      final channel = FakeChannel();
      final cubit = buildCubit(channel, FakePcmPlayer());
      await tester.pumpWidget(_app(cubit, server));
      await _settle(tester);
      expect(find.byKey(const Key('voice-consent-card')), findsOneWidget);
      expect(find.text('Start'), findsNothing);
      expect(find.byKey(const Key('agent-topic')), findsNothing);

      await tester.tap(find.byKey(const Key('allow-voice')));
      await _settle(tester);
      expect(server.consent, 'granted');
      expect(find.byKey(const Key('voice-consent-card')), findsNothing);
      expect(find.text('Start'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
      'keeps the start hidden and offers a retry when consent cannot be read',
      (tester) async {
        final server = _Server()..failConsentRead = true;
        final cubit = buildCubit(FakeChannel(), FakePcmPlayer());
        await tester.pumpWidget(_app(cubit, server));
        await _settle(tester);
        expect(find.byKey(const Key('consent-load-failed')), findsOneWidget);
        expect(find.text('Start'), findsNothing);

        server
          ..failConsentRead = false
          ..consent = 'granted';
        await tester.tap(find.text('Retry voice settings'));
        await _settle(tester);
        expect(find.byKey(const Key('consent-load-failed')), findsNothing);
        expect(find.text('Start'), findsOneWidget);
        await tester.runAsync(cubit.close);
      },
    );

    testWidgets('a revoked consent asks again and a failed save says so', (
      tester,
    ) async {
      final server = _Server()
        ..consent = 'revoked'
        ..failConsentWrite = true;
      final cubit = buildCubit(FakeChannel(), FakePcmPlayer());
      await tester.pumpWidget(_app(cubit, server));
      await _settle(tester);
      await tester.tap(find.byKey(const Key('allow-voice')));
      await _settle(tester);
      expect(
        find.text('That could not be saved. Please try again.'),
        findsOneWidget,
      );
      expect(find.text('Start'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
      'lets the learner pick a notebook topic that the start message carries',
      (tester) async {
        final server = _Server()..consent = 'granted';
        final channel = FakeChannel();
        final cubit = buildCubit(channel, FakePcmPlayer());
        await tester.pumpWidget(_app(cubit, server));
        await _settle(tester);
        expect(find.text('Chosen for you'), findsOneWidget);
        await tester.tap(find.byKey(const Key('agent-topic')));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Travel').last);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Start'));
        await _settle(tester);
        expect(channel.json[1]['topic_id'], reviewId(700));
        await tester.runAsync(cubit.close);
      },
    );

    testWidgets(
      'shows neither the card nor Start while consent is still loading',
      (tester) async {
        final server = _Server();
        final cubit = buildCubit(FakeChannel(), FakePcmPlayer());
        await tester.pumpWidget(_app(cubit, server));
        expect(find.byKey(const Key('voice-consent-card')), findsNothing);
        expect(find.text('Start'), findsNothing);
        await _settle(tester);
        expect(find.byKey(const Key('voice-consent-card')), findsOneWidget);
        await tester.runAsync(cubit.close);
      },
    );

    testWidgets(
      'a refusal keeps the granted consent and the chosen topic without asking again',
      (tester) async {
        final server = _Server()..consent = 'granted';
        final channel = FakeChannel();
        final cubit = buildCubit(channel, FakePcmPlayer());
        await tester.pumpWidget(_app(cubit, server));
        await _settle(tester);
        await tester.tap(find.byKey(const Key('agent-topic')));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Travel').last);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Start'));
        await _settle(tester);
        channel.receive({
          'type': 'error',
          'code': 'realtime_not_available',
          'message': 'x',
        });
        await _settle(tester);
        expect(
          find.text('Reflex practice is not open for this account yet.'),
          findsOneWidget,
        );
        expect(find.byKey(const Key('voice-consent-card')), findsNothing);
        expect(find.text('Start again'), findsOneWidget);
        expect(
          server.calls.where((c) => c == 'GET /learner/me/agent/consent'),
          hasLength(1),
        );
        expect(
          server.calls.where((c) => c == 'GET /learner/me/lists'),
          hasLength(1),
        );
        expect(
          tester
              .widget<DropdownButton<String>>(
                find.byKey(const Key('agent-topic')),
              )
              .value,
          reviewId(700),
        );
        await tester.runAsync(cubit.close);
      },
    );

    testWidgets('live controls ask the server and its cards are shown', (
      tester,
    ) async {
      final server = _Server()..consent = 'granted';
      final channel = FakeChannel();
      final cubit = buildCubit(channel, FakePcmPlayer());
      await tester.pumpWidget(_app(cubit, server));
      await _settle(tester);
      await _live(tester, cubit, channel);
      expect(find.text('Hint'), findsOneWidget);
      for (final label in ['Ideas', 'Explain', 'Sound natural', 'End']) {
        expect(find.text(label), findsOneWidget);
      }
      expect(find.byKey(const Key('voice-consent-card')), findsNothing);

      await tester.tap(find.text('Ideas'));
      await tester.tap(find.text('Explain'));
      await tester.tap(find.text('Sound natural'));
      expect(channel.json.skip(2).map((m) => m['type']).toList(), [
        'suggest',
        'explain',
        'natural',
      ]);

      channel.receive({
        'type': 'suggestions',
        'items': [
          {'sentence': 'I went to the market.', 'explanation': 'Past tense.'},
        ],
      });
      channel.receive({
        'type': 'natural',
        'items': [
          {'sentence': 'I would like some tea.', 'explanation': 'Polite.'},
        ],
      });
      channel.receive({
        'type': 'grammar',
        'explanation': 'Went is the past of go.',
        'example': 'I went home.',
      });
      channel.receive({'type': 'hint', 'level': 1, 'question': 'Where?'});
      await _settle(tester);
      expect(find.text('Things you could say'), findsOneWidget);
      expect(find.text('I went to the market.'), findsOneWidget);
      expect(find.text('More natural ways to say it'), findsOneWidget);
      expect(find.text('Went is the past of go.'), findsOneWidget);
      expect(find.text('AI explanation, not yet checked.'), findsOneWidget);
      expect(find.text('More help'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('the end shows the summary and then the confirmed word use', (
      tester,
    ) async {
      final server = _Server()..consent = 'granted';
      final channel = FakeChannel();
      final cubit = buildCubit(channel, FakePcmPlayer());
      await tester.pumpWidget(_app(cubit, server));
      await _settle(tester);
      await _live(tester, cubit, channel);
      channel.receive({
        'type': 'ended',
        'reason': 'learner_ended',
        'follow_ups': <Object>[],
        'analysis': {'session_id': _sessionId, 'status': 'queued'},
        'summary': {
          'spoken_turns': 1,
          'corrections': 2,
          'hints': 0,
          'suggestions': 1,
          'words_to_reuse': ['water'],
          'weak_words': ['read'],
          'error_types': ['verb_tense'],
          'grammar_notes': [
            {'code': 'verb_tense', 'note': 'Use the past tense.'},
          ],
        },
      });
      await _settle(tester);
      await tester.scrollUntilVisible(
        find.byKey(const Key('session-summary')),
        300,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('You spoke 1 time.'), findsOneWidget);
      expect(
        find.text('2 corrections · 0 hints · 1 idea request'),
        findsOneWidget,
      );
      expect(find.text('Words to try again: water'), findsOneWidget);
      expect(find.text('Words to practise saying: read'), findsOneWidget);
      expect(find.text('Grammar to review: verb tense'), findsOneWidget);
      expect(
        find.text('Short notes, not yet reviewed by an editor.'),
        findsOneWidget,
      );
      await _see(tester, find.byKey(const Key('analysis-pending')));
      expect(find.byKey(const Key('analysis-pending')), findsOneWidget);

      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(seconds: 1));
        await tester.runAsync(() => Future<void>.delayed(Duration.zero));
      }
      await tester.pump();
      expect(find.byKey(const Key('analysis-pending')), findsNothing);
      await _see(tester, find.byKey(const Key('analysis-events')));
      expect(find.text('water · Used independently'), findsOneWidget);
      expect(find.text('book · Used with support'), findsOneWidget);
      expect(server.analysisReads, 3);
      await tester.runAsync(cubit.close);
    });

    testWidgets('an unavailable analysis says so without asking the server', (
      tester,
    ) async {
      final server = _Server();
      await tester.pumpWidget(
        _app(
          buildCubit(FakeChannel(), FakePcmPlayer()),
          server,
          home: const Scaffold(
            body: SessionAnalysisSection(
              analysis: AnalysisReference(
                sessionId: '00000000-0000-0000-0000-000000005000',
                status: AnalysisStatus.unavailable,
              ),
            ),
          ),
        ),
      );
      await _settle(tester);
      expect(
        find.text(
          'Your speaking update could not be completed. You can continue practising.',
        ),
        findsOneWidget,
      );
      expect(server.analysisReads, 0);
    });

    for (final locale in ['vi', 'en']) {
      testWidgets('fits 320dp with 2x text in $locale', (tester) async {
        tester.view.physicalSize = const Size(320, 740);
        tester.view.devicePixelRatio = 1;
        tester.platformDispatcher.textScaleFactorTestValue = 2;
        addTearDown(() {
          tester.view.resetPhysicalSize();
          tester.view.resetDevicePixelRatio();
          tester.platformDispatcher.clearTextScaleFactorTestValue();
        });
        final server = _Server();
        final channel = FakeChannel();
        final cubit = buildCubit(channel, FakePcmPlayer());
        await tester.pumpWidget(_app(cubit, server, locale: locale));
        await _settle(tester);
        final s = ReviewStrings(Locale(locale));
        expect(find.text(s.t('Talk with your agent')), findsOneWidget);
        await _see(tester, find.byKey(const Key('allow-voice')));
        expect(
          tester.getCenter(find.byKey(const Key('allow-voice'))).dy,
          lessThan(740),
        );
        expect(find.text(s.t('Allow voice processing')), findsOneWidget);
        expect(tester.takeException(), isNull);

        server.consent = 'granted';
        await tester.tap(find.byKey(const Key('allow-voice')));
        await _settle(tester);
        await _live(tester, cubit, channel);
        channel.receive({
          'type': 'suggestions',
          'items': [
            {'sentence': 'I went to the market.', 'explanation': 'Past tense.'},
          ],
        });
        await _settle(tester);
        for (final label in [
          'Hint',
          'Ideas',
          'Explain',
          'Sound natural',
          'End',
        ]) {
          expect(find.text(s.t(label)), findsOneWidget, reason: label);
        }
        await _see(tester, find.text(s.t('Things you could say')));
        expect(find.text(s.t('Things you could say')), findsOneWidget);
        expect(tester.takeException(), isNull);
        if (locale == 'vi') {
          expect(s.t('Hint'), isNot('Hint'));
          expect(s.t('Talk with your agent'), isNot('Talk with your agent'));
        }
        await tester.runAsync(cubit.close);
      });
    }
  });
}
