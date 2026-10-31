import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/plan/presentation/study_plan_card.dart';

const _item = '11111111-1111-1111-1111-111111111111';
String _id(int n) => '00000000-0000-0000-0000-00000000000$n';

// Mirrors backend StudyPlanView.
Map<String, Object?> _rawPlan() => {
  'plan_id': _id(9),
  'day': '2026-10-17',
  'language_code': 'en',
  'intro': 'Chào bạn! Hôm nay mình có ba gợi ý nhỏ.',
  'items': [
    {
      'id': _id(1),
      'kind': 'review',
      'status': 'open',
      'minutes': 2,
      'reason': 'Ôn 4 mục để nhớ lâu hơn.',
      'item_count': 4,
      'library_item_id': null,
      'video_title': null,
      'companion_entry': null,
    },
    {
      'id': _id(2),
      'kind': 'conversation',
      'status': 'open',
      'minutes': 5,
      'reason': 'Nói về video nhé.',
      'item_count': null,
      'library_item_id': _item,
      'video_title': "Neil's difficult summer job",
      'companion_entry': 'video',
    },
    {
      'id': _id(3),
      'kind': 'video_practice',
      'status': 'open',
      'minutes': 5,
      'reason': 'Làm bài ngắn nhé.',
      'item_count': null,
      'library_item_id': _item,
      'video_title': "Neil's difficult summer job",
      'companion_entry': null,
    },
  ],
};

class _FakePlanRepository implements StudyPlanRepository {
  _FakePlanRepository({this.fail = false, this.failAccept = false});
  final bool fail;
  final bool failAccept;
  final accepted = <String>[];
  final dismissed = <String>[];
  final days = <String>[];

  @override
  Future<StudyPlan> today(String day) async {
    days.add(day);
    if (fail) throw const NetworkFailure();
    return decodeStudyPlan(_rawPlan());
  }

  @override
  Future<PlanItem> accept(String itemId) async {
    accepted.add(itemId);
    if (failAccept) throw const NetworkFailure();
    return decodeStudyPlan(_rawPlan()).items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.accepted);
  }

  @override
  Future<PlanItem> dismiss(String itemId) async {
    dismissed.add(itemId);
    return decodeStudyPlan(_rawPlan()).items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.dismissed);
  }
}

Widget _app(StudyPlanRepository? repository) {
  final router = GoRouter(
    initialLocation: '/home',
    routes: [
      GoRoute(
        path: '/home',
        builder: (context, state) =>
            const Scaffold(body: SingleChildScrollView(child: StudyPlanCard())),
      ),
      GoRoute(
        path: '/:rest(.*)',
        builder: (context, state) => Scaffold(body: Text('at ${state.uri}')),
      ),
    ],
  );
  final app = MaterialApp.router(
    theme: AppTheme.lightTheme,
    routerConfig: router,
  );
  return repository == null
      ? app
      : Provider<StudyPlanRepository>.value(value: repository, child: app);
}

void main() {
  group('study plan decoding', () {
    test('accepts the backend shape and maps items to existing screens', () {
      final plan = decodeStudyPlan(_rawPlan());
      expect(plan.items.map(planItemPath).toList(), [
        '/review',
        '/agent?mode=conversation&entry=video&item=$_item',
        '/library/videos/$_item/practice',
      ]);
    });

    test('rejects unknown or inconsistent proposals', () {
      Map<String, Object?> withItem(
        Map<String, Object?> change, [
        int index = 1,
      ]) {
        final raw = _rawPlan();
        final items = [
          for (final item in raw['items']! as List)
            Map<String, Object?>.from(item as Map),
        ];
        items[index] = {...items[index], ...change};
        return {...raw, 'items': items};
      }

      for (final broken in [
        withItem({'kind': 'grade'}),
        withItem({'status': 'done'}),
        withItem({'companion_entry': null}),
        withItem({'library_item_id': null}),
        withItem({'library_item_id': '../../admin'}),
        withItem({'library_item_id': _item}, 0),
        withItem({'minutes': 0}),
        withItem({'reason': ' '}),
        {..._rawPlan(), 'day': 'tomorrow'},
      ]) {
        expect(() => decodeStudyPlan(broken), throwsA(isA<UnknownFailure>()));
      }
    });

    test('names the plan by the local date', () {
      expect(localDay(DateTime(2026, 1, 5, 23, 30)), '2026-01-05');
    });
  });

  group('StudyPlanCard', () {
    testWidgets('shows proposals and opens the chosen screen after recording', (
      tester,
    ) async {
      final repository = _FakePlanRepository();
      await tester.pumpWidget(_app(repository));
      await tester.pumpAndSettle();

      expect(
        find.text('Chào bạn! Hôm nay mình có ba gợi ý nhỏ.'),
        findsOneWidget,
      );
      expect(repository.days, [localDay()]);
      await tester.tap(find.text('Start').at(1));
      await tester.pumpAndSettle();
      expect(repository.accepted, [_id(2)]);
      expect(
        find.text('at /agent?mode=conversation&entry=video&item=$_item'),
        findsOneWidget,
      );
    });

    testWidgets('still opens the activity when recording fails', (
      tester,
    ) async {
      await tester.pumpWidget(_app(_FakePlanRepository(failAccept: true)));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start').first);
      await tester.pumpAndSettle();
      expect(find.text('at /review'), findsOneWidget);
    });

    testWidgets('hides a dismissed proposal', (tester) async {
      final repository = _FakePlanRepository();
      await tester.pumpWidget(_app(repository));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Not today').first);
      await tester.pumpAndSettle();
      expect(repository.dismissed, [_id(1)]);
      expect(find.text('Ôn 4 mục để nhớ lâu hơn.'), findsNothing);
      expect(find.text('Nói về video nhé.'), findsOneWidget);
    });

    testWidgets('degrades to a retry when the plan cannot load', (
      tester,
    ) async {
      await tester.pumpWidget(_app(_FakePlanRepository(fail: true)));
      await tester.pumpAndSettle();
      expect(find.text('Your plan is unavailable right now.'), findsOneWidget);
      expect(find.text('Try again'), findsOneWidget);
    });

    testWidgets('is hidden without a plan repository', (tester) async {
      await tester.pumpWidget(_app(null));
      await tester.pumpAndSettle();
      expect(find.text("Today's plan"), findsNothing);
    });
  });
}
