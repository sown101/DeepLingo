import '../../../core/api/api_client.dart';
import '../domain/plan_models.dart';
import '../domain/plan_repository.dart';

class ApiStudyPlanRepository implements StudyPlanRepository {
  const ApiStudyPlanRepository(this.api);
  final ApiClient api;

  @override
  Future<StudyPlan> today(String day) async =>
      decodeStudyPlan(await api.get('/learner/me/plan', query: {'day': day}));

  @override
  Future<PlanItem> accept(String itemId) async => decodePlanItem(
    await api.post(
      '/learner/me/plan/items/${Uri.encodeComponent(itemId)}/accept',
    ),
  );

  @override
  Future<PlanItem> dismiss(String itemId) async => decodePlanItem(
    await api.post(
      '/learner/me/plan/items/${Uri.encodeComponent(itemId)}/dismiss',
    ),
  );
}
