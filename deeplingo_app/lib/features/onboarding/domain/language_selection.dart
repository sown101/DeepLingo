class LanguageSelection {
  const LanguageSelection({
    required this.learningLanguageCode,
    required this.supportLanguageCode,
    this.declaredLevel,
  });

  final String learningLanguageCode;
  final String supportLanguageCode;
  final String? declaredLevel;

  Map<String, String> toJson() => {
    'learning_language': learningLanguageCode,
    'support_language': supportLanguageCode,
    'declared_level': ?declaredLevel,
  };
}

class LearnerLanguageProfile {
  const LearnerLanguageProfile({
    required this.learningLanguageCode,
    required this.supportLanguageCode,
    required this.isComplete,
    this.declaredLevel,
  });

  const LearnerLanguageProfile.incomplete()
    : learningLanguageCode = null,
      supportLanguageCode = null,
      declaredLevel = null,
      isComplete = false;

  final String? learningLanguageCode;
  final String? supportLanguageCode;
  final bool isComplete;
  final String? declaredLevel;

  factory LearnerLanguageProfile.fromJson(Map<String, Object?> json) =>
      LearnerLanguageProfile(
        learningLanguageCode: json['learning_language'] as String?,
        supportLanguageCode: json['support_language'] as String?,
        isComplete: json['is_complete'] == true,
        declaredLevel: json['declared_level'] as String?,
      );
}

class SupportedLanguage {
  const SupportedLanguage({
    required this.code,
    required this.name,
    required this.nativeName,
    required this.script,
    this.isActive = true,
  });

  final String code;
  final String name;
  final String nativeName;
  final String script;
  final bool isActive;

  factory SupportedLanguage.fromJson(Map<String, Object?> json) =>
      SupportedLanguage(
        code: json['code']! as String,
        name: json['name_en']! as String,
        nativeName: json['name_native']! as String,
        script: json['script']! as String,
        isActive: json['is_active'] != false,
      );
}
