import '../../../core/errors/app_failure.dart';

enum LearnerSkill {
  listening,
  reading,
  vocabulary,
  grammar,
  speaking,
  pronunciation,
}

class LearnerSkillState {
  const LearnerSkillState({
    required this.languageCode,
    required this.skill,
    required this.score,
    required this.confidence,
    required this.sampleCount,
  });

  final String languageCode;
  final LearnerSkill skill;
  final double score;
  final double confidence;
  final int sampleCount;

  bool get isAssessed => sampleCount > 0;

  factory LearnerSkillState.fromJson(Map<String, Object?> json) {
    final language = json['language_code'];
    final skill = json['skill'];
    final score = json['score'];
    final confidence = json['confidence'];
    final samples = json['sample_count'];
    if (language is! String ||
        language.isEmpty ||
        skill is! String ||
        score is! num ||
        confidence is! num ||
        samples is! int ||
        !score.isFinite ||
        score < 0 ||
        score > 1 ||
        !confidence.isFinite ||
        confidence < 0 ||
        confidence > 1 ||
        samples < 0) {
      throw const FormatException('Invalid learner skill state');
    }
    return LearnerSkillState(
      languageCode: language,
      skill: LearnerSkill.values.byName(skill),
      score: score.toDouble(),
      confidence: confidence.toDouble(),
      sampleCount: samples,
    );
  }
}

abstract interface class ProgressRepository {
  Future<List<LearnerSkillState>> loadSkills();

  /// Last loaded skills for immediate display while [loadSkills] revalidates.
  List<LearnerSkillState>? get cachedSkills;
}

List<LearnerSkillState> decodeSkillStates(Object? response) {
  try {
    if (response is! List) throw const FormatException('Expected skill list');
    return response
        .map(
          (item) => LearnerSkillState.fromJson(
            Map<String, Object?>.from(item as Map),
          ),
        )
        .toList(growable: false);
  } catch (_) {
    throw const UnknownFailure();
  }
}
