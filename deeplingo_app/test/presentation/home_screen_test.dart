import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import 'package:deeplingo_app/app/app_shell.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:deeplingo_app/design_system/components/app_buttons.dart';
import 'package:deeplingo_app/design_system/components/app_card.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_skill.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';

import '../core/api_client_test.dart' show FakeSession;
import '../features/library/fakes.dart';

class _FakeReviewRepo extends Fake implements ReviewRepository {
  _FakeReviewRepo({this.available = 0});
  int available;
  int calls = 0;
  Completer<void>? gate;

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async {
    calls++;
    await gate?.future;
    return ReviewQueuePreview(
      availableCount: available,
      dueCount: available,
      overdueCount: 0,
      newCount: 0,
    );
  }

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) => null;
}

class _FakeProgressRepo implements ProgressRepository {
  _FakeProgressRepo({this.skills = const []});
  List<LearnerSkillState> skills;

  @override
  Future<List<LearnerSkillState>> loadSkills() async => skills;

  @override
  List<LearnerSkillState>? get cachedSkills => null;
}

Widget _buildTestApp({
  required ReviewRepository reviewRepo,
  required LibraryRepository libraryRepo,
  required ProgressRepository progressRepo,
  double textScaleFactor = 1.0,
  ReadCache? readCache,
}) {
  final router = GoRouter(
    initialLocation: AppRoutes.home,
    routes: [
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) =>
            AppShell(navigationShell: navigationShell),
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.home,
                builder: (context, state) => const HomeScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.review,
                builder: (context, state) => const Scaffold(body: Text('Review Flow')),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.library,
                builder: (context, state) => const Scaffold(body: Text('Library Flow')),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.progress,
                builder: (context, state) => const Scaffold(body: Text('Progress Flow')),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.profile,
                builder: (context, state) => const Scaffold(body: Text('Profile Flow')),
              ),
            ],
          ),
        ],
      ),
    ],
  );

  return MultiRepositoryProvider(
    providers: [
      if (readCache != null)
        ChangeNotifierProvider<ReadCache>.value(value: readCache),
      RepositoryProvider<ReviewRepository>.value(value: reviewRepo),
      RepositoryProvider<LibraryRepository>.value(value: libraryRepo),
      RepositoryProvider<ProgressRepository>.value(value: progressRepo),
    ],
    child: MediaQuery(
      data: MediaQueryData(textScaler: TextScaler.linear(textScaleFactor)),
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
      ),
    ),
  );
}

void main() {
  testWidgets('Home renders canonical hierarchy: Greeting -> Review -> Library -> Progress', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 2);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
      ),
    );
    await tester.pumpAndSettle();

    // Verify Greeting header
    expect(find.text('Your next step'), findsOneWidget);
    expect(find.text('Pick up where you left off or practice what is due.'), findsOneWidget);

    // Verify Canonical Cards in top-to-bottom layout order
    final greetingPos = tester.getTopLeft(find.text('Your next step')).dy;
    final reviewPos = tester.getTopLeft(
      find.descendant(of: find.byType(AppCard), matching: find.text('Review')),
    ).dy;
    final libraryPos = tester.getTopLeft(
      find.descendant(of: find.byType(AppCard), matching: find.text('Continue learning')),
    ).dy;
    final progressPos = tester.getTopLeft(
      find.descendant(of: find.byType(AppCard), matching: find.text('Your progress')),
    ).dy;

    expect(greetingPos < reviewPos, isTrue, reason: 'Greeting appears before Review');
    expect(reviewPos < libraryPos, isTrue, reason: 'Review card appears before Library card');
    expect(libraryPos < progressPos, isTrue, reason: 'Library card appears before Progress card');
  });

  testWidgets('Card discipline: Review card takes primary CTA when items are due', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 3);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
      ),
    );
    await tester.pumpAndSettle();

    // Review button should be AppPrimaryButton
    final reviewButton = find.widgetWithText(AppPrimaryButton, 'Open Review');
    expect(reviewButton, findsOneWidget);

    // Continue learning should be AppSecondaryButton
    final libraryButton = find.widgetWithText(AppSecondaryButton, 'Open Library');
    expect(libraryButton, findsOneWidget);

    // Progress button should be AppSecondaryButton
    final progressButton = find.widgetWithText(AppSecondaryButton, 'View Progress');
    expect(progressButton, findsOneWidget);
  });

  testWidgets('Card discipline: Continue learning takes primary CTA when Review is caught up', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 0);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
      ),
    );
    await tester.pumpAndSettle();

    // Review button should be AppSecondaryButton
    final reviewButton = find.widgetWithText(AppSecondaryButton, 'Open Review');
    expect(reviewButton, findsOneWidget);

    // Continue learning should be AppPrimaryButton
    final libraryButton = find.widgetWithText(AppPrimaryButton, 'Open Library');
    expect(libraryButton, findsOneWidget);
  });

  testWidgets('Progress card displays assessed skill copy when skills are assessed', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 0);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo(
      skills: const [
        LearnerSkillState(
          languageCode: 'ja',
          skill: LearnerSkill.listening,
          score: 0.8,
          confidence: 0.9,
          sampleCount: 5,
        ),
      ],
    );

    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Practice evidence is available for your skills.'), findsOneWidget);
  });

  testWidgets('Navigation Shell renders all 5 destinations and updates selected state', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 0);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
      ),
    );
    await tester.pumpAndSettle();

    // Verify all 5 destinations exist
    expect(find.text('Home'), findsWidgets);
    expect(find.text('Review'), findsWidgets);
    expect(find.text('Library'), findsWidgets);
    expect(find.text('Progress'), findsWidgets);
    expect(find.text('Profile'), findsWidgets);

    // Tap Library in bottom nav
    await tester.tap(find.byIcon(Icons.local_library_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Library Flow'), findsOneWidget);

    // Tap Review in bottom nav
    await tester.tap(find.byIcon(Icons.auto_stories_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Review Flow'), findsOneWidget);

    // Tap Progress in bottom nav
    await tester.tap(find.byIcon(Icons.insights_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Progress Flow'), findsOneWidget);

    // Tap Profile in bottom nav
    await tester.tap(find.byIcon(Icons.person_outline_rounded));
    await tester.pumpAndSettle();
    expect(find.text('Profile Flow'), findsOneWidget);

    // Tap Home in bottom nav
    await tester.tap(find.byIcon(Icons.home_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Your next step'), findsOneWidget);
  });

  testWidgets('Responsive & Scaling: 320dp small viewport renders without overflow', (tester) async {
    tester.view.physicalSize = const Size(320 * 2.0, 600 * 2.0);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final reviewRepo = _FakeReviewRepo(available: 1);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    await tester.pumpWidget(
      MultiRepositoryProvider(
        providers: [
          RepositoryProvider<ReviewRepository>.value(value: reviewRepo),
          RepositoryProvider<LibraryRepository>.value(value: libraryRepo),
          RepositoryProvider<ProgressRepository>.value(value: progressRepo),
        ],
        child: const MaterialApp(
          home: HomeScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
  });

  testWidgets('Accessibility & Scaling: 1.5x and 2.0x text scaling remain bounded without overflow', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 2);
    final libraryRepo = FakeLibraryRepository();
    final progressRepo = _FakeProgressRepo();

    // Test at 1.5x
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
        textScaleFactor: 1.5,
      ),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    // Test at 2.0x
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: libraryRepo,
        progressRepo: progressRepo,
        textScaleFactor: 2.0,
      ),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });

  testWidgets('Tabs stay alive: returning to Home does not reload it', (tester) async {
    final reviewRepo = _FakeReviewRepo();
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: FakeLibraryRepository(),
        progressRepo: _FakeProgressRepo(),
      ),
    );
    await tester.pumpAndSettle();
    expect(reviewRepo.calls, 1);

    await tester.tap(find.byIcon(Icons.local_library_outlined));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.home_outlined));
    await tester.pumpAndSettle();

    expect(find.text('Your next step'), findsOneWidget);
    expect(reviewRepo.calls, 1);
  });

  testWidgets('Home shows Library and Progress while Review is still loading', (tester) async {
    final reviewRepo = _FakeReviewRepo(available: 1)..gate = Completer<void>();
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: FakeLibraryRepository(),
        progressRepo: _FakeProgressRepo(),
      ),
    );
    await tester.pump();

    expect(find.text('Checking review…'), findsOneWidget);
    expect(find.text('Add a video to your Library to begin.'), findsOneWidget);

    reviewRepo.gate!.complete();
    await tester.pumpAndSettle();
    expect(find.text('Checking review…'), findsNothing);
    expect(find.text('Review is available now.'), findsOneWidget);
  });

  testWidgets('A write revalidates the visible Home without a loading screen', (tester) async {
    final reviewRepo = _FakeReviewRepo();
    final readCache = ReadCache(FakeSession());
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: FakeLibraryRepository(),
        progressRepo: _FakeProgressRepo(),
        readCache: readCache,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('No review is available right now.'), findsOneWidget);

    reviewRepo.available = 3;
    readCache.markAllStale();
    await tester.pump();
    expect(find.text('Loading your learning journey…'), findsNothing);
    await tester.pumpAndSettle();

    expect(reviewRepo.calls, 2);
    expect(find.text('Review is available now.'), findsOneWidget);
  });

  testWidgets('A hidden tab defers revalidation until it is shown again', (tester) async {
    final reviewRepo = _FakeReviewRepo();
    final readCache = ReadCache(FakeSession());
    await tester.pumpWidget(
      _buildTestApp(
        reviewRepo: reviewRepo,
        libraryRepo: FakeLibraryRepository(),
        progressRepo: _FakeProgressRepo(),
        readCache: readCache,
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.local_library_outlined));
    await tester.pumpAndSettle();

    readCache.markAllStale();
    await tester.pumpAndSettle();
    expect(reviewRepo.calls, 1, reason: 'offstage Home must not refetch');

    await tester.tap(find.byIcon(Icons.home_outlined));
    await tester.pumpAndSettle();
    expect(reviewRepo.calls, 2);
  });
}
