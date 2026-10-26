import '../../../core/api/api_client.dart';
import '../../../core/cache/read_cache.dart';
import '../domain/learner_skill.dart';

class ApiProgressRepository implements ProgressRepository {
  const ApiProgressRepository(this._api, {this._cache});

  static const _skillsKey = 'progress.skills';

  final ApiClient _api;
  final ReadCache? _cache;

  @override
  Future<List<LearnerSkillState>> loadSkills() {
    Future<List<LearnerSkillState>> load() async =>
        decodeSkillStates(await _api.get('/learner/me/skills'));
    return _cache?.fetch(_skillsKey, load) ?? load();
  }

  @override
  List<LearnerSkillState>? get cachedSkills =>
      _cache?.peek<List<LearnerSkillState>>(_skillsKey);
}
