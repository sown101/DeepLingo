import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/onboarding/data/api_onboarding_repository.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class ProfileSession extends SessionManager {
  String? token = 'jwt-token';
  SessionStatus current = SessionStatus.authenticated;
  int invalidations = 0;

  @override
  String? get accessToken => token;
  @override
  SessionStatus get status => current;
  @override
  Future<void> invalidate() async {
    invalidations++;
    token = null;
    current = SessionStatus.unauthenticated;
    notifyListeners();
  }

  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> restore() async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<void> signOut() async => invalidate();
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

ApiOnboardingRepository repositoryFor(
  ProfileSession session,
  Future<http.Response> Function(http.Request) handler,
) => ApiOnboardingRepository(
  ApiClient(
    baseUrl: 'https://api.example/api/v1/v3',
    session: session,
    httpClient: MockClient(handler),
  ),
);

void main() {
  test('loads a complete language profile', () async {
    final repository = repositoryFor(
      ProfileSession(),
      (request) async => http.Response(
        jsonEncode({
          'learning_language': 'ja',
          'support_language': 'vi',
          'is_complete': true,
        }),
        200,
      ),
    );

    final profile = await repository.loadProfile();

    expect(profile.learningLanguageCode, 'ja');
    expect(profile.supportLanguageCode, 'vi');
    expect(profile.isComplete, isTrue);
  });

  test('loads an incomplete existing profile', () async {
    final repository = repositoryFor(
      ProfileSession(),
      (request) async => http.Response(
        jsonEncode({
          'learning_language': 'ja',
          'support_language': null,
          'is_complete': false,
        }),
        200,
      ),
    );

    final profile = await repository.loadProfile();

    expect(profile.learningLanguageCode, 'ja');
    expect(profile.supportLanguageCode, isNull);
    expect(profile.isComplete, isFalse);
  });

  test('loads canonical supported languages from the backend', () async {
    final repository = repositoryFor(
      ProfileSession(),
      (request) async => http.Response.bytes(
        utf8.encode(
          jsonEncode([
            {
              'code': 'ja',
              'name_en': 'Japanese',
              'name_native': '日本語',
              'script': 'Japanese',
            },
          ]),
        ),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      ),
    );

    final languages = await repository.loadSupportedLanguages();

    expect(languages.single.code, 'ja');
    expect(languages.single.nativeName, '日本語');
  });

  test('initializes the authenticated learner before saving language codes', () async {
    var requestCount = 0;
    final repository = repositoryFor(ProfileSession(), (request) async {
      requestCount++;
      if (requestCount == 1) {
        expect(request.method, 'POST');
        expect(request.url.path, '/api/v1/v3/learner/me/initialize');
        expect(jsonDecode(request.body), {
          'language_codes': ['ja'],
          'create_profile': true,
        });
        expect(request.headers['Authorization'], 'Bearer jwt-token');
        return http.Response('{}', 200);
      }
      expect(request.method, 'PUT');
      expect(request.url.path, '/api/v1/v3/learner/me/language-profile');
      expect(jsonDecode(request.body), {
        'learning_language': 'ja',
        'support_language': 'vi',
      });
      expect(request.headers['Authorization'], 'Bearer jwt-token');
      return http.Response(
        jsonEncode({
          'learning_language': 'ja',
          'support_language': 'vi',
          'is_complete': true,
        }),
        200,
      );
    });

    final profile = await repository.saveProfile(
      const LanguageSelection(
        learningLanguageCode: 'ja',
        supportLanguageCode: 'vi',
      ),
    );

    expect(profile.isComplete, isTrue);
    expect(requestCount, 2);
  });

  test('maps backend validation failure', () async {
    final repository = repositoryFor(
      ProfileSession(),
      (request) async => http.Response('{"detail":"unsupported"}', 422),
    );

    await expectLater(
      repository.saveProfile(
        const LanguageSelection(
          learningLanguageCode: 'xx',
          supportLanguageCode: 'vi',
        ),
      ),
      throwsA(isA<ValidationFailure>()),
    );
  });

  test('maps network failure without clearing the session', () async {
    final session = ProfileSession();
    final repository = repositoryFor(
      session,
      (request) async => throw http.ClientException('offline'),
    );

    await expectLater(repository.loadProfile(), throwsA(isA<NetworkFailure>()));
    expect(session.invalidations, 0);
  });

  test('401 uses the centralized session invalidation policy', () async {
    final session = ProfileSession();
    final repository = repositoryFor(
      session,
      (request) async => http.Response('{"detail":"expired"}', 401),
    );

    await expectLater(
      repository.loadProfile(),
      throwsA(isA<UnauthorizedFailure>()),
    );
    expect(session.invalidations, 1);
  });
}
