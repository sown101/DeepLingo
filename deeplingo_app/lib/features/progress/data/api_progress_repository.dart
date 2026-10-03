import '../../../core/api/api_client.dart';
import '../domain/learner_skill.dart';

class ApiProgressRepository implements ProgressRepository {
  const ApiProgressRepository(this._api);

  final ApiClient _api;

  @override
  Future<List<LearnerSkillState>> loadSkills() async =>
      decodeSkillStates(await _api.get('/learner/me/skills'));
}
