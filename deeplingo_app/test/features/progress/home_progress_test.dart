import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learning_progress.dart';
import 'package:deeplingo_app/features/progress/presentation/progress_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../support/home_progress_fakes.dart';
import '../library/fakes.dart';
import '../onboarding/fakes.dart';

Future<GoRouter> _pump(
  WidgetTester tester, {
  required HomeTestPlan plan,
  required ProgressTestRepository progress,
  FakeOnboardingRepository? onboarding,
  String initial = AppRoutes.home,
}) async {
  Widget destination(BuildContext context, String name) => Scaffold(
    body: Column(
      children: [
        Text('Existing $name flow'),
        TextButton(
          onPressed: () => context.pop(),
          child: const Text('Back Home'),
        ),
      ],
    ),
  );
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(path: AppRoutes.home, builder: (_, _) => const HomeScreen()),
      GoRoute(
        path: AppRoutes.progress,
        builder: (_, state) => ProgressScreen(
          languageCode: state.uri.queryParameters['language'] ?? 'en',
          libraryItemId: state.uri.queryParameters['video'],
        ),
      ),
      GoRoute(
        path: AppRoutes.library,
        builder: (context, _) => destination(context, 'Library'),
      ),
      GoRoute(
        path: AppRoutes.review,
        builder: (context, _) => destination(context, 'Review'),
      ),
    ],
  );
  addTearDown(router.dispose);
  final profile =
      onboarding ??
      (FakeOnboardingRepository()
        ..profile = const LearnerLanguageProfile(
          learningLanguageCode: 'en',
          supportLanguageCode: 'vi',
          isComplete: true,
        ));
  await tester.pumpWidget(
    MultiProvider(
      providers: [
        Provider<StudyPlanRepository>.value(value: plan),
        Provider<LearningProgressRepository>.value(value: progress),
        Provider<LibraryRepository>.value(value: FakeLibraryRepository()),
        Provider<OnboardingRepository>.value(value: profile),
      ],
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
      ),
    ),
  );
  return router;
}

String? _stageCount(WidgetTester tester, int rung) =>
    tester.widget<Text>(find.byKey(Key('word-stage-$rung'))).data;

void main() {
  test(
    'word-stage DTO requires bounded server stages and valid identities',
    () {
      final word = {
        'concept_id': progressIdentity(1),
        'language_code': 'en',
        'text': 'tea',
        'saved': true,
        'status': 'active',
        'rung': 3,
      };
      final parsed = parseProgressWords({
        'words': [word],
      }, 'en');
      expect(parsed.single.rung, 3);
      expect(WordProgress(parsed).stages[3], 1);
      for (final invalid in [-1, 6]) {
        expect(
          () => parseProgressWords({
            'words': [
              {...word, 'rung': invalid},
            ],
          }, 'en'),
          throwsA(isA<FormatException>()),
        );
      }
      expect(
        () => parseProgressWords({
          'words': [
            {...word, 'concept_id': 'not-an-id'},
          ],
        }, 'en'),
        throwsA(isA<FormatException>()),
      );
    },
  );

  testWidgets('Home has loading and honest new-learner suggestion states', (
    tester,
  ) async {
    final plan = HomeTestPlan(items: [])..pending = Completer<StudyPlan>();
    await _pump(tester, plan: plan, progress: ProgressTestRepository());
    await tester.pump();
    expect(find.text('Preparing your suggestions…'), findsOneWidget);
    plan.pending!.complete(plan.planFor(localDay()));
    await tester.pumpAndSettle();
    expect(find.text(homeGreeting), findsOneWidget);
    expect(find.text('You are all set for today.'), findsOneWidget);
    expect(find.text('Start'), findsNothing);
    expect(
      find.text('Practice evidence is available for your skills.'),
      findsNothing,
    );
  });

  testWidgets(
    'Home uses server suggestions and existing Review, Library and Progress paths',
    (tester) async {
      final plan = HomeTestPlan(
        items: [
          homeSuggestion(1, reason: 'Review your due words.'),
          homeSuggestion(
            2,
            kind: PlanItemKind.addVideo,
            reason: 'Choose a video.',
          ),
        ],
      );
      final router = await _pump(
        tester,
        plan: plan,
        progress: ProgressTestRepository(),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start').first);
      await tester.pumpAndSettle();
      expect(find.text('Existing Review flow'), findsOneWidget);
      await tester.tap(find.text('Back Home'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start').last);
      await tester.pumpAndSettle();
      expect(find.text('Existing Library flow'), findsOneWidget);
      await tester.tap(find.text('Back Home'));
      await tester.pumpAndSettle();
      router.go(AppRoutes.progress);
      await tester.pumpAndSettle();
      expect(find.text('Learning progress'), findsOneWidget);
      expect(find.text('No tracked words yet.'), findsOneWidget);
    },
  );

  testWidgets('Home refreshes authoritative suggestions on return and retry', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    await _pump(tester, plan: plan, progress: ProgressTestRepository());
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start'));
    await tester.pumpAndSettle();
    plan.items = [];
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    expect(find.text('You are all set for today.'), findsOneWidget);
    expect(plan.days.length, 2);
    plan.failOnce = true;
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1200);
    await tester.pumpAndSettle();
    expect(find.text('Your suggestions could not be loaded.'), findsOneWidget);
    await tester.tap(find.text('Retry suggestions'));
    await tester.pumpAndSettle();
    expect(find.text('You are all set for today.'), findsOneWidget);
    expect(find.text('Your suggestions could not be loaded.'), findsNothing);
    expect(plan.days.length, 4);
  });

  testWidgets(
    'Progress distinguishes a seen word from confirmed speaking evidence',
    (tester) async {
      final progress = ProgressTestRepository()..words = [progressWord(1)];
      await _pump(
        tester,
        plan: HomeTestPlan(),
        progress: progress,
        initial: AppRoutes.progress,
      );
      await tester.pumpAndSettle();
      expect(_stageCount(tester, 0), '1');
      for (var rung = 1; rung < 6; rung++) {
        expect(_stageCount(tester, rung), '0');
      }
      expect(
        find.text('No speaking updates yet for this selection.'),
        findsOneWidget,
      );
      expect(find.text('Used independently'), findsNothing);
      expect(find.text('Skills from your practice'), findsNothing);
    },
  );

  testWidgets(
    'Progress displays server word stages and speaking use, then refreshes',
    (tester) async {
      final due = DateTime.utc(2020);
      final progress = ProgressTestRepository()
        ..words = [progressWord(1, rung: 3, nextReviewAt: due)]
        ..history = SpeakingHistoryPage(
          sessions: [
            SpeakingHistoryItem(
              sessionId: progressIdentity(2),
              languageCode: 'en',
              libraryItemId: null,
              occurredAt: DateTime.utc(2026),
              status: 'completed',
              targets: [
                SpeakingWord(conceptId: progressIdentity(1), text: 'tea'),
              ],
              events: [
                SpeakingUse(
                  conceptId: progressIdentity(1),
                  text: 'tea',
                  kind: 'framed_use',
                ),
              ],
            ),
          ],
          nextCursor: null,
        );
      await _pump(
        tester,
        plan: HomeTestPlan(),
        progress: progress,
        initial: AppRoutes.progress,
      );
      await tester.pumpAndSettle();
      expect(_stageCount(tester, 3), '1');
      expect(_stageCount(tester, 4), '0');
      expect(find.text('tea · Used with support'), findsOneWidget);
      expect(
        find.text('1 word is due on your existing review schedule.'),
        findsOneWidget,
      );
      progress.words = [progressWord(1, rung: 4, nextReviewAt: due)];
      await tester.tap(find.text('Refresh progress'));
      await tester.pumpAndSettle();
      expect(_stageCount(tester, 3), '0');
      expect(_stageCount(tester, 4), '1');
      expect(progress.wordCalls, 2);
      expect(progress.historyCalls, 2);
      await tester.ensureVisible(find.text('Start Quick review'));
      await tester.tap(find.text('Start Quick review'));
      await tester.pumpAndSettle();
      expect(find.text('Existing Review flow'), findsOneWidget);
    },
  );

  testWidgets('Progress failure is recoverable without writing learner state', (
    tester,
  ) async {
    final progress = ProgressTestRepository()..failWordsOnce = true;
    final plan = HomeTestPlan();
    final onboarding = FakeOnboardingRepository()
      ..profile = const LearnerLanguageProfile(
        learningLanguageCode: 'en',
        supportLanguageCode: 'vi',
        isComplete: true,
      );
    await _pump(
      tester,
      plan: plan,
      progress: progress,
      onboarding: onboarding,
      initial: AppRoutes.progress,
    );
    await tester.pumpAndSettle();
    expect(find.text('Your word stages could not be loaded.'), findsOneWidget);
    await tester.tap(find.text('Retry word stages'));
    await tester.pumpAndSettle();
    expect(find.text('No tracked words yet.'), findsOneWidget);
    expect(progress.wordCalls, 2);
    expect(onboarding.saveCalls, 0);
    expect(plan.accepted, isEmpty);
    expect(plan.dismissed, isEmpty);
  });
}
