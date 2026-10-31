import 'dart:async';

import 'package:flutter/material.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/domain/dictation.dart';
import 'package:deeplingo_app/features/video/domain/grammar_explanation.dart';
import 'package:deeplingo_app/features/video/domain/region_questions.dart';
import 'package:deeplingo_app/features/video/domain/session_summary.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:deeplingo_app/features/video/domain/word_lookup.dart';
import 'package:deeplingo_app/features/video/domain/workspace.dart';

const video = PlayableVideo(
  libraryItemId: 'item',
  externalVideoId: 'jNQXAC9IVRw',
  title: 'Everyday Japanese',
  languageCode: 'ja',
  durationMs: 60000,
);

TranscriptSegmentView segment(int index, int start, int end) =>
    TranscriptSegmentView(
      id: '$index',
      sequence: index + 1,
      text: 'Original sentence $index',
      startMs: start,
      endMs: end,
      translation: 'Translation $index',
      romanization: 'Reading $index',
    );

class FakeVideoRepository implements VideoRepository {
  Object? videoError;
  Object? transcriptError;
  Completer<PlayableVideo>? pendingVideo;
  VideoTranscript transcript = VideoTranscript(
    libraryItemId: 'item',
    segments: List.generate(30, (i) => segment(i, i * 2000, (i + 1) * 2000)),
  );
  @override
  Future<PlayableVideo> loadVideo(String id) async {
    if (videoError != null) throw videoError!;
    return pendingVideo == null ? video : await pendingVideo!.future;
  }

  @override
  Future<VideoTranscript> loadTranscript(String id) async {
    if (transcriptError != null) throw transcriptError!;
    return transcript;
  }

  final lookups = <(String, int, int)>[];
  WordLookup Function(TranscriptSegmentView, int, int)? lookupResult;

  @override
  Future<WordLookup> lookupWord(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
  }) async {
    lookups.add((segment.id, start, end));
    final result = lookupResult;
    if (result == null) throw StateError('no lookup configured');
    return result(segment, start, end);
  }

  // The saved position and study part.
  VideoWorkspace? workspace;
  Object? workspaceError;
  Object? saveError;
  Completer<VideoWorkspace>? pendingWorkspace;
  int workspaceLoads = 0;
  final savedPositions = <int>[];
  final savedRegions = <(String, String)>[];
  final recordedLookups = <(String, String, int, int)>[];
  final recordedDictations = <DictationCheck>[];
  Object? recordError;

  @override
  Future<VideoWorkspace> loadWorkspace(String libraryItemId) async {
    workspaceLoads++;
    if (workspaceError != null) throw workspaceError!;
    if (pendingWorkspace != null) return pendingWorkspace!.future;
    return workspace ??
        VideoWorkspace(
          libraryItemId: libraryItemId,
          positionMs: null,
          region: null,
        );
  }

  @override
  Future<VideoWorkspace> saveWatchPosition(
    String libraryItemId,
    int positionMs,
  ) async {
    if (saveError != null) throw saveError!;
    savedPositions.add(positionMs);
    return workspace = VideoWorkspace(
      libraryItemId: libraryItemId,
      positionMs: positionMs,
      region: workspace?.region,
    );
  }

  /// The preparation the server reports for a part that was just saved.
  RegionPreparation? preparationAfterSave;

  @override
  Future<VideoWorkspace> saveStudyRegion(
    String libraryItemId,
    String startSegmentId,
    String endSegmentId,
  ) async {
    if (saveError != null) throw saveError!;
    savedRegions.add((startSegmentId, endSegmentId));
    final all = transcript.segments;
    final first = all.indexWhere((s) => s.id == startSegmentId);
    final last = all.indexWhere((s) => s.id == endSegmentId);
    return workspace = VideoWorkspace(
      libraryItemId: libraryItemId,
      positionMs: workspace?.positionMs,
      region: StudyRegion(
        transcriptId: 'transcript',
        startSegmentId: startSegmentId,
        endSegmentId: endSegmentId,
        startMs: all[first].startMs,
        endMs: all[last].endMs,
        segmentCount: last - first + 1,
        preparation: preparationAfterSave,
      ),
    );
  }

  @override
  Future<void> recordLookup(
    String libraryItemId, {
    required String id,
    required String segmentId,
    required int start,
    required int end,
  }) async {
    if (recordError != null) throw recordError!;
    recordedLookups.add((id, segmentId, start, end));
  }

  @override
  Future<void> recordDictation(
    String libraryItemId,
    DictationCheck check,
  ) async {
    if (recordError != null) throw recordError!;
    recordedDictations.add(check);
  }

  // The end-of-session summary.
  final summaryIds = <String>[];
  Object? summaryError;
  SessionSummary Function(String id)? summaryFor;

  @override
  Future<SessionSummary> summarizeSession(
    String libraryItemId,
    String id,
  ) async {
    summaryIds.add(id);
    if (summaryError != null) throw summaryError!;
    return summaryFor!(id);
  }

  // Grammar explanations.
  final grammarCalls = <(String, int, int, GrammarScope)>[];
  Object? grammarError;
  Completer<GrammarExplanation>? grammarGate;

  @override
  Future<GrammarExplanation> explainGrammar(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
    required GrammarScope scope,
  }) async {
    grammarCalls.add((segment.id, start, end, scope));
    if (grammarError != null) throw grammarError!;
    if (grammarGate != null) return grammarGate!.future;
    return GrammarExplanation(
      segmentId: segment.id,
      scope: scope,
      sourceText: scope == GrammarScope.sentence
          ? segment.text
          : segment.text.substring(start, end),
      aiUnverified: true,
      sentenceStructure: const GrammarSection(
        title: 'Sentence structure',
        text: 'Subject then verb.',
      ),
      grammar: const GrammarSection(title: 'Grammar', text: 'Past tense.'),
      importantWords: const GrammarSection(
        title: 'Important words',
        text: 'sentence',
      ),
    );
  }

  // Questions about the study part.
  RegionQuestions questions = const RegionQuestions(
    status: QuestionsState.noRegion,
    questions: [],
  );
  Object? questionsError;
  int questionLoads = 0;
  final answered = <(String, String, int)>[];
  QuestionAnswer Function(String questionId, int option)? answerFor;
  Object? answerError;

  @override
  Future<RegionQuestions> loadRegionQuestions(String libraryItemId) async {
    questionLoads++;
    if (questionsError != null) throw questionsError!;
    return questions;
  }

  @override
  Future<QuestionAnswer> answerRegionQuestion(
    String libraryItemId,
    String questionId, {
    required String id,
    required int selectedOption,
  }) async {
    if (answerError != null) throw answerError!;
    answered.add((id, questionId, selectedOption));
    return answerFor!(questionId, selectedOption);
  }
}

class FakeVideoMedia extends ChangeNotifier implements VideoMediaController {
  @override
  VideoMediaSnapshot snapshot = const VideoMediaSnapshot(
    status: VideoMediaStatus.ready,
  );
  int pauses = 0;
  int plays = 0;
  int closes = 0;
  Duration? sought;
  bool commandFails = false;
  void update(int ms, [VideoMediaStatus status = VideoMediaStatus.playing]) {
    snapshot = VideoMediaSnapshot(
      position: Duration(milliseconds: ms),
      status: status,
      duration: const Duration(minutes: 1),
    );
    notifyListeners();
  }

  @override
  Widget buildHost() => const ColoredBox(
    color: Color(0xff20252b),
    child: Center(
      child: Icon(Icons.play_circle_outline, color: Colors.white, size: 48),
    ),
  );
  @override
  Future<void> pause() async {
    pauses++;
  }

  @override
  Future<void> play() async {
    plays++;
    if (commandFails) throw StateError('secret');
  }

  @override
  Future<void> seek(Duration position) async {
    sought = position;
  }

  double? rate;
  @override
  Future<void> setRate(double rate) async {
    this.rate = rate;
  }

  @override
  Future<void> close() async {
    closes++;
    dispose();
  }
}
