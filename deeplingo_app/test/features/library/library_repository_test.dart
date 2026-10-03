import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/library/data/api_library_repository.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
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

Map<String, Object?> _summary({
  String id = 'library-1',
  String status = 'pending',
  Object? failure,
}) => {
  'library_item_id': id,
  'video_id': 'video-1',
  'title': 'Everyday Japanese',
  'thumbnail_url': null,
  'duration_ms': 125000,
  'source': 'youtube',
  'processing_status': status,
  'language_code': 'ja',
  'added_at': '2026-09-22T00:00:00Z',
  'failure': failure,
};

Map<String, Object?> _detail({String status = 'pending', Object? failure}) => {
  ..._summary(status: status, failure: failure),
  'description': 'A safe description.',
  'transcript_available': status == 'ready',
};

ApiLibraryRepository _repository(
  Future<http.Response> Function(http.Request request) handler,
) => ApiLibraryRepository(
  ApiClient(
    baseUrl: 'https://api.example/api/v1/v3',
    session: _Session(),
    httpClient: MockClient(handler),
  ),
);

http.Response _json(Object body, {int status = 200}) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

void main() {
  test('GET Library decodes all states and future status safely', () async {
    final repository = _repository((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '/api/v1/v3/learner/me/library/videos');
      return _json([
        _summary(),
        _summary(id: 'library-2', status: 'processing'),
        _summary(id: 'library-3', status: 'ready'),
        _summary(
          id: 'library-4',
          status: 'failed',
          failure: {
            'code': 'transcript_unavailable',
            'retryable': false,
            'message': 'Provider-safe message.',
          },
        ),
        _summary(id: 'library-5', status: 'future_state'),
      ]);
    });

    final result = await repository.loadLibrary();

    expect(result.map((item) => item.processingStatus), [
      VideoProcessingStatus.pending,
      VideoProcessingStatus.processing,
      VideoProcessingStatus.ready,
      VideoProcessingStatus.failed,
      VideoProcessingStatus.unknown,
    ]);
    expect(result.last.processingStatus.isTerminal, isTrue);
    expect(
      result[3].failure?.displayMessage,
      'This video does not have a usable transcript.',
    );
  });

  test('POST import serializes URL only and decodes accepted item', () async {
    final repository = _repository((request) async {
      expect(request.method, 'POST');
      expect(request.url.path, '/api/v1/v3/learner/me/library/videos');
      expect(jsonDecode(request.body), {'url': 'https://youtu.be/example123'});
      return _json({'command_status': 'accepted', 'item': _detail()});
    });

    final result = await repository.importYouTubeVideo(
      'https://youtu.be/example123',
    );

    expect(result.commandStatus, LibraryImportCommandStatus.accepted);
    expect(result.item.libraryItemId, 'library-1');
  });

  test('GET detail and POST retry use Library item identity', () async {
    var calls = 0;
    final repository = _repository((request) async {
      calls++;
      expect(
        request.url.path,
        '/api/v1/v3/learner/me/library/videos/library-1${calls == 2 ? '/retry' : ''}',
      );
      if (calls == 1) return _json(_detail(status: 'ready'));
      expect(request.method, 'POST');
      return _json({'command_status': 'retry_accepted', 'item': _detail()});
    });

    final detail = await repository.loadVideoDetail('library-1');
    final retry = await repository.retryVideoProcessing('library-1');

    expect(detail.transcriptAvailable, isTrue);
    expect(retry.commandStatus, LibraryImportCommandStatus.retryAccepted);
  });

  test('malformed DTO surfaces product-safe typed failure', () async {
    final repository = _repository(
      (_) async => _json([
        {'library_item_id': 'library-1', 'processing_status': 7},
      ]),
    );

    await expectLater(repository.loadLibrary(), throwsA(isA<UnknownFailure>()));
  });
}
