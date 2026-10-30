import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/progress/data/api_learning_progress_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learning_progress.dart';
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
  test('Progress reads authenticated words and filtered cursor history without writes', () async {
    final requests = <http.Request>[];
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: _Session(),
      httpClient: MockClient((request) async {
        requests.add(request);
        return http.Response(
          jsonEncode(
            request.url.path.endsWith('/words')
                ? {
                    'words': [_word()],
                  }
                : {
                    'sessions': [_history()],
                    'next_cursor': 'older_cursor',
                  },
          ),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    final repository = ApiLearningProgressRepository(client);
    final words = await repository.loadWords('en');
    final history = await repository.loadSpeakingHistory(
      'en',
      libraryItemId: _video,
      cursor: 'page_cursor',
    );
    expect(words.single.rung, 3);
    expect(history.sessions.single.events.single.kind, 'framed_use');
    expect(history.nextCursor, 'older_cursor');
    expect(requests[0].url.path, '/api/v1/v3/learner/me/words');
    expect(requests[0].url.queryParameters, {'language_code': 'en'});
    expect(requests[1].url.path, '/api/v1/v3/learner/me/speaking-sessions');
    expect(requests[1].url.queryParameters, {
      'language_code': 'en',
      'library_item_id': _video,
      'cursor': 'page_cursor',
      'limit': '20',
    });
    for (final request in requests) {
      expect(request.method, 'GET');
      expect(request.body, isEmpty);
      expect(request.headers['Authorization'], 'Bearer jwt');
    }
    client.close();
  });

  test('word stages use server rungs and existing schedules without inferring stages from events', () {
    final now = DateTime.utc(2026, 10, 30);
    ProgressWord word(
      int n, {
      String status = 'active',
      bool saved = true,
      int rung = 0,
    }) => ProgressWord(
      conceptId: 'word-$n',
      languageCode: 'en',
      text: 'word $n',
      saved: saved,
      status: status,
      rung: rung,
      nextReviewAt: now.subtract(const Duration(hours: 1)),
    );
    final progress = WordProgress([
      word(0),
      word(1, saved: false, rung: 1),
      word(2, status: 'backlog', rung: 2),
      word(3, status: 'suspended', rung: 3),
      word(4, status: 'known', rung: 5),
    ], now: now);
    expect(progress.stages, [1, 1, 1, 1, 0, 1]);
    expect(progress.due.map((w) => w.conceptId), [
      'word-0',
      'word-1',
      'word-4',
    ]);
    expect(progress.toPractise.map((w) => w.conceptId), ['word-0', 'word-2']);
  });

  test('word projection rejects missing or invalid server stages instead of reporting zero', () {
    for (final bad in [
      {..._word(), 'rung': -1},
      {..._word(), 'rung': 6},
      {..._word(), 'rung': 2.5},
      {..._word(), 'status': 'mastered'},
      {..._word(), 'saved': 'true'},
      {..._word(), 'next_review_at': 'yesterday'},
      {..._word(), 'next_review_at': '2026-13-01T10:00:00Z'},
      {..._word(), 'next_review_at': '2026-10-32T10:00:00Z'},
      {..._word(), 'next_review_at': '2026-10-30T25:00:00Z'},
    ]) {
      expect(
        () => parseProgressWords({
          'words': [bad],
        }, 'en'),
        throwsFormatException,
      );
    }
    expect(
      () => parseProgressWords({
        'words': [_word(), _word()],
      }, 'en'),
      throwsFormatException,
    );
    expect(
      () => parseProgressWords({
        'words': [_word()],
      }, 'zh'),
      throwsFormatException,
    );
  });

  test(
    'history rejects invented or inconsistent evidence and unbounded cursors',
    () {
      for (final bad in [
        {..._history(), 'status': 'processing'},
        {..._history(), 'targets': []},
        {
          ..._history(),
          'events': [
            {'concept_id': _concept, 'text': 'travel', 'kind': 'mastery'},
          ],
        },
        {..._history(), 'occurred_at': 'yesterday'},
        {..._history(), 'occurred_at': '2026-02-29T10:00:00Z'},
        {..._history(), 'occurred_at': '2026-10-30T10:60:00Z'},
        {..._history(), 'language_code': 'ja'},
        {
          ..._history(),
          'targets': List.filled(13, {
            'concept_id': _concept,
            'text': 'travel',
          }),
        },
      ]) {
        expect(
          () => SpeakingHistoryPage.fromJson({
            'sessions': [bad],
            'next_cursor': null,
          }),
          throwsFormatException,
        );
      }
      expect(
        () => SpeakingHistoryPage.fromJson({
          'sessions': [_history(), _history()],
          'next_cursor': null,
        }),
        throwsFormatException,
      );
      expect(
        () => SpeakingHistoryPage.fromJson({
          'sessions': [],
          'next_cursor': 'x' * 513,
        }),
        throwsFormatException,
      );
    },
  );

  test('invalid filters never reach the API; inconsistent server replies are failures', () async {
    var calls = 0;
    final client = ApiClient(
      baseUrl: 'https://api.example/api/v1/v3',
      session: _Session(),
      httpClient: MockClient((request) async {
        calls++;
        return http.Response(
          jsonEncode({
            'sessions': [_history()],
            'next_cursor': null,
          }),
          200,
        );
      }),
    );
    final repository = ApiLearningProgressRepository(client);
    await expectLater(
      repository.loadWords('ja'),
      throwsA(isA<ValidationFailure>()),
    );
    await expectLater(
      repository.loadSpeakingHistory('en', libraryItemId: 'foreign'),
      throwsA(isA<ValidationFailure>()),
    );
    await expectLater(
      repository.loadSpeakingHistory('en', cursor: 'bad cursor'),
      throwsA(isA<ValidationFailure>()),
    );
    expect(calls, 0);
    await expectLater(
      repository.loadSpeakingHistory('zh'),
      throwsA(isA<UnknownFailure>()),
    );
    expect(calls, 1);
    client.close();
  });
}

const _concept = '11111111-1111-1111-1111-111111111111';
const _video = '22222222-2222-2222-2222-222222222222';

Map<String, Object?> _word() => {
  'concept_id': _concept,
  'language_code': 'en',
  'text': 'travel',
  'saved': true,
  'status': 'active',
  'rung': 3,
  'gloss': 'du lịch',
  'next_review_at': '2026-10-29T10:00:00Z',
};

Map<String, Object?> _history() => {
  'session_id': '33333333-3333-3333-3333-333333333333',
  'language_code': 'en',
  'library_item_id': _video,
  'occurred_at': '2026-10-29T10:00:00Z',
  'status': 'completed',
  'targets': [
    {'concept_id': _concept, 'text': 'travel'},
  ],
  'events': [
    {'concept_id': _concept, 'text': 'travel', 'kind': 'framed_use'},
  ],
};
