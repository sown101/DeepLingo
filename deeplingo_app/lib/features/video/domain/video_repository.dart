import 'dictation.dart';
import 'grammar_explanation.dart';
import 'region_questions.dart';
import 'session_summary.dart';
import 'video_models.dart';
import 'workspace.dart';
import 'word_lookup.dart';

abstract interface class VideoRepository {
  Future<PlayableVideo> loadVideo(String libraryItemId);
  Future<VideoTranscript> loadTranscript(String libraryItemId);

  /// Meaning of the word or phrase at [start, end) code points of [segment].
  Future<WordLookup> lookupWord(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
  });

  /// The saved watch position and study part of this Library item.
  Future<VideoWorkspace> loadWorkspace(String libraryItemId);

  /// A resume point only; the server bounds it to the video and never treats it as progress.
  Future<VideoWorkspace> saveWatchPosition(
    String libraryItemId,
    int positionMs,
  );

  /// Segment ids select the range; the server checks them against its current transcript.
  Future<VideoWorkspace> saveStudyRegion(
    String libraryItemId,
    String startSegmentId,
    String endSegmentId,
  );

  /// Practice log: best effort, a failed report never interrupts practice. [id] makes a retry safe.
  Future<void> recordLookup(
    String libraryItemId, {
    required String id,
    required String segmentId,
    required int start,
    required int end,
  });

  Future<void> recordDictation(String libraryItemId, DictationCheck check);

  /// The grammar of [start, end) code points of [segment], or of the whole sentence.
  Future<GrammarExplanation> explainGrammar(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
    required GrammarScope scope,
  });

  /// The learner finished: the server summarizes the session from its own log. Retrying with the
  /// same [id] returns the same summary.
  Future<SessionSummary> summarizeSession(String libraryItemId, String id);

  /// Questions about the current study part, without their answers.
  Future<RegionQuestions> loadRegionQuestions(String libraryItemId);

  /// Only the chosen option: the server checks it and keeps it as practice. [id] makes a retry safe.
  Future<QuestionAnswer> answerRegionQuestion(
    String libraryItemId,
    String questionId, {
    required String id,
    required int selectedOption,
  });
}
