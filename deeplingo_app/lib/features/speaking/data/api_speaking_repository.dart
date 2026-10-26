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

  @override
  Future<List<JamTopic>> loadJamTopics() async {
    final value = await api.get('/learner/me/speaking/jam/topics');
    return decodeSpeaking(() => decodeJamTopics(value));
  }

  @override
  Future<JamSession> startJam({String? topicId}) async {
    final value = await api.post(
      '/learner/me/speaking/jam/sessions',
      body: topicId == null ? <String, Object?>{} : {'topic_id': topicId},
    );
    return decodeSpeaking(
      () => JamSession.fromJson(Map<String, Object?>.from(value! as Map)),
    );
  }

  @override
  Future<JamLiveResult> sendJamChunk(
    JamSession session,
    int sequence,
    Uint8List pcm16,
  ) async {
    final value = await api.postMultipart(
      '/learner/me/speaking/jam/live',
      fields: {'ticket': session.ticket, 'sequence': '$sequence'},
      files: [
        MultipartBytes(
          field: 'audio',
          filename: 'chunk-$sequence.wav',
          bytes: wavFromPcm16(pcm16),
        ),
      ],
      timeout: const Duration(seconds: 20),
    );
    return decodeSpeaking(
      () => JamLiveResult.fromJson(
        Map<String, Object?>.from(value! as Map),
        expectedSequence: sequence,
        hintIds: {for (final hint in session.hints) hint.id},
      ),
    );
  }

  @override
  Future<JamReport> finishJam(JamSession session, Uint8List pcm16) async {
    final value = await api.postMultipart(
      '/learner/me/speaking/jam/report',
      fields: {'ticket': session.ticket},
      files: [
        MultipartBytes(
          field: 'audio',
          filename: 'jam.wav',
          bytes: wavFromPcm16(pcm16),
        ),
      ],
      timeout: const Duration(seconds: 60),
    );
    return decodeSpeaking(
      () => JamReport.fromJson(Map<String, Object?>.from(value! as Map)),
    );
  }
}
