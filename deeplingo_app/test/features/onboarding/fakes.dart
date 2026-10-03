import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';

const testLanguages = [
  SupportedLanguage(
    code: 'ja',
    name: 'Japanese',
    nativeName: '日本語',
    script: 'Japanese',
  ),
  SupportedLanguage(
    code: 'vi',
    name: 'Vietnamese',
    nativeName: 'Tiếng Việt',
    script: 'Latin',
  ),
  SupportedLanguage(
    code: 'en',
    name: 'English',
    nativeName: 'English',
    script: 'Latin',
  ),
];

class FakeOnboardingRepository implements OnboardingRepository {
  LearnerLanguageProfile profile = const LearnerLanguageProfile.incomplete();
  List<SupportedLanguage> languages = testLanguages;
  AppFailure? loadFailure;
  AppFailure? saveFailure;
  int loadProfileCalls = 0;
  int loadLanguagesCalls = 0;
  int saveCalls = 0;
  LanguageSelection? savedSelection;

  @override
  Future<LearnerLanguageProfile> loadProfile() async {
    loadProfileCalls++;
    if (loadFailure case final failure?) throw failure;
    return profile;
  }

  @override
  Future<List<SupportedLanguage>> loadSupportedLanguages() async {
    loadLanguagesCalls++;
    if (loadFailure case final failure?) throw failure;
    return languages;
  }

  @override
  Future<LearnerLanguageProfile> saveProfile(
    LanguageSelection selection,
  ) async {
    saveCalls++;
    savedSelection = selection;
    if (saveFailure case final failure?) throw failure;
    profile = LearnerLanguageProfile(
      learningLanguageCode: selection.learningLanguageCode,
      supportLanguageCode: selection.supportLanguageCode,
      isComplete: true,
    );
    return profile;
  }
}
