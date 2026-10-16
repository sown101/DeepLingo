import 'plan_models.dart';

/// Learners send only their local date and a choice per proposal (ADR-021 G1).
abstract interface class StudyPlanRepository {
  Future<StudyPlan> today(String day);

  Future<PlanItem> accept(String itemId);

  Future<PlanItem> dismiss(String itemId);
}
