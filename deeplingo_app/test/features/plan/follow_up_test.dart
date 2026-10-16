import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/plan/presentation/follow_up_list.dart';

import '../companion/companion_test.dart' show turnJson;

const _item = '11111111-1111-1111-1111-111111111111';
const _review = {
  'id': '00000000-0000-0000-0000-000000000001',
  'kind': 'review',
  'status': 'open',
  'minutes': 2,
  'reason': 'Sau cuộc trò chuyện, ôn 3 mục đã đến hạn.',
  'item_count': 3,
  'library_item_id': null,
  'video_title': null,
  'companion_entry': null,
};
const _practice = {
  'id': '00000000-0000-0000-0000-000000000002',
  'kind': 'video_practice',
  'status': 'open',
  'minutes': 5,
  'reason': 'Luyện tiếp các từ của video vừa nói chuyện.',
  'item_count': null,
  'library_item_id': _item,
  'video_title': 'Neil',
  'companion_entry': null,
};

class _Plans implements StudyPlanRepository {
  final accepted = <String>[];
  final dismissed = <String>[];

  @override
  Future<StudyPlan> today(String day) => throw UnimplementedError();

  @override
  Future<PlanItem> accept(String itemId) async {
    accepted.add(itemId);
    return decodePlanItem(itemId == _review['id'] ? _review : _practice);
  }

  @override
  Future<PlanItem> dismiss(String itemId) async {
    dismissed.add(itemId);
    return decodePlanItem(itemId == _review['id'] ? _review : _practice);
  }
}

Widget _app(_Plans plans, List<PlanItem> items) =>
    Provider<StudyPlanRepository>.value(
      value: plans,
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: GoRouter(
          initialLocation: '/companion',
          routes: [
            GoRoute(
              path: '/companion',
              builder: (context, state) =>
                  Scaffold(body: FollowUpList(items: items)),
            ),
            GoRoute(
              path: '/:rest(.*)',
              builder: (context, state) =>
                  Scaffold(body: Text('at ${state.uri}')),
            ),
          ],
        ),
      ),
    );

void main() {
  test(
    'a finished turn decodes follow-ups with the plan item rules (ADR-021 G4)',
    () {
      final finished = turnJson(ticket: null, finished: true, next: 'close');
      expect(decodeCompanionTurn(finished).followUps, isEmpty);
      final turn = decodeCompanionTurn({
        ...finished,
        'follow_ups': [_review, _practice],
      });
      expect(turn.followUps.map((item) => item.kind), [
        PlanItemKind.review,
        PlanItemKind.videoPractice,
      ]);
      expect(
        () => decodeCompanionTurn({
          ...finished,
          'follow_ups': [
            {..._practice, 'library_item_id': null},
          ],
        }),
        throwsA(isA<UnknownFailure>()),
      );
    },
  );

  testWidgets('follow-ups record the choice and open the activity', (
    tester,
  ) async {
    final plans = _Plans();
    final items = [decodePlanItem(_review), decodePlanItem(_practice)];
    await tester.pumpWidget(_app(plans, items));
    await tester.pumpAndSettle();
    expect(find.text('Gợi ý tiếp theo'), findsOneWidget);
    await tester.tap(find.text('Start').at(1));
    await tester.pumpAndSettle();
    expect(plans.accepted, [_practice['id']]);
    expect(find.text('at /library/videos/$_item/practice'), findsOneWidget);
  });

  testWidgets('a dismissed follow-up disappears', (tester) async {
    final plans = _Plans();
    final items = [decodePlanItem(_review), decodePlanItem(_practice)];
    await tester.pumpWidget(_app(plans, items));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Not today').first);
    await tester.pumpAndSettle();
    expect(plans.dismissed, [_review['id']]);
    expect(find.text(_review['reason']! as String), findsNothing);
    expect(find.text(_practice['reason']! as String), findsOneWidget);
  });
}
