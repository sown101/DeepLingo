import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/progress/data/api_progress_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_skill.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Session extends SessionManager {
  @override
  String? get accessToken => 'jwt';
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> invalidate() async {}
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
  Future<void> signOut() async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

void main() {
  test('Progress reads only the authenticated learner skills route', () async {
    final requests = <http.Request>[];
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: _Session(),
      httpClient: MockClient((request) async {
        requests.add(request);
        return http.Response(
          jsonEncode([
            {
              'user_id': 'server-owned',
              'language_code': 'ja',
              'skill': 'listening',
              'score': 0.6,
              'confidence': 0.5,
              'sample_count': 2,
            },
          ]),
          200,
        );
      }),
    );
    final skills = await ApiProgressRepository(client).loadSkills();
    expect(skills.single.skill, LearnerSkill.listening);
    expect(requests.single.method, 'GET');
    expect(requests.single.url.path, '/api/v1/v3/learner/me/skills');
    expect(requests.single.body, isEmpty);
    expect(requests.single.url.query, isEmpty);
    expect(requests.single.headers['Authorization'], 'Bearer jwt');
    client.close();
  });
}
