import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learning_progress.dart';
import 'package:deeplingo_app/features/progress/presentation/progress_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../library/fakes.dart';

const _video = '22222222-2222-2222-2222-222222222222';

class _Profile extends Fake implements OnboardingRepository {
  String language = 'en';
  bool fail = false;
  @override
  Future<LearnerLanguageProfile> loadProfile() async {
    if (fail) throw const NetworkFailure();
    return LearnerLanguageProfile(
      learningLanguageCode: language,
      supportLanguageCode: 'vi',
      isComplete: true,
    );
  }
}

class _Progress implements LearningProgressRepository {
  final wordCalls = <String>[];
  final historyCalls = <({String language, String? video, String? cursor})>[];
  List<ProgressWord> words = [];
  SpeakingHistoryPage page = const SpeakingHistoryPage(
    sessions: [],
    nextCursor: null,
  );
  Future<List<ProgressWord>> Function(String)? wordsReply;
  Future<SpeakingHistoryPage> Function(String, String?, String?)? historyReply;

  @override
  Future<List<ProgressWord>> loadWords(String languageCode) {
    wordCalls.add(languageCode);
    return wordsReply?.call(languageCode) ?? Future.value(words);
  }

  @override
  Future<SpeakingHistoryPage> loadSpeakingHistory(
    String languageCode, {
    String? libraryItemId,
    String? cursor,
  }) {
    historyCalls.add((
      language: languageCode,
      video: libraryItemId,
      cursor: cursor,
    ));
    return historyReply?.call(languageCode, libraryItemId, cursor) ??
        Future.value(page);
  }
}

class _Session extends SessionManager {
  String? principal = 'learner-a';
  SessionStatus sessionStatus = SessionStatus.authenticated;
  @override
  String? get principalId => principal;
  @override
  String? get accessToken => principal == null ? null : 'fake-token';
  @override
  SessionStatus get status => sessionStatus;
  void switchTo(String value) {
    principal = value;
    sessionStatus = SessionStatus.authenticated;
    notifyListeners();
  }

  @override
  Future<void> signOut() async {
    principal = null;
    sessionStatus = SessionStatus.unauthenticated;
    notifyListeners();
  }

  @override
  Future<void> invalidate() => signOut();
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> restore() async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

ProgressWord _word(
  String text, {
  String language = 'en',
  int rung = 0,
  bool due = false,
}) => ProgressWord(
  conceptId: text,
  languageCode: language,
  text: text,
  saved: true,
  status: 'active',
  rung: rung,
  nextReviewAt: due ? DateTime.utc(2020) : null,
);
SpeakingHistoryItem _history(
  String id, {
  String status = 'completed',
  String? video,
  List<SpeakingUse> events = const [],
}) => SpeakingHistoryItem(
  sessionId: id,
  languageCode: 'en',
  libraryItemId: video,
  occurredAt: DateTime.utc(2026, 10, 29),
  status: status,
  targets: [
    for (final event in events)
      SpeakingWord(conceptId: event.conceptId, text: event.text),
  ],
  events: events,
);
LibraryVideoSummary _libraryVideo() => LibraryVideoSummary(
  libraryItemId: _video,
  videoId: 'video',
  title: 'Travel video',
  source: 'youtube',
  processingStatus: VideoProcessingStatus.ready,
  languageCode: 'en',
  addedAt: DateTime.utc(2026),
);

Future<GoRouter> _pump(
  WidgetTester tester,
  _Progress progress, {
  _Profile? profile,
  _Session? session,
  FakeLibraryRepository? library,
  String initial = AppRoutes.progress,
  Size viewport = const Size(1000, 2200),
  double textScale = 1,
  ValueNotifier<bool>? visible,
}) async {
  tester.view.physicalSize = viewport;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final auth = session ?? _Session();
  addTearDown(auth.dispose);
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(
        path: AppRoutes.progress,
        builder: (_, state) {
          final screen = ProgressScreen(
            languageCode: state.uri.queryParameters['language'],
            libraryItemId: state.uri.queryParameters['video'],
          );
          return visible == null
              ? screen
              : ValueListenableBuilder<bool>(
                  valueListenable: visible,
                  child: screen,
                  builder: (_, enabled, child) =>
                      TickerMode(enabled: enabled, child: child!),
                );
        },
      ),
      GoRoute(
        path: AppRoutes.myWords,
        builder: (_, _) => const Scaffold(body: Text('Existing My words')),
      ),
      GoRoute(
        path: AppRoutes.review,
        builder: (_, _) => const Scaffold(body: Text('Existing Review')),
      ),
      GoRoute(
        path: AppRoutes.onboarding,
        builder: (_, _) => const Scaffold(body: Text('Existing Onboarding')),
      ),
      GoRoute(
        path: AppRoutes.companion,
        builder: (_, _) => const Scaffold(body: Text('Existing Agent')),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    MultiRepositoryProvider(
      providers: [
        RepositoryProvider<LearningProgressRepository>.value(value: progress),
        RepositoryProvider<OnboardingRepository>.value(
          value: profile ?? _Profile(),
        ),
        RepositoryProvider<LibraryRepository>.value(
          value: library ?? FakeLibraryRepository(),
        ),
        ChangeNotifierProvider<SessionManager>.value(value: auth),
      ],
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context)
              .copyWith(textScaler: TextScaler.linear(textScale)),
          child: child!,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return router;
}

Future<void> _tap(WidgetTester tester, String label) async {
  await tester.ensureVisible(find.text(label));
  await tester.tap(find.text(label));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Progress uses word stages instead of the removed skills API', (
    tester,
  ) async {
    final progress = _Progress()
      ..words = [_word('旅行', language: 'zh', rung: 3, due: true)];
    await _pump(tester, progress, profile: _Profile()..language = 'zh');
    expect(find.text('Your word stages'), findsOneWidget);
    expect(find.text('R3 · Used with a hint'), findsNWidgets(2));
    expect(
      tester.widget<Text>(find.byKey(const Key('word-stage-3'))).data,
      '1',
    );
    expect(progress.wordCalls, ['zh']);
    expect(progress.historyCalls.single.language, 'zh');
    expect(
      find.text('1 word is due on your existing review schedule.'),
      findsOneWidget,
    );
    expect(find.text('Skills from your practice'), findsNothing);
  });

  testWidgets(
    'profile and word errors have retry and never masquerade as zero words',
    (tester) async {
      final progress = _Progress();
      final profile = _Profile()..fail = true;
      await _pump(tester, progress, profile: profile);
      expect(
        find.text('Your learning language could not be loaded.'),
        findsOneWidget,
      );
      expect(progress.wordCalls, isEmpty);
      profile.fail = false;
      progress.wordsReply = (_) async => throw const NetworkFailure();
      await _tap(tester, 'Retry learning language');
      expect(
        find.text('Your word stages could not be loaded.'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('word-stage-0')), findsNothing);
      expect(find.text('No tracked words yet.'), findsNothing);
      progress.wordsReply = (_) async => [];
      await _tap(tester, 'Retry word stages');
      expect(find.text('No tracked words yet.'), findsOneWidget);
    },
  );

  testWidgets(
    'failed refresh keeps loaded stages and history with stale warnings',
    (tester) async {
      final progress = _Progress()
        ..words = [_word('existing word', rung: 2)]
        ..page = SpeakingHistoryPage(
          sessions: [_history('first')],
          nextCursor: null,
        );
      await _pump(tester, progress);
      progress.wordsReply = (_) async => throw const NetworkFailure();
      progress.historyReply = (_, _, _) async => throw const NetworkFailure();
      await _tap(tester, 'Refresh progress');
      expect(
        find.text(
          'Word stages could not be refreshed. Loaded stages may be out of date.',
        ),
        findsOneWidget,
      );
      expect(
        find.text(
          'Speaking updates could not be refreshed. Loaded history may be out of date.',
        ),
        findsOneWidget,
      );
      expect(find.text('existing word'), findsOneWidget);
      expect(find.text('Speaking practice'), findsOneWidget);
      expect(find.text('No tracked words yet.'), findsNothing);
    },
  );

  testWidgets(
    'history pagination deduplicates sessions and retries the same cursor after failure',
    (tester) async {
      var olderCalls = 0;
      final progress = _Progress()
        ..page = SpeakingHistoryPage(
          sessions: [_history('first')],
          nextCursor: 'older',
        );
      progress.historyReply = (_, _, cursor) async {
        if (cursor == null) return progress.page;
        olderCalls++;
        if (olderCalls == 1) throw const NetworkFailure();
        return SpeakingHistoryPage(
          sessions: [_history('first'), _history('second')],
          nextCursor: null,
        );
      };
      await _pump(tester, progress);
      await _tap(tester, 'Load older sessions');
      expect(
        find.text('Older updates could not be loaded. Please try again.'),
        findsOneWidget,
      );
      expect(find.text('Speaking practice'), findsOneWidget);
      await _tap(tester, 'Load older sessions');
      expect(find.text('Speaking practice'), findsNWidgets(2));
      expect(progress.historyCalls.map((call) => call.cursor), [
        null,
        'older',
        'older',
      ]);
      expect(find.text('Load older sessions'), findsNothing);
    },
  );

  testWidgets(
    'language changes clear the video and cursor; video changes keep all-language stages',
    (tester) async {
      final progress = _Progress()
        ..words = [_word('all-language word', rung: 4)]
        ..page = SpeakingHistoryPage(
          sessions: [_history('first')],
          nextCursor: 'older',
        );
      final router = await _pump(
        tester,
        progress,
        library: FakeLibraryRepository()..library = [_libraryVideo()],
        initial: '${AppRoutes.progress}?language=en&video=$_video',
      );
      expect(progress.historyCalls.single.video, _video);
      router.go('${AppRoutes.progress}?language=en');
      await tester.pumpAndSettle();
      expect(progress.wordCalls, ['en']);
      expect(progress.historyCalls.last.video, isNull);
      await tester.ensureVisible(find.byKey(const Key('progress-language')));
      await tester.tap(find.byKey(const Key('progress-language')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('中文').last);
      await tester.pumpAndSettle();
      expect(router.routeInformationProvider.value.uri.queryParameters, {
        'language': 'zh',
      });
      expect(progress.wordCalls, ['en', 'zh']);
      expect(progress.historyCalls.last.cursor, isNull);
      expect(progress.historyCalls.last.video, isNull);
    },
  );

  testWidgets(
    'an invalid video filter blocks only history, never word stages',
    (tester) async {
      final progress = _Progress()..words = [_word('still tracked')];
      await _pump(
        tester,
        progress,
        initial: '${AppRoutes.progress}?language=en&video=invalid',
      );
      expect(find.text('Your word stages'), findsOneWidget);
      expect(find.byKey(const Key('word-stage-0')), findsOneWidget);
      expect(progress.historyCalls, isEmpty);
      expect(
        find.text(
          'This video filter is not valid. Clear it to see your history.',
        ),
        findsOneWidget,
      );
      await _tap(tester, 'Clear video filter');
      expect(progress.historyCalls.single.video, isNull);
    },
  );

  testWidgets(
    'late responses from an old language cannot replace the current selection',
    (tester) async {
      final words = Completer<List<ProgressWord>>();
      final history = Completer<SpeakingHistoryPage>();
      final progress = _Progress();
      progress.wordsReply = (language) => language == 'en'
          ? words.future
          : Future.value([_word('当前', language: 'zh')]);
      progress.historyReply = (language, _, _) => language == 'en'
          ? history.future
          : Future.value(
              const SpeakingHistoryPage(sessions: [], nextCursor: null),
            );
      final router = await _pump(tester, progress);
      router.go('${AppRoutes.progress}?language=zh');
      await tester.pumpAndSettle();
      words.complete([_word('old language data')]);
      history.complete(
        SpeakingHistoryPage(sessions: [_history('old')], nextCursor: null),
      );
      await tester.pumpAndSettle();
      expect(find.text('当前'), findsOneWidget);
      expect(find.text('old language data'), findsNothing);
      expect(find.text('Speaking practice'), findsNothing);
    },
  );

  testWidgets('changing only the video preserves an in-flight word refresh', (
    tester,
  ) async {
    final progress = _Progress()..words = [_word('old word')];
    final router = await _pump(tester, progress);
    final reply = Completer<List<ProgressWord>>();
    progress.wordsReply = (_) => reply.future;
    await _tap(tester, 'Refresh progress');
    router.go('${AppRoutes.progress}?language=en&video=$_video');
    await tester.pumpAndSettle();
    reply.complete([_word('refreshed word', rung: 2)]);
    await tester.pumpAndSettle();
    expect(find.text('refreshed word'), findsOneWidget);
    expect(find.text('old word'), findsNothing);
    expect(
      tester
          .widget<TextButton>(
            find.widgetWithText(TextButton, 'Refresh progress'),
          )
          .onPressed,
      isNotNull,
    );
  });

  testWidgets('a pending history response cannot block a new video selection', (
    tester,
  ) async {
    final oldHistory = Completer<SpeakingHistoryPage>();
    final progress = _Progress();
    progress.historyReply = (_, video, _) => video == null
        ? oldHistory.future
        : Future.value(
            SpeakingHistoryPage(
              sessions: [_history('filtered', video: _video)],
              nextCursor: null,
            ),
          );
    final router = await _pump(tester, progress);
    router.go('${AppRoutes.progress}?language=en&video=$_video');
    await tester.pumpAndSettle();
    expect(progress.historyCalls.last.video, _video);
    expect(find.text('Video unavailable'), findsNWidgets(2));
    oldHistory.complete(
      SpeakingHistoryPage(sessions: [_history('old')], nextCursor: null),
    );
    await tester.pumpAndSettle();
    expect(find.text('Speaking practice'), findsNothing);
    expect(
      tester
          .widget<TextButton>(
            find.widgetWithText(TextButton, 'Refresh progress'),
          )
          .onPressed,
      isNotNull,
    );
  });

  testWidgets(
    'history requests cannot overlap refresh with loading an older page',
    (tester) async {
      final progress = _Progress()
        ..page = SpeakingHistoryPage(
          sessions: [_history('first')],
          nextCursor: 'older',
        );
      await _pump(tester, progress);
      final reply = Completer<SpeakingHistoryPage>();
      progress.historyReply = (_, _, _) => reply.future;
      await _tap(tester, 'Load older sessions');
      expect(
        tester
            .widget<TextButton>(
              find.widgetWithText(TextButton, 'Refresh progress'),
            )
            .onPressed,
        isNull,
      );
      expect(progress.historyCalls, hasLength(2));
      reply.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<TextButton>(
              find.widgetWithText(TextButton, 'Refresh progress'),
            )
            .onPressed,
        isNotNull,
      );
      final refresh = Completer<SpeakingHistoryPage>();
      progress.historyReply = (_, _, _) => refresh.future;
      await _tap(tester, 'Refresh progress');
      expect(
        tester
            .widget<TextButton>(
              find.widgetWithText(TextButton, 'Load older sessions'),
            )
            .onPressed,
        isNull,
      );
      refresh.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<TextButton>(
              find.widgetWithText(TextButton, 'Refresh progress'),
            )
            .onPressed,
        isNotNull,
      );
    },
  );

  testWidgets(
    'pending analysis refreshes server stages on completion and stops polling on dispose',
    (tester) async {
      final progress = _Progress()
        ..words = [_word('travel', rung: 1)]
        ..page = SpeakingHistoryPage(
          sessions: [_history('first', status: 'queued')],
          nextCursor: null,
        );
      await _pump(tester, progress);
      expect(find.text('Reviewing word use…'), findsOneWidget);
      progress.words = [_word('travel', rung: 2)];
      progress.page = SpeakingHistoryPage(
        sessions: [
          _history(
            'first',
            events: const [
              SpeakingUse(
                conceptId: 'travel',
                text: 'travel',
                kind: 'spontaneous_use',
              ),
            ],
          ),
        ],
        nextCursor: null,
      );
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(progress.wordCalls, ['en', 'en']);
      expect(
        tester.widget<Text>(find.byKey(const Key('word-stage-2'))).data,
        '1',
      );
      expect(
        tester.widget<Text>(find.byKey(const Key('word-stage-4'))).data,
        '0',
      );
      expect(find.text('travel · Used independently'), findsOneWidget);
      progress.page = SpeakingHistoryPage(
        sessions: [_history('first', status: 'queued')],
        nextCursor: null,
      );
      await _tap(tester, 'Refresh progress');
      await tester.pumpWidget(const SizedBox.shrink());
      final calls = progress.historyCalls.length;
      await tester.pump(const Duration(seconds: 9));
      expect(progress.historyCalls.length, calls);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('pending polling is bounded even when analysis never completes', (
    tester,
  ) async {
    final progress = _Progress()
      ..page = SpeakingHistoryPage(
        sessions: [_history('pending', status: 'queued')],
        nextCursor: null,
      );
    await _pump(tester, progress);
    for (var interval = 0; interval < 305; interval++) {
      await tester.pump(const Duration(seconds: 3));
      await tester.pump();
    }
    expect(progress.historyCalls, hasLength(301));
    final calls = progress.historyCalls.length;
    await tester.pump(const Duration(seconds: 30));
    await tester.pump();
    expect(progress.historyCalls.length, calls);
    expect(progress.wordCalls, ['en']);
  });

  testWidgets(
    'account changes clear data and reject late previous-account replies',
    (tester) async {
      final session = _Session();
      final profile = _Profile();
      final oldWords = Completer<List<ProgressWord>>();
      final oldHistory = Completer<SpeakingHistoryPage>();
      final progress = _Progress();
      progress.wordsReply = (_) => session.principal == 'learner-a'
          ? oldWords.future
          : Future.value([_word('new learner')]);
      progress.historyReply = (_, _, _) => session.principal == 'learner-a'
          ? oldHistory.future
          : Future.value(
              const SpeakingHistoryPage(sessions: [], nextCursor: null),
            );
      await _pump(tester, progress, session: session, profile: profile);
      session.switchTo('learner-b');
      await tester.pumpAndSettle();
      oldWords.complete([_word('private old learner')]);
      oldHistory.complete(
        SpeakingHistoryPage(
          sessions: [_history('old private')],
          nextCursor: null,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('new learner'), findsOneWidget);
      expect(find.text('private old learner'), findsNothing);
      expect(find.text('Speaking practice'), findsNothing);
      await session.signOut();
      await tester.pumpAndSettle();
      expect(find.text('new learner'), findsNothing);
      expect(find.byKey(const Key('word-stage-0')), findsNothing);
    },
  );

  testWidgets('a hidden Progress screen pauses polling until it is visible', (
    tester,
  ) async {
    final visible = ValueNotifier(true);
    addTearDown(visible.dispose);
    final progress = _Progress()
      ..page = SpeakingHistoryPage(
        sessions: [_history('pending', status: 'queued')],
        nextCursor: null,
      );
    await _pump(tester, progress, visible: visible);
    visible.value = false;
    await tester.pump();
    await tester.pump(const Duration(seconds: 6));
    expect(progress.historyCalls, hasLength(1));
    visible.value = true;
    await tester.pump();
    await tester.pump(const Duration(seconds: 3));
    await tester.pump();
    expect(progress.historyCalls, hasLength(2));
  });

  testWidgets('Progress remains scrollable at 320dp with twice-size text', (
    tester,
  ) async {
    final progress = _Progress()
      ..words = [_word('a long word to practise', rung: 3, due: true)]
      ..page = SpeakingHistoryPage(
        sessions: [_history('empty')],
        nextCursor: null,
      );
    await _pump(tester, progress, viewport: const Size(320, 760), textScale: 2);
    await tester.ensureVisible(find.text('Speaking history'));
    await tester.pumpAndSettle();
    expect(
      find.text('No reliable word use was confirmed in this session.'),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
    await _tap(tester, 'Refresh progress');
    expect(progress.wordCalls, ['en', 'en']);
    expect(tester.takeException(), isNull);
  });
}
