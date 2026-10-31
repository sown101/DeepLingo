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
  PlanItemKind kind = PlanItemKind.review,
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
  videoTitle: kind == PlanItemKind.videoPractice ? 'A short video' : null,
  companionEntry: entry,
);

class _Plan implements StudyPlanRepository {
  List<PlanItem> items = [_item('review')];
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
    'Home needs only the plan and shows at most three open suggestions',
    (tester) async {
      final plan = _Plan()
        ..items = [
          _item('accepted', status: PlanItemStatus.accepted),
          _item('first'),
          _item('dismissed', status: PlanItemStatus.dismissed),
          _item('second'),
          _item('third'),
          _item('fourth'),
        ];
      final router = await _pump(tester, plan);

      expect(tester.takeException(), isNull);
      expect(plan.days, [localDay()]);
      expect(
        find.text('Chào bạn! Mình có vài gợi ý cho hôm nay.'),
        findsOneWidget,
      );
      expect(find.text('Suggestion first'), findsOneWidget);
      expect(find.text('Suggestion second'), findsOneWidget);
      expect(find.text('Suggestion third'), findsOneWidget);
      expect(find.text('Suggestion accepted'), findsNothing);
      expect(find.text('Suggestion dismissed'), findsNothing);
      expect(find.text('Suggestion fourth'), findsNothing);
      expect(find.text('Start'), findsNWidgets(3));
      expect(find.text('Continue watching'), findsNothing);
      expect(find.text('Speak for one minute'), findsNothing);
      expect(router.routeInformationProvider.value.uri.path, AppRoutes.home);
      expect(plan.accepted, isEmpty);
    },
  );

  testWidgets(
    'a pending or failed calendar never blocks the greeting and choices',
    (tester) async {
      final calendar = _Calendar()..pending = Completer<ActivityCalendar>();
      await _pump(tester, _Plan(), calendar: calendar);
      expect(find.text('Suggestion review'), findsOneWidget);
      expect(find.textContaining('day streak'), findsNothing);
      calendar.pending!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text('Start'), findsOneWidget);
    },
  );

  testWidgets('shows the server streak as secondary text', (tester) async {
    final calendar = _Calendar();
    await _pump(tester, _Plan(), calendar: calendar);
    expect(find.text('4-day streak'), findsOneWidget);
    expect(calendar.calls, 1);
    expect(find.text('Start'), findsOneWidget);
  });

  testWidgets('plan failure can be retried without unrelated repositories', (
    tester,
  ) async {
    final plan = _Plan()..failLoad = true;
    await _pump(tester, plan);
    expect(find.text('Your suggestions could not be loaded.'), findsOneWidget);
    expect(find.text('Start'), findsNothing);
    plan.failLoad = false;
    await tester.tap(find.text('Retry suggestions'));
    await tester.pumpAndSettle();
    expect(plan.days.length, 2);
    expect(find.text('Suggestion review'), findsOneWidget);
    expect(find.text('Your suggestions could not be loaded.'), findsNothing);
  });

  testWidgets('shows the empty state when there are no open suggestions', (
    tester,
  ) async {
    final plan = _Plan()
      ..items = [_item('done', status: PlanItemStatus.accepted)];
    await _pump(tester, plan);
    expect(find.text('You are all set for today.'), findsOneWidget);
    expect(find.text('Start'), findsNothing);
  });

  testWidgets(
    'Start opens Watch immediately even while acceptance is pending',
    (tester) async {
      final video = _item('video', kind: PlanItemKind.videoPractice);
      final plan = _Plan()
        ..items = [video]
        ..pendingAccept = Completer<PlanItem>();
      await _pump(tester, plan);
      await tester.tap(find.text('Start'));
      await tester.pumpAndSettle();
      expect(plan.accepted, ['video']);
      expect(find.text('Opened /library/videos/$_video/watch'), findsOneWidget);
      plan.pendingAccept!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text('Opened /library/videos/$_video/watch'), findsOneWidget);
    },
  );

  for (final (item, destination) in [
    (_item('review'), '/review'),
    (_item('words', kind: PlanItemKind.myWords), '/words'),
    (_item('add', kind: PlanItemKind.addVideo), '/library'),
    (
      _item(
        'talk',
        kind: PlanItemKind.conversation,
        entry: PlanCompanionEntry.home,
      ),
      '/agent?mode=conversation&entry=home',
    ),
    (
      _item(
        'video-talk',
        kind: PlanItemKind.conversation,
        entry: PlanCompanionEntry.video,
      ),
      '/agent?mode=conversation&entry=video&item=$_video',
    ),
  ]) {
    testWidgets('Start opens $destination when acceptance fails', (
      tester,
    ) async {
      final plan = _Plan()
        ..items = [item]
        ..failAccept = true;
      await _pump(tester, plan);
      await tester.tap(find.text('Start'));
      await tester.pumpAndSettle();
      expect(plan.accepted, [item.id]);
      expect(find.text('Opened $destination'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets(
    'Not today keeps a pending or failed choice, then retries dismissal',
    (tester) async {
      final plan = _Plan()..pendingDismiss = Completer<PlanItem>();
      await _pump(tester, plan);
      await tester.tap(find.text('Not today'));
      await tester.pump();
      expect(find.text('Suggestion review'), findsOneWidget);
      plan.pendingDismiss!.completeError(const NetworkFailure());
      await tester.pumpAndSettle();
      expect(find.text('Suggestion review'), findsOneWidget);
      plan.pendingDismiss = null;
      await tester.tap(find.text('Not today'));
      await tester.pumpAndSettle();
      expect(plan.dismissed, ['review', 'review']);
      expect(find.text('Suggestion review'), findsNothing);
      expect(find.text('You are all set for today.'), findsOneWidget);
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
    expect(find.text('Greeting for learner B'), findsOneWidget);
    expect(find.text('2-day streak'), findsOneWidget);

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
    expect(find.text('Suggestion learner-a'), findsNothing);
    expect(find.text('99-day streak'), findsNothing);
    expect(find.text('Suggestion learner-b'), findsOneWidget);
    expect(find.text('2-day streak'), findsOneWidget);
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
      await tester.tap(find.text('Not today'));
      await tester.pump();
      plan
        ..pendingDismiss = null
        ..intro = 'Greeting for learner B';
      session.switchTo('learner-b');
      await tester.pumpAndSettle();
      oldDismissal.complete(_item('review', status: PlanItemStatus.dismissed));
      await tester.pumpAndSettle();
      expect(find.text('Greeting for learner B'), findsOneWidget);
      expect(find.text('Suggestion review'), findsOneWidget);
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
    await tester.ensureVisible(find.text('Not today'));
    expect(find.text('Suggestion review'), findsOneWidget);
  });
}
