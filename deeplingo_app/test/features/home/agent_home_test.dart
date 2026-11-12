import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../core/api_client_test.dart' show FakeSession;

const _video = '11111111-1111-1111-1111-111111111111';

PlanItem _item(
  String id, {
  PlanItemKind kind = PlanItemKind.videoPractice,
  PlanItemStatus status = PlanItemStatus.open,
  PlanCompanionEntry? entry,
}) => PlanItem(
  id: id,
  kind: kind,
  status: status,
  minutes: 3,
  reason: 'Suggestion $id',
  libraryItemId:
      kind == PlanItemKind.videoPractice || entry == PlanCompanionEntry.video
      ? _video
      : null,
  videoTitle: kind == PlanItemKind.videoPractice ? 'Video $id' : null,
  companionEntry: entry,
);

class _Plan implements StudyPlanRepository {
  List<PlanItem> items = [_item('video')];
  String intro = 'Chào bạn! Mình có vài gợi ý cho hôm nay.';
  final days = <String>[];
  final accepted = <String>[];
  final dismissed = <String>[];
  bool failLoad = false;
  bool failAccept = false;
  bool failDismiss = false;
  Completer<PlanItem>? pendingAccept;
  Completer<PlanItem>? pendingDismiss;
  Completer<StudyPlan>? pendingLoad;

  @override
  Future<StudyPlan> today(String day) async {
    days.add(day);
    if (failLoad) throw const NetworkFailure();
    if (pendingLoad case final pending?) return pending.future;
    return StudyPlan(
      planId: 'plan',
      day: day,
      languageCode: 'en',
      intro: intro,
      items: items,
    );
  }

  @override
  Future<PlanItem> accept(String itemId) async {
    accepted.add(itemId);
    if (failAccept) throw const NetworkFailure();
    if (pendingAccept case final pending?) return pending.future;
    return items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.accepted);
  }

  @override
  Future<PlanItem> dismiss(String itemId) async {
    dismissed.add(itemId);
    if (failDismiss) throw const NetworkFailure();
    if (pendingDismiss case final pending?) return pending.future;
    return items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.dismissed);
  }
}

class _Calendar extends Fake implements LearnerStatsRepository {
  bool fail = false;
  int streak = 4;
  Completer<ActivityCalendar>? pending;
  int calls = 0;

  @override
  Future<ActivityCalendar> loadActivityCalendar({int days = 84}) async {
    calls++;
    if (fail) throw const NetworkFailure();
    if (pending case final wait?) return wait.future;
    return ActivityCalendar(
      days: const [],
      activeDays: streak,
      currentStreakDays: streak,
    );
  }
}

class _Session extends FakeSession {
  String principal = 'learner-a';

  @override
  String get principalId => principal;

  void switchTo(String value) {
    principal = value;
    notifyListeners();
  }
}

Future<GoRouter> _pump(
  WidgetTester tester,
  _Plan plan, {
  _Calendar? calendar,
  _Session? session,
  double textScale = 1,
}) async {
  final router = GoRouter(
    initialLocation: AppRoutes.home,
    routes: [
      GoRoute(path: AppRoutes.home, builder: (_, _) => const HomeScreen()),
      GoRoute(
        path: '/:rest(.*)',
        builder: (_, state) => Scaffold(body: Text('Opened ${state.uri}')),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    MultiProvider(
      providers: [
        Provider<StudyPlanRepository>.value(value: plan),
        if (session != null)
          ChangeNotifierProvider<SessionManager>.value(value: session),
        if (calendar != null)
          Provider<LearnerStatsRepository>.value(value: calendar),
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

void main() {
  testWidgets(
    'Home shows only the first open video, without the old suggestion list',
    (tester) async {
      final plan = _Plan()
        ..items = [
          _item('accepted', status: PlanItemStatus.accepted),
          _item('review', kind: PlanItemKind.review),
          _item('first'),
          _item('dismissed', status: PlanItemStatus.dismissed),
          _item('second'),
        ];
      final router = await _pump(tester, plan);
      expect(tester.takeException(), isNull);
      expect(plan.days, [localDay()]);
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
      expect(find.text('Video first'), findsOneWidget);
      expect(find.text('Video second'), findsNothing);
      expect(find.text('Video dismissed'), findsNothing);
      expect(find.text('Video accepted'), findsNothing);
      expect(find.text('Video video'), findsNothing);
      expect(find.text('Resume this video'), findsOneWidget);
      expect(router.routeInformationProvider.value.uri.path, AppRoutes.home);
      expect(plan.accepted, isEmpty);
    },
  );

  testWidgets(
    'a pending or failed calendar never blocks the greeting and choices',
    (tester) async {
      final calendar = _Calendar()..pending = Completer<ActivityCalendar>();
      await _pump(tester, _Plan(), calendar: calendar);
      expect(find.text('Video video'), findsOneWidget);
      expect(find.textContaining('Current streak'), findsNothing);
      calendar.pending!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text('Resume this video'), findsOneWidget);
    },
  );

  testWidgets('shows the server streak as secondary text', (tester) async {
    final calendar = _Calendar();
    await _pump(tester, _Plan(), calendar: calendar);
    expect(find.textContaining('Current streak 4 days'), findsOneWidget);
    expect(calendar.calls, 1);
    expect(find.text('Resume this video'), findsOneWidget);
  });

  testWidgets('plan failure can be retried without unrelated repositories', (
    tester,
  ) async {
    final plan = _Plan()..failLoad = true;
    await _pump(tester, plan);
    expect(find.text('Your suggestions could not be loaded.'), findsOneWidget);
    expect(find.text('Resume this video'), findsNothing);
    plan.failLoad = false;
    await tester.tap(find.text('Retry suggestions'));
    await tester.pumpAndSettle();
    expect(plan.days.length, 2);
    expect(find.text('Video video'), findsOneWidget);
    expect(find.text('Your suggestions could not be loaded.'), findsNothing);
  });

  testWidgets('shows the empty state when there are no open suggestions', (
    tester,
  ) async {
    final plan = _Plan()
      ..items = [_item('done', status: PlanItemStatus.accepted)];
    await _pump(tester, plan);
    expect(find.byKey(const Key('home-resume-card')), findsNothing);
    expect(find.text('Resume this video'), findsNothing);
  });

  testWidgets(
    'Start opens Watch immediately even while acceptance is pending',
    (tester) async {
      final video = _item('video', kind: PlanItemKind.videoPractice);
      final plan = _Plan()
        ..items = [video]
        ..pendingAccept = Completer<PlanItem>();
      await _pump(tester, plan);
      await tester.tap(find.text('Resume this video'));
      await tester.pumpAndSettle();
      expect(plan.accepted, ['video']);
      expect(find.text('Opened /library/videos/$_video/watch'), findsOneWidget);
      plan.pendingAccept!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text('Opened /library/videos/$_video/watch'), findsOneWidget);
    },
  );

  for (final item in [
    _item('review', kind: PlanItemKind.review),
    _item('words', kind: PlanItemKind.myWords),
    _item('add', kind: PlanItemKind.addVideo),
    _item(
      'talk',
      kind: PlanItemKind.conversation,
      entry: PlanCompanionEntry.home,
    ),
    _item(
      'video-talk',
      kind: PlanItemKind.conversation,
      entry: PlanCompanionEntry.video,
    ),
  ]) {
    testWidgets('Home leaves ${item.kind.name} suggestions to Tata', (
      tester,
    ) async {
      final plan = _Plan()..items = [item];
      final router = await _pump(tester, plan);
      expect(find.text(item.reason), findsNothing);
      expect(find.text('Resume this video'), findsNothing);
      expect(router.routeInformationProvider.value.uri.path, AppRoutes.home);
      expect(plan.accepted, isEmpty);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets(
    'Not today keeps a pending or failed choice, then retries dismissal',
    (tester) async {
      final plan = _Plan()..pendingDismiss = Completer<PlanItem>();
      await _pump(tester, plan);
      await tester.tap(find.byTooltip('Not today'));
      await tester.pump();
      expect(find.text('Video video'), findsOneWidget);
      plan.pendingDismiss!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(find.text('Video video'), findsOneWidget);
      plan.pendingDismiss = null;
      await tester.tap(find.byTooltip('Not today'));
      await tester.pumpAndSettle();
      expect(plan.dismissed, ['video', 'video']);
      expect(find.text('Video video'), findsNothing);
      expect(find.byKey(const Key('home-resume-card')), findsNothing);
    },
  );

  testWidgets('account switch rejects late plan and calendar responses', (
    tester,
  ) async {
    final oldPlan = Completer<StudyPlan>();
    final oldCalendar = Completer<ActivityCalendar>();
    final plan = _Plan()..pendingLoad = oldPlan;
    final calendar = _Calendar()..pending = oldCalendar;
    final session = _Session();
    addTearDown(session.dispose);
    await _pump(tester, plan, calendar: calendar, session: session);
    expect(find.text('Preparing your suggestions…'), findsOneWidget);

    plan
      ..pendingLoad = null
      ..intro = 'Greeting for learner B'
      ..items = [_item('learner-b')];
    calendar
      ..pending = null
      ..streak = 2;
    session.switchTo('learner-b');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('home-heading')), findsOneWidget);
    expect(find.textContaining('Current streak 2 days'), findsOneWidget);

    oldPlan.complete(
      StudyPlan(
        planId: 'old-plan',
        day: localDay(),
        languageCode: 'en',
        intro: 'Private greeting for learner A',
        items: [_item('learner-a')],
      ),
    );
    oldCalendar.complete(
      const ActivityCalendar(days: [], activeDays: 99, currentStreakDays: 99),
    );
    await tester.pumpAndSettle();
    expect(find.text('Private greeting for learner A'), findsNothing);
    expect(find.text('Video learner-a'), findsNothing);
    expect(find.textContaining('Current streak 99 days'), findsNothing);
    expect(find.text('Video learner-b'), findsOneWidget);
    expect(find.textContaining('Current streak 2 days'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'late dismissal from another account cannot hide its matching suggestion',
    (tester) async {
      final oldDismissal = Completer<PlanItem>();
      final plan = _Plan()..pendingDismiss = oldDismissal;
      final session = _Session();
      addTearDown(session.dispose);
      await _pump(tester, plan, session: session);
      await tester.tap(find.byTooltip('Not today'));
      await tester.pump();
      plan
        ..pendingDismiss = null
        ..intro = 'Greeting for learner B';
      session.switchTo('learner-b');
      await tester.pumpAndSettle();
      oldDismissal.complete(_item('video', status: PlanItemStatus.dismissed));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('home-heading')), findsOneWidget);
      expect(find.text('Video video'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('mobile Home supports large text without layout errors', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await _pump(tester, _Plan(), calendar: _Calendar(), textScale: 2);
    expect(tester.takeException(), isNull);
    await tester.ensureVisible(find.byTooltip('Not today'));
    expect(find.text('Video video'), findsOneWidget);
  });
}
