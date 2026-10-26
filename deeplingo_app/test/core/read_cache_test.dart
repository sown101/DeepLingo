import 'dart:async';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/cache/read_cache.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'api_client_test.dart' show FakeSession;

class _PrincipalSession extends FakeSession {
  String principal = 'learner-a';

  @override
  String? get principalId =>
      current == SessionStatus.authenticated ? principal : null;

  void switchTo(String next) {
    principal = next;
    notifyListeners();
  }
}

void main() {
  test('stores the latest value and shares one in-flight request', () async {
    final cache = ReadCache(_PrincipalSession());
    final gate = Completer<int>();
    var calls = 0;
    Future<int> load() {
      calls++;
      return gate.future;
    }

    final first = cache.fetch('k', load);
    final second = cache.fetch('k', load);
    gate.complete(7);

    expect(await first, 7);
    expect(await second, 7);
    expect(calls, 1);
    expect(cache.peek<int>('k'), 7);
    expect(cache.isStale('k'), isFalse);
  });

  test('a write marks values stale and discards reads started before it', () async {
    final cache = ReadCache(_PrincipalSession());
    await cache.fetch('k', () async => 1);
    final gate = Completer<int>();
    final racing = cache.fetch('k', () => gate.future);
    var notified = 0;
    cache.addListener(() => notified++);

    cache.markAllStale();
    gate.complete(2);
    await racing;

    expect(notified, 1);
    expect(cache.isStale('k'), isTrue);
    expect(cache.peek<int>('k'), 1, reason: 'pre-write read must not refresh');
    await cache.fetch('k', () async => 3);
    expect(cache.peek<int>('k'), 3);
    expect(cache.isStale('k'), isFalse);
  });

  test('a principal change or sign-out drops every cached value', () async {
    final session = _PrincipalSession();
    final cache = ReadCache(session);
    await cache.fetch('k', () async => 1);

    session.switchTo('learner-b');
    expect(cache.peek<int>('k'), isNull);

    await cache.fetch('k', () async => 2);
    await session.signOut();
    expect(cache.peek<int>('k'), isNull);
  });

  test('ApiClient reports writes, including failed ones, but not reads', () async {
    var writes = 0;
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: FakeSession(),
      onWrite: () => writes++,
      httpClient: MockClient(
        (request) async => request.method == 'GET'
            ? http.Response('[]', 200)
            : http.Response('{"detail":"down"}', 503),
      ),
    );

    await client.get('/learner/me/skills');
    expect(writes, 0);
    await expectLater(client.post('/learner/me/library/videos'), throwsA(anything));
    expect(writes, 1);
  });
}
