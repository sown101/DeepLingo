import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/video/data/api_video_repository.dart';
import 'package:deeplingo_app/features/video/domain/dictation.dart';
import 'package:deeplingo_app/features/video/domain/grammar_explanation.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _item = '11111111-1111-1111-1111-111111111111';

class _Session extends SessionManager {
  @override
  String? get accessToken => 'jwt';
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> invalidate() async {}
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

({ApiVideoRepository repository, List<http.Request> calls}) _setup(
  Object Function(http.Request request) answer, {
  int status = 200,
}) {
  final calls = <http.Request>[];
  final repository = ApiVideoRepository(
    ApiClient(
      baseUrl: 'https://api.test/api/v1/v3',
      session: _Session(),
      httpClient: MockClient((request) async {
        calls.add(request);
        return http.Response(
          jsonEncode(answer(request)),
          status,
          headers: {'content-type': 'application/json'},
        );
      }),
    ),
  );
  return (repository: repository, calls: calls);
}

Map<String, Object?> _workspace([int? position]) => {
  'library_item_id': _item,
  'position_ms': position,
  'region': null,
};

void main() {
  const base = '/api/v1/v3/learner/me/library/videos/$_item';

  test('reads the workspace and saves only a non-negative position', () async {
    final s = _setup((_) => _workspace(42000));
    final read = await s.repository.loadWorkspace(_item);
    expect(read.positionMs, 42000);
    expect(s.calls.single.method, 'GET');
    expect(s.calls.single.url.path, '$base/workspace');

    await s.repository.saveWatchPosition(_item, -5);
    final put = s.calls.last;
    expect(put.method, 'PUT');
    expect(put.url.path, '$base/workspace/position');
    expect(jsonDecode(put.body), {'position_ms': 0});
  });

  test('saves the study part by segment ids only', () async {
    final s = _setup((_) => _workspace());
    await s.repository.saveStudyRegion(_item, 'a', 'b');
    expect(s.calls.single.url.path, '$base/workspace/region');
    expect(jsonDecode(s.calls.single.body), {
      'start_segment_id': 'a',
      'end_segment_id': 'b',
    });
  });

  test('a workspace answer for another item is refused', () async {
    final s = _setup(
      (_) => {
        ..._workspace(),
        'library_item_id': '22222222-2222-2222-2222-222222222222',
      },
    );
    await expectLater(
      s.repository.loadWorkspace(_item),
      throwsA(isA<UnknownFailure>()),
    );
  });

  test('the practice log sends selectors and the raw answer only', () async {
    final s = _setup((_) => <String, Object?>{});
    await s.repository.recordLookup(
      _item,
      id: 'lookup-1',
      segmentId: 'segment-1',
      start: 3,
      end: 7,
    );
    expect(s.calls.single.url.path, '$base/practice-events/lookup');
    expect(jsonDecode(s.calls.single.body), {
      'id': 'lookup-1',
      'segment_id': 'segment-1',
      'start_codepoint': 3,
      'end_codepoint': 7,
    });

    await s.repository.recordDictation(
      _item,
      DictationCheck(
        id: 'check-1',
        segmentId: 'segment-1',
        level: DictationLevel.hard,
        answer: 'x' * 700,
        hintShown: true,
      ),
    );
    final body = jsonDecode(s.calls.last.body) as Map<String, Object?>;
    expect(s.calls.last.url.path, '$base/practice-events/dictation');
    expect(body.keys.toSet(), {
      'id',
      'segment_id',
      'level',
      'answer',
      'hint_shown',
    });
    expect(body['level'], 'hard');
    expect((body['answer']! as String).length, 600);
    expect(body['hint_shown'], isTrue);
  });

  test(
    'reads the questions of the part and sends only the chosen option',
    () async {
      const question = '22222222-2222-2222-2222-222222222222';
      const evidence = '33333333-3333-3333-3333-333333333333';
      final s = _setup(
        (request) => request.method == 'GET'
            ? {'status': 'none', 'questions': <Object>[]}
            : {
                'question_id': question,
                'selected_option': 2,
                'correct': false,
                'correct_index': 1,
                'evidence_segment_id': evidence,
                'evidence_quote': 'q',
                'explanation': 'e',
              },
      );
      final view = await s.repository.loadRegionQuestions(_item);
      expect(view.status.name, 'none');
      expect(s.calls.single.url.path, '$base/region-questions');

      final answer = await s.repository.answerRegionQuestion(
        _item,
        question,
        id: 'event-1',
        selectedOption: 2,
      );
      expect(answer.correct, isFalse);
      expect(s.calls.last.url.path, '$base/region-questions/$question/answer');
      expect(jsonDecode(s.calls.last.body), {
        'id': 'event-1',
        'selected_option': 2,
      });
    },
  );

  test('asks for grammar by sentence id, span and scope', () async {
    final s = _setup(
      (_) => {
        'segment_id': 'segment-1',
        'scope': 'selection',
        'source_text': 'put it off',
        'support_language_code': 'vi',
        'source': 'ai_unverified',
        'explanation': {
          'sentence_structure': {'title': 'A', 'text': 'a'},
          'grammar': {'title': 'B', 'text': 'b'},
          'important_words': {'title': 'C', 'text': 'c'},
        },
      },
    );
    final explanation = await s.repository.explainGrammar(
      _item,
      const TranscriptSegmentView(
        id: 'segment-1',
        sequence: 1,
        text: 'I put it off.',
        startMs: 0,
        endMs: 1000,
      ),
      start: 2,
      end: 12,
      scope: GrammarScope.selection,
    );
    expect(explanation.aiUnverified, isTrue);
    expect(s.calls.single.url.path, '$base/grammar-explanations');
    expect(jsonDecode(s.calls.single.body), {
      'segment_id': 'segment-1',
      'start_codepoint': 2,
      'end_codepoint': 12,
      'scope': 'selection',
    });
  });

  test('asks for the session summary with only the request id', () async {
    const id = '44444444-4444-4444-4444-444444444444';
    const segment = '22222222-2222-2222-2222-222222222222';
    final s = _setup(
      (_) => {
        'id': id,
        'part': {
          'start_segment_id': segment,
          'end_segment_id': segment,
          'start_ms': 0,
          'end_ms': 1000,
          'segment_count': 1,
        },
      },
    );
    final summary = await s.repository.summarizeSession(_item, id);
    expect(summary.lines, isEmpty);
    expect(s.calls.single.url.path, '$base/session-summary');
    expect(jsonDecode(s.calls.single.body), {'id': id});
  });
}
