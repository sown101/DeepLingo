import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';
import 'package:deeplingo_app/features/shared/activity/data/api_activity_attempt_repository.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Session extends SessionManager {
  String? owner = 'A';
  SessionStatus phase = SessionStatus.authenticated;
  @override
  String? get principalId => owner;
  @override
  String? get accessToken => owner == null ? null : 'synthetic.jwt';
  @override
  SessionStatus get status => phase;
  void change(
    String? value, [
    SessionStatus status = SessionStatus.authenticated,
  ]) {
    owner = value;
    phase = status;
    notifyListeners();
  }

  @override
  Future<void> restore() async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<void> signOut() async => change(null, SessionStatus.unauthenticated);
  @override
  Future<void> invalidate() => signOut();
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

class _FileStorage implements PendingAttemptStorage {
  _FileStorage(this.file);
  final File file;
  @override
  Future<String?> read() async =>
      await file.exists() ? file.readAsString() : null;
  @override
  Future<void> write(String value) async {
    await file.writeAsString(value, flush: true);
  }

  @override
  Future<void> clear() async {
    if (await file.exists()) await file.delete();
  }
}

class _DeniedStorage extends MemoryPendingAttemptStorage {
  @override
  Future<void> write(String value) async =>
      throw const FileSystemException('storage denied');
}

final _execution = {
  'status': 'ready',
  'activity': {
    'session_activity_id': 'activity',
    'activity_type': 'cloze',
    'language_code': 'en',
    'execution': {'cloze_text': 'I ____ it.'},
  },
};
final _feedback = {'outcome': 'correct', 'correct': true, 'score': 1.0};
http.Response _json(Object data) => http.Response(
  jsonEncode(data),
  200,
  headers: {'Content-Type': 'application/json'},
);
ApiActivityAttemptRepository _repo(
  _Session session,
  PendingAttemptStorage storage,
  Future<http.Response> Function(http.Request) handler, {
  String context = 'practice:item',
}) {
  final r = ApiActivityAttemptRepository(
    ApiClient(
      baseUrl: 'https://fixture.invalid/api/v1/v3',
      session: session,
      httpClient: MockClient(handler),
    ),
    pending: PendingAttemptStore(session: session, storage: storage),
  );
  r.setContext(context, 'session');
  return r;
}

void main() {
  test('physical file storage survives store reconstruction; preserves exact response/UUID', () async {
    final dir = await Directory.systemTemp.createTemp('deeplingo-6b1c-test-');
    addTearDown(
      () => dir.delete(recursive: true),
    ); // Explicit test-owned temporary directory only.
    final s = _Session(), file = File('${dir.path}/pending.json');
    final first = PendingAttemptStore(session: s, storage: _FileStorage(file));
    final p = await first.prepare(
      'review',
      'session',
      'activity',
      const TextActivityAnswer('  Exact Á!  '),
    );
    first.dispose();
    final restarted = PendingAttemptStore(
      session: s,
      storage: _FileStorage(file),
    );
    addTearDown(restarted.dispose);
    final restored = await restarted.read('review');
    expect(restored!.submissionId, p.submissionId);
    expect(restored.answer.toJson(), {'text': '  Exact Á!  '});
    expect(
      jsonDecode(await file.readAsString())['records']['review'].keys.toSet(),
      {'activity_id', 'session_id', 'submission_id', 'raw_response'},
    );
  });
  test(
    'initial same-principal auth restoration retains pending state',
    () async {
      final storage = MemoryPendingAttemptStorage(), s = _Session();
      final first = PendingAttemptStore(session: s, storage: storage);
      final p = await first.prepare(
        'review',
        'session',
        'activity',
        const McqActivityAnswer(2),
      );
      first.dispose();
      s.change(null, SessionStatus.restoring);
      final restarted = PendingAttemptStore(session: s, storage: storage);
      addTearDown(restarted.dispose);
      s.change('A');
      expect((await restarted.read('review'))!.submissionId, p.submissionId);
    },
  );
  test(
    'logout/B cannot resume A and same principal refresh preserves it',
    () async {
      final s = _Session(),
          storage = MemoryPendingAttemptStorage(),
          store = PendingAttemptStore(
            session: _Session(),
            storage: MemoryPendingAttemptStorage(),
          );
      store.dispose();
      final pending = PendingAttemptStore(session: s, storage: storage);
      addTearDown(pending.dispose);
      final p = await pending.prepare(
        'review',
        'session',
        'activity',
        const TextActivityAnswer('private'),
      );
      s.change('A');
      expect((await pending.read('review'))!.submissionId, p.submissionId);
      await s.signOut();
      s.change('B');
      expect(await pending.read('review'), isNull);
      expect(storage.value, isNull);
    },
  );
  test(
    'queued A operation cannot acquire B principal after auth transition',
    () async {
      final s = _Session(),
          storage = MemoryPendingAttemptStorage(),
          store = PendingAttemptStore(
            session: _Session(),
            storage: MemoryPendingAttemptStorage(),
          );
      store.dispose();
      final pending = PendingAttemptStore(session: s, storage: storage);
      addTearDown(pending.dispose);
      final operation = pending.prepare(
        'review',
        'session',
        'activity',
        const TextActivityAnswer('A private'),
      );
      s.change('B');
      await expectLater(operation, throwsA(isA<UnauthorizedFailure>()));
      expect(await pending.read('review'), isNull);
    },
  );
  test('different answer conflicts locally; deliberate new key only after completion', () async {
    final store = PendingAttemptStore(
      session: _Session(),
      storage: MemoryPendingAttemptStorage(),
    );
    addTearDown(store.dispose);
    final p = await store.prepare(
      'review',
      'session',
      'activity',
      const TextActivityAnswer('first'),
    );
    expect(
      (await store.prepare(
        'review',
        'session',
        'activity',
        const TextActivityAnswer('first'),
      )).submissionId,
      p.submissionId,
    );
    await expectLater(
      store.prepare(
        'review',
        'session',
        'activity',
        const TextActivityAnswer('changed'),
      ),
      throwsA(isA<SubmissionConflictFailure>()),
    );
    await store.discard('review', p.submissionId);
    expect(
      (await store.prepare(
        'review',
        'session',
        'activity',
        const TextActivityAnswer('changed'),
      )).submissionId,
      isNot(p.submissionId),
    );
  });
  for (final context in ['practice:item', 'review']) {
    test(
      '$context persists before POST and recovers simulated receipt loss with identical UUID',
      () async {
        final s = _Session(),
            storage = MemoryPendingAttemptStorage(),
            bodies = <Object>[];
        Future<http.Response> handler(http.Request request) async {
          if (request.url.path.endsWith('/execute')) return _json(_execution);
          final body = jsonDecode(request.body);
          bodies.add(body);
          expect(
            jsonDecode(storage.value!)['records'][context]['submission_id'],
            body['submission_id'],
          );
          expect((body as Map).keys.toSet(), {'raw_response', 'submission_id'});
          if (bodies.length == 1) {
            throw http.ClientException('simulated fake commit/receipt loss');
          }
          return _json(_feedback);
        }

        await expectLater(
          _repo(
            s,
            storage,
            handler,
            context: context,
          ).submitAttempt('activity', const TextActivityAnswer('original')),
          throwsA(isA<NetworkFailure>()),
        );
        final restarted = _repo(s, storage, handler, context: context),
            restored = await restarted.recoverPending();
        expect(restored!.sessionId, 'session');
        expect(bodies[1], bodies[0]);
        expect(
          (await restarted.assessAttempt(restored.receipt.attemptId)).correct,
          isTrue,
        );
        expect(storage.value, isNull);
      },
    );
  }
  test('a restart before the learner saw the feedback resends the same submission id', () async {
    final s = _Session(), storage = MemoryPendingAttemptStorage();
    final ids = <Object?>[];
    Future<http.Response> handler(http.Request request) async {
      if (request.url.path.endsWith('/execute')) return _json(_execution);
      ids.add((jsonDecode(request.body) as Map)['submission_id']);
      return _json(_feedback);
    }

    // The answer was graded, but the app ended before `assessAttempt` ran.
    await _repo(
      s,
      storage,
      handler,
    ).submitAttempt('activity', const TextActivityAnswer('answer'));
    expect(storage.value, isNotNull);
    final restarted = _repo(s, storage, handler);
    final restored = (await restarted.recoverPending())!;
    await restarted.assessAttempt(restored.receipt.attemptId);
    expect(ids, hasLength(2));
    expect(ids.first, ids.last);
    expect(storage.value, isNull);
  });
  test('a record written by the two-step answer still loads and is resent as it was', () async {
    final s = _Session(), storage = MemoryPendingAttemptStorage();
    final first = PendingAttemptStore(session: s, storage: storage);
    addTearDown(first.dispose);
    final saved = await first.prepare(
      'review',
      'session',
      'activity',
      const TextActivityAnswer('kept'),
    );
    final file = jsonDecode(storage.value!) as Map<String, dynamic>;
    (file['records']['review'] as Map)['attempt_id'] = 'attempt-from-before';
    await storage.write(jsonEncode(file));

    final reopened = PendingAttemptStore(session: s, storage: storage);
    addTearDown(reopened.dispose);
    final again = await reopened.prepare(
      'review',
      'session',
      'activity',
      const TextActivityAnswer('kept'),
    );
    expect(again.submissionId, saved.submissionId);
  });
  test('storage failure sends no POST', () async {
    var calls = 0;
    final r = _repo(_Session(), _DeniedStorage(), (request) async {
      calls++;
      return _json(_feedback);
    });
    await expectLater(
      r.submitAttempt('activity', const TextActivityAnswer('answer')),
      throwsA(isA<FileSystemException>()),
    );
    expect(calls, 0);
  });
  test(
    'late A response cannot store receipt or invalidate B session',
    () async {
      final s = _Session(),
          storage = MemoryPendingAttemptStorage(),
          response = Completer<http.Response>(),
          sent = Completer<void>();
      final r = _repo(s, storage, (request) async {
        sent.complete();
        return response.future;
      });
      final attempt = r.submitAttempt(
        'activity',
        const TextActivityAnswer('A private'),
      );
      await sent.future;
      s.change('B');
      response.complete(_json(_feedback));
      await expectLater(attempt, throwsA(isA<UnauthorizedFailure>()));
      final b = PendingAttemptStore(session: s, storage: storage);
      addTearDown(b.dispose);
      expect(await b.read('practice:item'), isNull);
      expect(s.principalId, 'B');
    },
  );
  test('409 retains original pending record and forbids replacement', () async {
    final storage = MemoryPendingAttemptStorage();
    final r = _repo(
      _Session(),
      storage,
      (request) async => http.Response('{"detail":"submission_conflict"}', 409),
    );
    await expectLater(
      r.submitAttempt('activity', const TextActivityAnswer('original')),
      throwsA(isA<SubmissionConflictFailure>()),
    );
    expect(
      jsonDecode(storage.value!)['records']['practice:item']['raw_response'],
      {'text': 'original'},
    );
  });
  test('persisted authority/malformed records fail closed', () async {
    final storage = MemoryPendingAttemptStorage()
      ..value = jsonEncode({
        'principal_id': 'A',
        'records': {
          'review': {
            'activity_id': 'a',
            'session_id': 's',
            'submission_id': 'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa',
            'raw_response': {'text': 'x'},
            'score': 1,
          },
        },
      });
    final store = PendingAttemptStore(session: _Session(), storage: storage);
    addTearDown(store.dispose);
    await expectLater(store.read('review'), throwsA(isA<FormatException>()));
  });
}
