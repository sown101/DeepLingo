import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/language_selection.dart';
import '../domain/onboarding_repository.dart';

class ApiOnboardingRepository implements OnboardingRepository {
  const ApiOnboardingRepository(this._api);

  final ApiClient _api;

  @override
  Future<LearnerLanguageProfile> loadProfile() async {
    final response = await _api.get('/learner/me/language-profile');
    return _profile(response);
  }

  @override
  Future<List<SupportedLanguage>> loadSupportedLanguages() async {
    final response = await _api.get('/languages');
    if (response is! List<Object?>) {
      throw const UnknownFailure(detail: 'Invalid languages response');
    }
    try {
      return response
          .map((item) => SupportedLanguage.fromJson(_object(item)))
          .toList(growable: false);
    } on AppFailure {
      rethrow;
    } catch (_) {
      throw const UnknownFailure(detail: 'Invalid languages response');
    }
  }

  @override
  Future<LearnerLanguageProfile> saveProfile(
    LanguageSelection selection,
  ) async {
    final principal = _api.session.principalId;
    await _api.post(
      '/learner/me/initialize',
      body: {
        'language_codes': [selection.learningLanguageCode],
        'create_profile': true,
      },
    );
    if (_api.session.principalId != principal) {
      throw const UnauthorizedFailure();
    }
    final response = await _api.put(
      '/learner/me/language-profile',
      body: selection.toJson(),
    );
    return _profile(response);
  }

  LearnerLanguageProfile _profile(Object? response) {
    try {
      return LearnerLanguageProfile.fromJson(_object(response));
    } on AppFailure {
      rethrow;
    } catch (_) {
      throw const UnknownFailure(detail: 'Invalid language profile response');
    }
  }

  Map<String, Object?> _object(Object? response) {
    if (response is Map<String, Object?>) return response;
    throw const UnknownFailure(detail: 'Invalid language profile response');
  }
}
