import 'dart:async';
import 'dart:typed_data';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:deeplingo_app/features/speaking/application/segment_player.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_models.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';

Map<String, Object?> shadowingJson(String segmentId) => {
  'library_item_id': 'item',
  'segment_id': segmentId,
  'language_code': 'ja',
  'reference_text': 'Original sentence 0',
  'recognized_text': 'Original sentence 0',
  'band': 'good',
  'scores': {
    'pronunciation': 82.3,
    'accuracy': 75,
    'fluency': 95,
    'completeness': 79,
    'prosody': null,
  },
  'words': [
    {
      'word': 'original',
      'accuracy': 97,
      'error_type': 'none',
      'start_ms': 80,
      'end_ms': 510,
      'phonemes': [
        {'phoneme': 'o', 'accuracy': 81},
      ],
    },
    {
      'word': 'sentence',
      'accuracy': 40,
      'error_type': 'mispronunciation',
      'start_ms': 520,
      'end_ms': 820,
      'phonemes': <Object>[],
    },
  ],
  'attempt_duration_ms': 2000,
  'reference_duration_ms': 2000,
  'spoken_duration_ms': 740,
};

class FakeRecorder implements SpeechRecorder {
  FakeRecorder({
    this.permission = true,
    this.startError,
    this.bytes = 32000,
    this.permissionGate,
  });
  final bool permission;
  final Completer<bool>? permissionGate;
  final Object? startError;
  final int bytes;
  final StreamController<double> _levels = StreamController<double>.broadcast();
  bool started = false;
  bool disposed = false;
  int chunks = 0;

  @override
  Stream<double> get levels => _levels.stream;

  @override
  Future<bool> ensurePermission() =>
      permissionGate?.future ?? Future.value(permission);

  @override
  Future<void> start() async {
    if (startError != null) throw startError!;
    if (!permission) throw const MicrophoneException(MicrophoneFailure.denied);
    started = true;
    _levels.add(0.4);
  }

  @override
  Uint8List takeChunk() {
    chunks++;
    return Uint8List(192000); // 6 seconds of 16 kHz PCM16.
  }

  @override
  Future<Uint8List> stop() async => Uint8List(bytes);

  @override
  Future<void> dispose() async {
    disposed = true;
    await _levels.close();
  }
}

class FakeSpeakingRepository implements SpeakingRepository {
  Object? assessError;
  final List<String> assessedSegments = [];

  @override
  Future<ShadowingAssessment> assessShadowing({
    required String libraryItemId,
    required String segmentId,
    required Uint8List pcm16,
  }) async {
    if (assessError != null) throw assessError!;
    assessedSegments.add(segmentId);
    return ShadowingAssessment.fromJson(shadowingJson(segmentId));
  }
}

class FakeSegmentPlayer implements SegmentPlayer {
  final List<(int, int)> played = [];
  int pauses = 0;

  @override
  Stream<bool> get playing => const Stream.empty();

  @override
  Future<void> play(int startMs, int endMs) async =>
      played.add((startMs, endMs));

  @override
  Future<void> pause() async => pauses++;
}
