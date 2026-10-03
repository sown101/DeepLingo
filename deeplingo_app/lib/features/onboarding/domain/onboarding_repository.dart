import 'language_selection.dart';

abstract interface class OnboardingRepository {
  Future<LearnerLanguageProfile> loadProfile();
  Future<List<SupportedLanguage>> loadSupportedLanguages();
  Future<LearnerLanguageProfile> saveProfile(LanguageSelection selection);
}
