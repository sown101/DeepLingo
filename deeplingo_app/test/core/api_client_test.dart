import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';

class FakeSession extends SessionManager {
  FakeSession({
    this.token = 'jwt-token',
    this.current = SessionStatus.authenticated,
  });
  String? token;
  SessionStatus current;
  int invalidationCalls = 0;
  @override
  String? get accessToken => token;
  @override
  SessionStatus get status => current;
  @override
  Future<void> restore() async {
    current = token == null
        ? SessionStatus.unauthenticated
        : SessionStatus.authenticated;
    notifyListeners();
  }

  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> signOut() async {
    token = null;
    current = SessionStatus.unauthenticated;
    notifyListeners();
  }

  @override
  Future<void> invalidate() async {
    invalidationCalls++;
    token = null;
    current = SessionStatus.unauthenticated;
    notifyListeners();
  }
}

void main() {
  test(
    'injects current session JWT and decodes a learner-facing response',
    () async {
      final session = FakeSession();
      var calls = 0;
      final client = ApiClient(
        baseUrl: 'https://api.example/api/v1/v3',
        session: session,
        httpClient: MockClient((request) async {
          expect(request.url.path, '/api/v1/v3/learner/me');
          expect(
            request.headers['Authorization'],
            calls++ == 0 ? 'Bearer jwt-token' : 'Bearer refreshed-token',
          );
          return http.Response(jsonEncode({'id': 'user-1'}), 200);
        }),
      );
      expect(await client.get('/learner/me'), {'id': 'user-1'});
      session.token = 'refreshed-token';
      expect(await client.get('/learner/me'), {'id': 'user-1'});
      client.close();
    },
  );

  test('refuses requests without a restored authenticated session', () async {
    final session = FakeSession(token: null, current: SessionStatus.restoring);
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: session,
      httpClient: MockClient(
        (request) async => throw StateError('Should not call network'),
      ),
    );
    await expectLater(
      client.get('/learner/me'),
      throwsA(isA<UnauthorizedFailure>()),
    );
    await session.restore();
    expect(session.status, SessionStatus.unauthenticated);
  });

  test('maps HTTP errors without leaking details into user messages', () async {
    for (final status in [401, 422, 503]) {
      final session = FakeSession();
      final client = ApiClient(
        baseUrl: 'https://api.example/api/v1/v3',
        session: session,
        httpClient: MockClient(
          (request) async =>
              http.Response(jsonEncode({'detail': 'internal-secret'}), status),
        ),
      );
      try {
        await client.get('/learner/me');
        fail('Expected failure');
      } on AppFailure catch (failure) {
        expect(failure.message, isNot(contains('internal-secret')));
        expect(
          failure,
          status == 401
              ? isA<UnauthorizedFailure>()
              : status == 422
              ? isA<ValidationFailure>()
              : isA<ServerFailure>(),
        );
        expect(session.invalidationCalls, status == 401 ? 1 : 0);
      }
      client.close();
    }
  });

  test('serializes learner attempt input without authority fields', () async {
    final session = FakeSession();
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: session,
      httpClient: MockClient((request) async {
        expect(request.method, 'POST');
        expect(jsonDecode(request.body), {
          'raw_response': {'text': 'learner text'},
        });
        return http.Response(jsonEncode({'status': 'submitted'}), 200);
      }),
    );
    await client.post(
      '/learner/me/session-activities/activity-id/attempts',
      body: {
        'raw_response': {'text': 'learner text'},
      },
    );
    client.close();
  });

  group('expired access tokens', () {
    test('a token about to expire is refreshed before the request', () async {
      final session = RefreshingSession(freshToken: 'renewed-token');
      final client = ApiClient(
        baseUrl: 'https://api.example/api/v1/v3',
        session: session,
        httpClient: MockClient((request) async {
          expect(request.headers['Authorization'], 'Bearer renewed-token');
          return http.Response('{}', 200);
        }),
      );
      await client.get('/learner/me');
      expect(session.invalidationCalls, 0);
      client.close();
    });

    test(
      'a 401 renews the session once, retries and keeps the learner signed in',
      () async {
        final session = RefreshingSession(
          renewedAfterRejection: 'second-token',
        );
        final seen = <String?>[];
        final client = ApiClient(
          baseUrl: 'https://api.example/api/v1/v3',
          session: session,
          httpClient: MockClient((request) async {
            seen.add(request.headers['Authorization']);
            return seen.length == 1
                ? http.Response('{"detail":"expired"}', 401)
                : http.Response('{"ok":true}', 200);
          }),
        );
        expect(await client.post('/learner/me/initialize'), {'ok': true});
        expect(seen, ['Bearer jwt-token', 'Bearer second-token']);
        expect(session.invalidationCalls, 0);
        expect(session.status, SessionStatus.authenticated);
        client.close();
      },
    );

    test('a failed renewal or a second 401 signs the learner out', () async {
      for (final renewed in [null, 'second-token']) {
        final session = RefreshingSession(renewedAfterRejection: renewed);
        var calls = 0;
        final client = ApiClient(
          baseUrl: 'https://api.example/api/v1/v3',
          session: session,
          httpClient: MockClient((request) async {
            calls++;
            return http.Response('{}', 401);
          }),
        );
        await expectLater(
          client.get('/learner/me'),
          throwsA(isA<UnauthorizedFailure>()),
        );
        expect(calls, renewed == null ? 1 : 2);
        expect(session.invalidationCalls, 1);
        client.close();
      }
    });
  });
}

class RefreshingSession extends FakeSession {
  RefreshingSession({this.freshToken, this.renewedAfterRejection});
  final String? freshToken;
  final String? renewedAfterRejection;

  @override
  Future<String?> freshAccessToken() async {
    if (freshToken != null) token = freshToken;
    return token;
  }

  @override
  Future<bool> refreshAfterRejection() async {
    if (renewedAfterRejection == null) return false;
    token = renewedAfterRejection;
    return true;
  }
}
