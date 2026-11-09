import 'dart:async';

import 'package:deeplingo_app/app/app_shell.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../core/api_client_test.dart' show FakeSession;
import '../support/home_progress_fakes.dart';

Widget _buildTestApp(
  WidgetTester tester, {
  required HomeTestPlan plan,
  HomeTestCalendar? calendar,
  double textScaleFactor = 1,
  ReadCache? readCache,
}) {
  final router = GoRouter(
    initialLocation: AppRoutes.home,
    routes: [
      GoRoute(
        path: AppRoutes.review,
        builder: (_, _) => const Scaffold(body: Text('Review Flow')),
      ),
      GoRoute(
        path: AppRoutes.agent,
        builder: (_, _) => const Scaffold(body: Text('Tata Flow')),
      ),
      StatefulShellRoute.indexedStack(
        builder: (context, state, shell) => AppShell(navigationShell: shell),
        branches: [
          for (final (path, label) in [
            (AppRoutes.home, 'Home'),
            (AppRoutes.notebooks, 'Notebook'),
            (AppRoutes.progress, 'Progress'),
          ])
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: path,
                  builder: (_, _) => path == AppRoutes.home
                      ? const HomeScreen()
                      : Scaffold(body: Text('$label Flow')),
                ),
              ],
            ),
        ],
      ),
    ],
  );
  addTearDown(router.dispose);
  return MultiProvider(
    providers: [
      Provider<StudyPlanRepository>.value(value: plan),
      if (calendar != null)
        Provider<LearnerStatsRepository>.value(value: calendar),
      if (readCache != null)
        ChangeNotifierProvider<ReadCache>.value(value: readCache),
    ],
    child: MaterialApp.router(
      theme: AppTheme.lightTheme,
      routerConfig: router,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(textScaleFactor)),
        child: child!,
      ),
    ),
  );
}

void main() {
  testWidgets(
    'Home renders the agent greeting before at most three server suggestions',
    (tester) async {
      final plan = HomeTestPlan(
        items: [
          for (var i = 1; i <= 4; i++)
            homeSuggestion(i, reason: 'Suggestion $i'),
        ],
      );
      await tester.pumpWidget(_buildTestApp(tester, plan: plan));
      await tester.pumpAndSettle();

      final greeting = tester.getTopLeft(find.text(homeGreeting)).dy;
      final first = tester.getTopLeft(find.text('Suggestion 1')).dy;
      final second = tester.getTopLeft(find.text('Suggestion 2')).dy;
      final third = tester.getTopLeft(find.text('Suggestion 3')).dy;
      expect(greeting < first, isTrue);
      expect(first < second && second < third, isTrue);
      expect(find.text('Start'), findsNWidgets(3));
      expect(find.text('Suggestion 4'), findsNothing);
      expect(find.text('Continue watching'), findsNothing);
      expect(find.text('Your progress'), findsNothing);
      expect(plan.accepted, isEmpty);
    },
  );

  testWidgets(
    'Home keeps the review count supplied by the server instead of capping it',
    (tester) async {
      final plan = HomeTestPlan(
        items: [homeSuggestion(1, reason: 'Review 25 due words.', count: 25)],
      );
      await tester.pumpWidget(_buildTestApp(tester, plan: plan));
      await tester.pumpAndSettle();
      expect(find.text('Review 25 due words.'), findsOneWidget);
      expect(find.text('20+ words to review'), findsNothing);
      expect(plan.days, [localDay()]);
    },
  );

  testWidgets(
    'Home shows the server review suggestion and opens its existing route',
    (tester) async {
      final plan = HomeTestPlan(
        items: [homeSuggestion(1, reason: 'Review 3 due words.', count: 3)],
      );
      await tester.pumpWidget(_buildTestApp(tester, plan: plan));
      await tester.pumpAndSettle();
      expect(find.text('Review 3 due words.'), findsOneWidget);
      await tester.tap(find.text('Start'));
      await tester.pumpAndSettle();
      expect(plan.accepted, [progressIdentity(1)]);
      expect(find.text('Review Flow'), findsOneWidget);
    },
  );

  testWidgets(
    'Home never invents due items when the server has no suggestions',
    (tester) async {
      final plan = HomeTestPlan(items: []);
      await tester.pumpWidget(_buildTestApp(tester, plan: plan));
      await tester.pumpAndSettle();
      expect(find.text('You are all set for today.'), findsOneWidget);
      expect(find.text('Start'), findsNothing);
      expect(find.textContaining('words to review'), findsNothing);
      expect(plan.accepted, isEmpty);
    },
  );

  testWidgets('Home omits the retired skills card and has no Progress tab', (
    tester,
  ) async {
    await tester.pumpWidget(_buildTestApp(tester, plan: HomeTestPlan()));
    await tester.pumpAndSettle();
    expect(find.text(homeGreeting), findsOneWidget);
    expect(
      find.text('Practice evidence is available for your skills.'),
      findsNothing,
    );
    expect(find.text('Your progress'), findsNothing);
    expect(find.byIcon(Icons.insights_outlined), findsNothing);
  });

  testWidgets(
    'Navigation Shell renders all four destinations and opens the correct flow',
    (tester) async {
      await tester.pumpWidget(_buildTestApp(tester, plan: HomeTestPlan()));
      await tester.pumpAndSettle();
      for (final label in ['Home', 'Notebook', 'Tata', 'Progress']) {
        expect(find.text(label), findsWidgets);
      }
      for (final (icon, label) in [
        (Icons.book_outlined, 'Notebook'),
        (Icons.bar_chart_outlined, 'Progress'),
      ]) {
        await tester.tap(find.byIcon(icon));
        await tester.pumpAndSettle();
        expect(find.text('$label Flow'), findsOneWidget);
      }
      await tester.tap(find.byIcon(Icons.home_outlined));
      await tester.pumpAndSettle();
      expect(find.text(homeGreeting), findsOneWidget);
      await tester.tap(find.byIcon(Icons.mic_none_rounded));
      await tester.pumpAndSettle();
      expect(find.text('Tata Flow'), findsOneWidget);
    },
  );

  testWidgets(
    'Responsive & Scaling: 320dp small viewport renders without overflow',
    (tester) async {
      tester.view.physicalSize = const Size(640, 1200);
      tester.view.devicePixelRatio = 2;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(_buildTestApp(tester, plan: HomeTestPlan()));
      await tester.pumpAndSettle();
      expect(find.text(homeGreeting), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Accessibility & Scaling: 1.5x and 2.0x text scaling remain bounded without overflow',
    (tester) async {
      for (final scale in [1.5, 2.0]) {
        await tester.pumpWidget(
          _buildTestApp(tester, plan: HomeTestPlan(), textScaleFactor: scale),
        );
        await tester.pumpAndSettle();
        expect(
          MediaQuery.textScalerOf(tester.element(find.text(homeGreeting)))
              .scale(10),
          scale * 10,
        );
        expect(tester.takeException(), isNull);
      }
    },
  );

  testWidgets('Tabs stay alive: returning to Home does not reload it', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    await tester.pumpWidget(_buildTestApp(tester, plan: plan));
    await tester.pumpAndSettle();
    expect(plan.days.length, 1);
    await tester.tap(find.byIcon(Icons.book_outlined));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.home_outlined));
    await tester.pumpAndSettle();
    expect(find.text(homeGreeting), findsOneWidget);
    expect(plan.days.length, 1);
  });

  testWidgets(
    'Home shows suggestions while its secondary calendar is still loading',
    (tester) async {
      final calendar = HomeTestCalendar()
        ..pending = Completer<ActivityCalendar>();
      await tester.pumpWidget(
        _buildTestApp(tester, plan: HomeTestPlan(), calendar: calendar),
      );
      await tester.pumpAndSettle();
      expect(find.text(homeGreeting), findsOneWidget);
      expect(find.text('Start'), findsOneWidget);
      expect(find.text('4-day streak'), findsNothing);
      calendar.pending!.complete(
        const ActivityCalendar(days: [], activeDays: 4, currentStreakDays: 4),
      );
      await tester.pumpAndSettle();
      expect(find.text('4-day streak'), findsOneWidget);
      expect(find.text('Start'), findsOneWidget);
    },
  );

  testWidgets('A write revalidates the visible Home without a loading screen', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    final readCache = ReadCache(FakeSession());
    await tester.pumpWidget(
      _buildTestApp(tester, plan: plan, readCache: readCache),
    );
    await tester.pumpAndSettle();
    expect(find.text(homeGreeting), findsOneWidget);
    plan.intro = 'Your updated server greeting.';
    readCache.markAllStale();
    await tester.pump();
    expect(find.text('Preparing your suggestions…'), findsNothing);
    await tester.pumpAndSettle();
    expect(plan.days.length, 2);
    expect(find.text('Your updated server greeting.'), findsOneWidget);
  });

  testWidgets('A hidden tab defers revalidation until it is shown again', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    final readCache = ReadCache(FakeSession());
    await tester.pumpWidget(
      _buildTestApp(tester, plan: plan, readCache: readCache),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.book_outlined));
    await tester.pumpAndSettle();
    readCache.markAllStale();
    await tester.pumpAndSettle();
    expect(plan.days.length, 1, reason: 'offstage Home must not refetch');
    await tester.tap(find.byIcon(Icons.home_outlined));
    await tester.pumpAndSettle();
    expect(plan.days.length, 2);
  });
}
