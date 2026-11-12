import 'dart:async';

import 'package:deeplingo_app/app/app_shell.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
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
  HomeTestWords? words,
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
      if (words != null) Provider<WordsRepository>.value(value: words),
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
    'Home shows the greeting before the first open video and omits old suggestions',
    (tester) async {
      final plan = HomeTestPlan(
        items: [
          homeSuggestion(1, reason: 'Review due words'),
          homeSuggestion(
            2,
            kind: PlanItemKind.videoPractice,
            title: 'First video',
          ),
          homeSuggestion(
            3,
            kind: PlanItemKind.videoPractice,
            title: 'Second video',
          ),
        ],
      );
      await tester.pumpWidget(_buildTestApp(tester, plan: plan));
      await tester.pumpAndSettle();
      expect(
        tester.getTopLeft(find.byKey(const Key('home-heading'))).dy,
        lessThan(tester.getTopLeft(find.text('First video')).dy),
      );
      expect(find.text('Second video'), findsNothing);
      expect(find.text('Review due words'), findsNothing);
      expect(find.text('Resume this video'), findsOneWidget);
      expect(plan.accepted, isEmpty);
    },
  );

  testWidgets('Home counts every due word instead of capping the chart', (
    tester,
  ) async {
    final plan = HomeTestPlan();
    final words = HomeTestWords(25);
    await tester.pumpWidget(_buildTestApp(tester, plan: plan, words: words));
    await tester.pumpAndSettle();
    expect(find.text('25'), findsOneWidget);
    expect(words.languages, ['en']);
    expect(plan.days, [localDay()]);
  });

  testWidgets(
    'Home opens Review from the due chart without accepting a plan item',
    (tester) async {
      final plan = HomeTestPlan();
      await tester.pumpWidget(
        _buildTestApp(tester, plan: plan, words: HomeTestWords(3)),
      );
      await tester.pumpAndSettle();
      expect(find.text('3'), findsOneWidget);
      await tester.ensureVisible(find.text('Review now'));
      await tester.tap(find.text('Review now'));
      await tester.pumpAndSettle();
      expect(plan.accepted, isEmpty);
      expect(find.text('Review Flow'), findsOneWidget);
    },
  );

  testWidgets('Home shows zero due words when the server returns none', (
    tester,
  ) async {
    final plan = HomeTestPlan(items: []);
    await tester.pumpWidget(
      _buildTestApp(tester, plan: plan, words: HomeTestWords()),
    );
    await tester.pumpAndSettle();
    expect(find.text('Resume this video'), findsNothing);
    expect(find.text('No words come due in the next 7 days.'), findsOneWidget);
    expect(plan.accepted, isEmpty);
  });

  testWidgets('Home omits the retired skills card and has no Progress tab', (
    tester,
  ) async {
    await tester.pumpWidget(_buildTestApp(tester, plan: HomeTestPlan()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('home-heading')), findsOneWidget);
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
        expect(find.byTooltip(label), findsOneWidget);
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
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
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
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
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
          MediaQuery.textScalerOf(
            tester.element(find.byKey(const Key('home-heading'))),
          ).scale(10),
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
    expect(find.byKey(const Key('home-heading')), findsOneWidget);
    expect(plan.days.length, 1);
  });

  testWidgets(
    'Home shows the video while its activity calendar is still loading',
    (tester) async {
      final calendar = HomeTestCalendar()
        ..pending = Completer<ActivityCalendar>();
      await tester.pumpWidget(
        _buildTestApp(tester, plan: HomeTestPlan(), calendar: calendar),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
      expect(find.text('Resume this video'), findsOneWidget);
      expect(find.textContaining('Current streak 4 days'), findsNothing);
      calendar.pending!.complete(
        const ActivityCalendar(days: [], activeDays: 4, currentStreakDays: 4),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('Current streak 4 days'), findsOneWidget);
      expect(find.text('Resume this video'), findsOneWidget);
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
    expect(find.byKey(const Key('home-heading')), findsOneWidget);
    plan.items = [
      homeSuggestion(
        2,
        kind: PlanItemKind.videoPractice,
        title: 'Updated video',
      ),
    ];
    readCache.markAllStale();
    await tester.pump();
    expect(find.text('Preparing your suggestions…'), findsNothing);
    await tester.pumpAndSettle();
    expect(plan.days.length, 2);
    expect(find.text('Updated video'), findsOneWidget);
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
