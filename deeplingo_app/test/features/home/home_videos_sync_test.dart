import 'dart:async';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/home_videos.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../library/fakes.dart';
import '../../core/api_client_test.dart' show FakeSession;
import '../../support/home_progress_fakes.dart';

import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:provider/provider.dart';

class _Session extends FakeSession {
  String person = 'learner-a';
  @override
  String get principalId => person;
  void switchLearner() {
    person = 'learner-b';
    notifyListeners();
  }
}

class _Library extends FakeLibraryRepository {
  Completer<LibraryVideoImportResult>? pending;
  int loads = 0;
  Completer<List<LibraryVideoSummary>>? pendingLoad;
  @override
  Future<List<LibraryVideoSummary>> loadLibrary() {
    loads++;
    return pendingLoad?.future ?? super.loadLibrary();
  }

  @override
  Future<LibraryVideoImportResult> importYouTubeVideo(String url) async {
    if (pending == null) return super.importYouTubeVideo(url);
    importCalls++;
    importedUrl = url;
    return pending!.future;
  }
}

const _url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw';

void main() {
  Future<void> pump(
    WidgetTester tester,
    _Library library, {
    int revision = 0,
  }) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: HomeVideos(repository: library, refreshRevision: revision),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> add(WidgetTester tester, String url) async {
    await tester.enterText(find.byKey(const Key('home-video-url')), url);
    await tester.tap(find.byKey(const Key('home-video-add')));
    await tester.pump();
  }

  testWidgets(
    'empty Home has one inline form and rejects invalid URLs without importing',
    (tester) async {
      final library = _Library();
      await pump(tester, library);
      expect(find.text('Your videos'), findsOneWidget);
      expect(find.text('Add'), findsOneWidget);
      expect(
        find.text('Paste a YouTube link to start learning from it.'),
        findsOneWidget,
      );
      for (final bad in [
        '',
        'https://youtube.com.evil.invalid/watch?v=x',
        'file:///video',
        'https://youtube.com/${'x' * 2048}',
      ]) {
        await add(tester, bad);
        expect(library.importCalls, 0);
        expect(
          find.text('That link is not a valid YouTube URL.'),
          findsOneWidget,
        );
      }
    },
  );

  testWidgets(
    'failed import keeps the link and hides raw server error details',
    (tester) async {
      final library = _Library()
        ..importFailure = const ServerFailure(
          statusCode: 503,
          detail: 'private provider error',
        );
      await pump(tester, library);
      await add(tester, _url);
      await tester.pumpAndSettle();
      expect(find.text(_url), findsOneWidget);
      expect(find.textContaining('private provider'), findsNothing);
      expect(
        find.text('The video could not be imported. Please try again.'),
        findsOneWidget,
      );
      expect(library.importCalls, 1);
    },
  );

  testWidgets(
    'pending import blocks repeated taps and Enter, success clears only the submitted link',
    (tester) async {
      final library = _Library()
        ..pending = Completer<LibraryVideoImportResult>();
      await pump(tester, library);
      await add(tester, _url);
      await tester.tap(find.byKey(const Key('home-video-add')));
      await tester.testTextInput.receiveAction(TextInputAction.done);
      expect(library.importCalls, 1);
      const other = 'https://youtu.be/another';
      await tester.showKeyboard(find.byKey(const Key('home-video-url')));
      await tester.pump(const Duration(milliseconds: 100));
      await tester.enterText(find.byKey(const Key('home-video-url')), other);
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text(other), findsOneWidget);
      library.pending!.complete(
        LibraryVideoImportResult(
          commandStatus: LibraryImportCommandStatus.accepted,
          item: libraryDetail(status: VideoProcessingStatus.ready),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text(other), findsOneWidget);
      expect(find.text('Everyday Japanese'), findsOneWidget);
    },
  );

  testWidgets(
    'a library read failure does not hide import and refresh recovers',
    (tester) async {
      final library = _Library()..loadFailure = const NetworkFailure();
      await pump(tester, library);
      expect(find.text('Your videos could not be loaded.'), findsOneWidget);
      expect(find.byKey(const Key('home-video-add')), findsOneWidget);
      library.loadFailure = null;
      library.library = [libraryDetail(status: VideoProcessingStatus.ready)];
      await pump(tester, library, revision: 1);
      expect(find.text('Everyday Japanese'), findsOneWidget);
      expect(library.loads, 2);
    },
  );

  testWidgets(
    'a ready video opens Watch directly and retry keeps the existing server pipeline',
    (tester) async {
      final library = _Library()
        ..library = [libraryDetail(status: VideoProcessingStatus.ready)];
      final router = GoRouter(
        initialLocation: '/home',
        routes: [
          GoRoute(
            path: '/home',
            builder: (_, _) => Scaffold(
              body: SingleChildScrollView(
                child: HomeVideos(repository: library),
              ),
            ),
          ),
          GoRoute(
            path: '/library/videos/:id/watch',
            builder: (_, state) =>
                Scaffold(body: Text('Watching ${state.pathParameters['id']}')),
          ),
        ],
      );
      await tester.pumpWidget(MaterialApp.router(routerConfig: router));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Everyday Japanese'));
      await tester.tap(find.text('Everyday Japanese'));
      await tester.pumpAndSettle();
      expect(
        library.detailCalls,
        0,
        reason: 'Watch opens without a detail-page request',
      );
      expect(find.text('Watching library-1'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
      router.dispose();

      library.library = [
        libraryDetail(
          status: VideoProcessingStatus.failed,
          failure: const LibraryVideoFailure(
            code: 'transcript_unavailable',
            retryable: true,
          ),
        ),
      ];
      library.retryResult = LibraryVideoImportResult(
        commandStatus: LibraryImportCommandStatus.retryAccepted,
        item: libraryDetail(status: VideoProcessingStatus.ready),
      );
      await pump(tester, library);
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(library.retryCalls, 1);
      expect(find.text('Ready'), findsOneWidget);
    },
  );

  testWidgets(
    'Vietnamese Home videos fit a narrow screen with large text in both themes',
    (tester) async {
      tester.view.physicalSize = const Size(320, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final library = _Library();
      for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
        await tester.pumpWidget(
          MaterialApp(
            locale: const Locale('vi'),
            supportedLocales: const [Locale('vi')],
            localizationsDelegates: const [
              ReviewStrings.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
            ],
            theme: theme,
            builder: (_, child) => MediaQuery(
              data: const MediaQueryData(
                size: Size(320, 900),
                textScaler: TextScaler.linear(2),
              ),
              child: child!,
            ),
            home: Scaffold(
              body: SingleChildScrollView(
                child: HomeVideos(repository: library),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Video của bạn'), findsOneWidget);
        expect(find.text('Thêm'), findsOneWidget);
        expect(tester.takeException(), isNull);
      }
    },
  );
  testWidgets(
    'switching learners discards the old video response and draft URL',
    (tester) async {
      final session = _Session();
      final oldLoad = Completer<List<LibraryVideoSummary>>();
      final library = _Library()..pendingLoad = oldLoad;
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            ChangeNotifierProvider<SessionManager>.value(value: session),
            Provider<StudyPlanRepository>.value(value: HomeTestPlan(items: [])),
            Provider<LibraryRepository>.value(value: library),
          ],
          child: const MaterialApp(home: HomeScreen()),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('home-video-url')), _url);
      library.pendingLoad = null;
      library.library = [
        libraryDetail(
          id: 'b',
          title: 'Learner B video',
          status: VideoProcessingStatus.ready,
        ),
      ];
      session.switchLearner();
      await tester.pumpAndSettle();
      oldLoad.complete([
        libraryDetail(
          id: 'a',
          title: 'Learner A private video',
          status: VideoProcessingStatus.ready,
        ),
      ]);
      await tester.pumpAndSettle();
      expect(find.text('Learner B video'), findsOneWidget);
      expect(find.text('Learner A private video'), findsNothing);
      expect(find.text(_url), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      session.dispose();
    },
  );
}
