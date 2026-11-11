import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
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
        path: AppRoutes.libraryVideoWatch,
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
        Provider<WordsRepository>.value(value: HomeTestWords(2)),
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

void main() {
  testWidgets('Home has loading and honest new-learner suggestion states', (
    tester,
  ) async {
    final plan = HomeTestPlan(items: [])..pending = Completer<StudyPlan>();
    await _pump(tester, plan: plan);
    await tester.pump();
    expect(find.text('Preparing your suggestions…'), findsOneWidget);
    plan.pending!.complete(plan.planFor(localDay()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('home-heading')), findsOneWidget);
    expect(find.byKey(const Key('home-resume-card')), findsNothing);
    expect(find.text('Start'), findsNothing);
    expect(
      find.text('Practice evidence is available for your skills.'),
      findsNothing,
    );
  });

  testWidgets('Home uses server video and existing Review and Watch paths', (
    tester,
  ) async {
    final plan = HomeTestPlan(
      items: [
        homeSuggestion(1, reason: 'Review your due words.'),
        homeSuggestion(2, kind: PlanItemKind.videoPractice),
      ],
    );
    await _pump(tester, plan: plan);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Review now'));
    await tester.pumpAndSettle();
    expect(find.text('Existing Review flow'), findsOneWidget);
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Resume this video'));
    await tester.pumpAndSettle();
    expect(find.text('Existing Library flow'), findsOneWidget);
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
  });

  testWidgets('Home refreshes authoritative suggestions on return and retry', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    await _pump(tester, plan: plan);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Resume this video'));
    await tester.pumpAndSettle();
    plan.items = [];
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('home-resume-card')), findsNothing);
    expect(plan.days.length, 2);
    plan.failOnce = true;
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1200);
    await tester.pumpAndSettle();
    expect(find.text('Your suggestions could not be loaded.'), findsOneWidget);
    await tester.tap(find.text('Retry suggestions'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('home-resume-card')), findsNothing);
    expect(find.text('Your suggestions could not be loaded.'), findsNothing);
    expect(plan.days.length, 4);
  });
}
