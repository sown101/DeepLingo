import 'dart:typed_data';

import 'speaking_models.dart';

/// Learners send selectors and raw PCM audio only; the backend chooses the
/// reference, grades pronunciation and returns practice feedback.
abstract interface class SpeakingRepository {
  Future<ShadowingAssessment> assessShadowing({
    required String libraryItemId,
    required String segmentId,
    required Uint8List pcm16,
  });
}
