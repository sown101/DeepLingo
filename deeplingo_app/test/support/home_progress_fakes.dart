import 'dart:async';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/plan/domain/plan_models.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';

const homeGreeting = 'Chào bạn! Mình có vài gợi ý cho hôm nay.';
const progressVideoId = '11111111-1111-1111-1111-111111111111';

String progressIdentity(int value) =>
    '00000000-0000-0000-0000-${value.toString().padLeft(12, '0')}';

PlanItem homeSuggestion(
  int id, {
  PlanItemKind kind = PlanItemKind.review,
  String reason = 'Review a few due words.',
  int? count,
  String? title,
}) => PlanItem(
  id: progressIdentity(id),
  kind: kind,
  status: PlanItemStatus.open,
  minutes: 3,
  reason: reason,
  itemCount: count,
  libraryItemId: kind == PlanItemKind.videoPractice ? progressVideoId : null,
  videoTitle: kind == PlanItemKind.videoPractice
      ? title ?? "A short video"
      : null,
);

class HomeTestPlan implements StudyPlanRepository {
  HomeTestPlan({List<PlanItem>? items})
    : items = items ?? [homeSuggestion(1, kind: PlanItemKind.videoPractice)];

  List<PlanItem> items;
  String intro = homeGreeting;
  final days = <String>[];
  final accepted = <String>[];
  final dismissed = <String>[];
  bool failOnce = false;
  Completer<StudyPlan>? pending;

  StudyPlan planFor(String day) => StudyPlan(
    planId: progressIdentity(100),
    day: day,
    languageCode: 'en',
    intro: intro,
    items: items,
  );

  @override
  Future<StudyPlan> today(String day) async {
    days.add(day);
    if (failOnce) {
      failOnce = false;
      throw const NetworkFailure();
    }
    if (pending case final wait?) return wait.future;
    return planFor(day);
  }

  @override
  Future<PlanItem> accept(String itemId) async {
    accepted.add(itemId);
    return items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.accepted);
  }

  @override
  Future<PlanItem> dismiss(String itemId) async {
    dismissed.add(itemId);
    return items
        .firstWhere((item) => item.id == itemId)
        .withStatus(PlanItemStatus.dismissed);
  }
}

class HomeTestCalendar extends Fake implements LearnerStatsRepository {
  Completer<ActivityCalendar>? pending;

  @override
  Future<ActivityCalendar> loadActivityCalendar({int days = 84}) async =>
      pending == null
      ? const ActivityCalendar(days: [], activeDays: 4, currentStreakDays: 4)
      : pending!.future;
}

class HomeTestWords extends Fake implements WordsRepository {
  HomeTestWords([this.due = 0]);
  final int due;
  final languages = <String?>[];

  @override
  Future<List<MyWord>> list({String? languageCode}) async {
    languages.add(languageCode);
    return List.generate(
      due,
      (i) => MyWord(
        conceptId: progressIdentity(i + 1),
        languageCode: 'en',
        text: 'word $i',
        kind: 'word',
        list: WordList.saved,
        saved: true,
        nextReviewAt: DateTime.now(),
      ),
    );
  }
}
