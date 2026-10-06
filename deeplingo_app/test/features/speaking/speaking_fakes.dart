import 'dart:async';
import 'dart:typed_data';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:deeplingo_app/features/speaking/application/segment_player.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_models.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';
import 'package:flutter/widgets.dart';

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

const sessionJson = <String, Object?>{
  'ticket': 'header.payload.signature',
  'expires_at': '2026-10-05T10:00:00Z',
  'language_code': 'en',
  'support_language_code': 'vi',
  'topic': {
    'id': 'nature-season',
    'title': 'Mùa bạn thích nhất',
    'prompt': 'What is your favourite season?',
    'idea_starters': ['Name it.'],
  },
  'hints': [
    {
      'id': 'h-prefer',
      'text': 'prefer',
      'kind': 'vocabulary',
      'meaning': 'thích hơn',
      'tip': 'Dùng khi so sánh.',
      'example': 'I prefer autumn.',
      'source': 'practiced',
    },
    {
      'id': 'h-usually',
      'text': 'usually',
      'kind': 'vocabulary',
      'meaning': null,
      'tip': null,
      'example': null,
      'source': 'from_video',
    },
  ],
  'extra_phrases': [
    {'text': 'golden leaves', 'meaning': 'lá vàng'},
  ],
  'duration_seconds': 60,
  'chunk_seconds': 6,
  'hint_source': 'coach',
};

const reportJson = <String, Object?>{
  'topic': {
    'id': 'nature-season',
    'title': 'Mùa bạn thích nhất',
    'prompt': 'Describe your favourite season.',
  },
  'transcript': 'In autumn they turns red and I usually walk',
  'metrics': {
    'duration_ms': 60000,
    'speech_ms': 52000,
    'word_count': 110,
    'words_per_minute': 120,
    'filler_count': 2,
    'long_pause_count': 1,
    'longest_pause_ms': 2400,
  },
  'used_hint_ids': ['h-usually'],
  'hint_count': 2,
  'feedback_status': 'ready',
  'summary': 'Bạn nói rất tự nhiên.',
  'strengths': ['Ý rõ ràng'],
  'corrections': [
    {
      'quote': 'they turns',
      'better': 'they turn',
      'explanation': 'Chủ ngữ số nhiều.',
      'kind': 'grammar',
    },
  ],
  'missed_opportunities': [
    {'hint_id': 'h-prefer', 'text': 'prefer', 'example': 'I prefer autumn.'},
  ],
  'on_topic': true,
  'pronunciation': {
    'band': 'excellent',
    'scores': {
      'pronunciation': 91,
      'accuracy': 90,
      'fluency': 92,
      'completeness': 100,
      'prosody': 88,
    },
    'weak_words': <Object>[],
  },
};

class FakeRecorder implements SpeechRecorder {
  FakeRecorder({this.permission = true, this.startError, this.bytes = 32000, this.permissionGate});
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
  Future<bool> ensurePermission() => permissionGate?.future ?? Future.value(permission);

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
  Object? startError;
  final List<String> assessedSegments = [];
  final List<int> liveSequences = [];
  int finishes = 0;
  List<String> suggested = const ['h-prefer'];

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

  @override
  Future<List<JamTopic>> loadJamTopics() async => const [
    JamTopic(id: 'nature-season', category: 'nature', title: 'Mùa bạn thích nhất'),
  ];

  @override
  Future<JamSession> startJam({String? topicId}) async {
    if (startError != null) throw startError!;
    return JamSession.fromJson(sessionJson);
  }

  @override
  Future<JamLiveResult> sendJamChunk(JamSession session, int sequence, Uint8List pcm16) async {
    liveSequences.add(sequence);
    return JamLiveResult(
      sequence: sequence,
      text: 'My favourite season is autumn',
      usedHintIds: const [],
      suggestedHintIds: suggested,
    );
  }

  @override
  Future<JamReport> finishJam(JamSession session, Uint8List pcm16) async {
    finishes++;
    return JamReport.fromJson(reportJson);
  }
}

class FakeSegmentPlayer implements SegmentPlayer {
  final List<(int, int)> played = [];
  int pauses = 0;

  @override
  Widget buildHost() => const SizedBox.expand();

  @override
  Stream<bool> get playing => const Stream.empty();

  @override
  Future<void> play(int startMs, int endMs) async => played.add((startMs, endMs));

  @override
  Future<void> pause() async => pauses++;

  @override
  Future<void> dispose() async {}
}
