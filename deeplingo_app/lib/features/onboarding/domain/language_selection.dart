class LanguageSelection {
  const LanguageSelection({
    required this.learningLanguageCode,
    required this.supportLanguageCode,
  });

  final String learningLanguageCode;
  final String supportLanguageCode;

  Map<String, String> toJson() => {
    'learning_language': learningLanguageCode,
    'support_language': supportLanguageCode,
  };
}

class LearnerLanguageProfile {
  const LearnerLanguageProfile({
    required this.learningLanguageCode,
    required this.supportLanguageCode,
    required this.isComplete,
  });

  const LearnerLanguageProfile.incomplete()
    : learningLanguageCode = null,
      supportLanguageCode = null,
      isComplete = false;

  final String? learningLanguageCode;
  final String? supportLanguageCode;
  final bool isComplete;

  factory LearnerLanguageProfile.fromJson(Map<String, Object?> json) =>
      LearnerLanguageProfile(
        learningLanguageCode: json['learning_language'] as String?,
        supportLanguageCode: json['support_language'] as String?,
        isComplete: json['is_complete'] == true,
      );
}

class SupportedLanguage {
  const SupportedLanguage({
    required this.code,
    required this.name,
    required this.nativeName,
    required this.script,
  });

  final String code;
  final String name;
  final String nativeName;
  final String script;

  factory SupportedLanguage.fromJson(Map<String, Object?> json) =>
      SupportedLanguage(
        code: json['code']! as String,
        name: json['name_en']! as String,
        nativeName: json['name_native']! as String,
        script: json['script']! as String,
      );
}
