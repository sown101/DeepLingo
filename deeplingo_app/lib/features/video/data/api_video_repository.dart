import '../../../core/api/api_client.dart';
import '../domain/dictation.dart';
import '../domain/grammar_explanation.dart';
import '../domain/region_questions.dart';
import '../domain/session_summary.dart';
import '../domain/video_models.dart';
import '../domain/video_repository.dart';
import '../domain/word_lookup.dart';
import '../domain/workspace.dart';
import '../domain/video_parts.dart';

class ApiVideoRepository implements VideoRepository, VideoPartsRepository {
  const ApiVideoRepository(this.api);
  final ApiClient api;

  @override
  Future<VideoParts> loadParts(String libraryItemId) async {
    final value = await api.get('${_base(libraryItemId)}/parts');
    return decodeVideo(() => VideoParts.fromJson(value));
  }

  @override
  Future<PlayableVideo> loadVideo(String libraryItemId) async {
    final value = await api.get(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}/playback',
    );
    return decodeVideo(() {
      final video = PlayableVideo.fromJson(videoObject(value));
      if (video.libraryItemId != libraryItemId) {
        throw const FormatException('Wrong item');
      }
      return video;
    });
  }

  @override
  Future<VideoTranscript> loadTranscript(String libraryItemId) async {
    final value = await api.get(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}/transcript',
    );
    return decodeVideo(() {
      final transcript = VideoTranscript.fromJson(videoObject(value));
      if (transcript.libraryItemId != libraryItemId) {
        throw const FormatException('Wrong item');
      }
      return transcript;
    });
  }

  @override
  Future<WordLookup> lookupWord(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
  }) async {
    final value = await api.post(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}/lookup',
      body: {
        'segment_id': segment.id,
        'start_codepoint': start,
        'end_codepoint': end,
      },
    );
    return decodeVideo(
      () => WordLookup.fromJson(videoObject(value), segment.text),
    );
  }

  String _base(String libraryItemId) =>
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}';

  @override
  Future<VideoWorkspace> loadWorkspace(String libraryItemId) async {
    final value = await api.get('${_base(libraryItemId)}/workspace');
    return decodeVideo(() => VideoWorkspace.fromJson(value, libraryItemId));
  }

  @override
  Future<VideoWorkspace> saveWatchPosition(
    String libraryItemId,
    int positionMs,
  ) async {
    final value = await api.put(
      '${_base(libraryItemId)}/workspace/position',
      body: {'position_ms': positionMs < 0 ? 0 : positionMs},
    );
    return decodeVideo(() => VideoWorkspace.fromJson(value, libraryItemId));
  }

  @override
  Future<VideoWorkspace> saveStudyRegion(
    String libraryItemId,
    String startSegmentId,
    String endSegmentId,
  ) async {
    final value = await api.put(
      '${_base(libraryItemId)}/workspace/region',
      body: {
        'start_segment_id': startSegmentId,
        'end_segment_id': endSegmentId,
      },
    );
    return decodeVideo(() => VideoWorkspace.fromJson(value, libraryItemId));
  }

  @override
  Future<void> recordLookup(
    String libraryItemId, {
    required String id,
    required String segmentId,
    required int start,
    required int end,
  }) async {
    await api.post(
      '${_base(libraryItemId)}/practice-events/lookup',
      body: {
        'id': id,
        'segment_id': segmentId,
        'start_codepoint': start,
        'end_codepoint': end,
      },
    );
  }

  @override
  Future<void> recordDictation(
    String libraryItemId,
    DictationCheck check,
  ) async {
    await api.post(
      '${_base(libraryItemId)}/practice-events/dictation',
      body: {
        'id': check.id,
        'segment_id': check.segmentId,
        'level': check.level.name,
        'answer': check.answer.length > 600
            ? check.answer.substring(0, 600)
            : check.answer,
        'hint_shown': check.hintShown,
      },
    );
  }

  @override
  Future<GrammarExplanation> explainGrammar(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
    required GrammarScope scope,
  }) async {
    final value = await api.post(
      '${_base(libraryItemId)}/grammar-explanations',
      body: {
        'segment_id': segment.id,
        'start_codepoint': start,
        'end_codepoint': end,
        'scope': scope.name,
      },
    );
    return decodeVideo(
      () => GrammarExplanation.fromJson(value, segment.id, scope),
    );
  }

  @override
  Future<SessionSummary> summarizeSession(
    String libraryItemId,
    String id,
  ) async {
    final value = await api.post(
      '${_base(libraryItemId)}/session-summary',
      body: {'id': id},
    );
    return decodeVideo(() => SessionSummary.fromJson(value, id));
  }

  @override
  Future<RegionQuestions> loadRegionQuestions(String libraryItemId) async {
    final value = await api.get('${_base(libraryItemId)}/region-questions');
    return decodeVideo(() => RegionQuestions.fromJson(value));
  }

  @override
  Future<QuestionAnswer> answerRegionQuestion(
    String libraryItemId,
    String questionId, {
    required String id,
    required int selectedOption,
  }) async {
    final value = await api.post(
      '${_base(libraryItemId)}/region-questions/${Uri.encodeComponent(questionId)}/answer',
      body: {'id': id, 'selected_option': selectedOption},
    );
    return decodeVideo(() => QuestionAnswer.fromJson(value, questionId));
  }
}
