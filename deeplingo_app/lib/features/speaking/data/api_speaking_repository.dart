import 'dart:typed_data';

import '../../../core/api/api_client.dart';
import '../../../core/audio/speech_recorder.dart';
import '../domain/speaking_models.dart';
import '../domain/speaking_repository.dart';

class ApiSpeakingRepository implements SpeakingRepository {
  const ApiSpeakingRepository(this.api);
  final ApiClient api;

  static const _audioTimeout = Duration(seconds: 45);

  @override
  Future<ShadowingAssessment> assessShadowing({
    required String libraryItemId,
    required String segmentId,
    required Uint8List pcm16,
  }) async {
    final value = await api.postMultipart(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}'
      '/shadowing/assessments',
      fields: {'segment_id': segmentId},
      files: [
        MultipartBytes(
          field: 'audio',
          filename: 'attempt.wav',
          bytes: wavFromPcm16(pcm16),
        ),
      ],
      timeout: _audioTimeout,
    );
    return decodeSpeaking(() {
      final result = ShadowingAssessment.fromJson(
        Map<String, Object?>.from(value! as Map),
      );
      if (result.segmentId != segmentId) {
        throw const FormatException('Mismatched segment');
      }
      return result;
    });
  }
}
