import 'dart:typed_data';

import 'speaking_models.dart';

/// Learners send selectors and raw PCM audio only; the backend chooses the
/// reference, grades pronunciation and returns practice feedback (ADR-014).
abstract interface class SpeakingRepository {
  Future<ShadowingAssessment> assessShadowing({
    required String libraryItemId,
    required String segmentId,
    required Uint8List pcm16,
  });

  Future<List<JamTopic>> loadJamTopics();

  Future<JamSession> startJam({String? topicId});

  Future<JamLiveResult> sendJamChunk(
    JamSession session,
    int sequence,
    Uint8List pcm16,
  );

  Future<JamReport> finishJam(JamSession session, Uint8List pcm16);
}
