import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/video/data/api_video_repository.dart';

class _Session extends SessionManager {
  bool invalidated = false;
  @override
  String? get accessToken => 'jwt';
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> invalidate() async {
    invalidated = true;
  }

  @override
  Future<void> restore() async {}
  @override
  Future<void> signOut() async {}
  @override
  Future<void> recoverPassword(String email) async {}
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
}

Map<String, Object?> _segment(int index) => {
  'segment_id': '$index',
  'sequence': index + 1,
  'text': 'Original $index',
  'start_ms': index * 1000,
  'end_ms': (index + 1) * 1000,
  'translation': null,
  'romanizations': <Object>[],
};
Map<String, Object?> _transcript() => {
  'library_item_id': 'item',
  'language_code': 'ja',
  'segments': [
    _segment(1),
    {
      ..._segment(0),
      'translation': {'language_code': 'vi', 'text': 'Translation'},
      'romanizations': [
        {'system': 'romaji', 'text': 'Reading'},
      ],
    },
  ],
};
Map<String, Object?> _video() => {
  'library_item_id': 'item',
  'provider': 'youtube',
  'external_video_id': 'jNQXAC9IVRw',
  'title': 'Title',
  'language_code': 'ja',
  'duration_ms': null,
};

ApiVideoRepository _repository(
  Object data, {
  int status = 200,
  _Session? session,
}) => ApiVideoRepository(
  ApiClient(
    baseUrl: 'https://api.test/api/v1/v3',
    session: session ?? _Session(),
    httpClient: MockClient((request) async {
      expect(request.headers['Authorization'], 'Bearer jwt');
      expect(
        request.url.path,
        startsWith('/api/v1/v3/learner/me/library/videos/item/'),
      );
      return http.Response(
        jsonEncode(data),
        status,
        headers: {'content-type': 'application/json'},
      );
    }),
  ),
);

void main() {
  test('playable media uses safe identity and nullable duration', () async {
    final video = await _repository(_video()).loadVideo('item');
    expect(video.externalVideoId, 'jNQXAC9IVRw');
    expect(video.durationMs, isNull);
  });
  test('aggregate sorts timings and decodes optional secondary text', () async {
    final result = await _repository(_transcript()).loadTranscript('item');
    expect(result.segments.map((s) => s.startMs), [0, 1000]);
    expect(result.segments.first.translation, 'Translation');
    expect(result.segments.first.romanization, 'Reading');
    expect(result.segments.last.translation, isNull);
    expect(result.segments.last.romanization, isNull);
  });
  for (final bad in [
    {..._transcript(), 'segments': []},
    {
      ..._transcript(),
      'segments': [
        {..._segment(0), 'end_ms': 0},
      ],
    },
    {
      ..._transcript(),
      'segments': [_segment(0), _segment(0)],
    },
    {
      ..._transcript(),
      'segments': [
        {..._segment(0), 'romanizations': 'bad'},
      ],
    },
    {..._transcript(), 'library_item_id': 'someone-else'},
  ]) {
    test('malformed transcript safely fails ${bad.toString()}', () async {
      await expectLater(
        _repository(bad).loadTranscript('item'),
        throwsA(isA<UnknownFailure>()),
      );
    });
  }
  test('unsupported media does not load arbitrary URLs', () async {
    await expectLater(
      _repository({..._video(), 'external_video_id': 'https://bad.test'})
          .loadVideo('item'),
      throwsA(isA<UnknownFailure>()),
    );
  });
  test('401 invalidates session and preserves auth failure', () async {
    final session = _Session();
    await expectLater(
      _repository({}, status: 401, session: session).loadVideo('item'),
      throwsA(isA<UnauthorizedFailure>()),
    );
    expect(session.invalidated, isTrue);
  });
}
