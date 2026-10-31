import '../../../core/errors/app_failure.dart';

class PlayableVideo {
  const PlayableVideo({
    required this.libraryItemId,
    required this.externalVideoId,
    required this.title,
    required this.languageCode,
    this.durationMs,
  });
  final String libraryItemId;
  final String externalVideoId;
  final String title;
  final String languageCode;
  final int? durationMs;

  factory PlayableVideo.fromJson(Map<String, Object?> json) {
    final id = requiredText(json, 'external_video_id');
    if (json['provider'] != 'youtube' ||
        !RegExp(r'^[A-Za-z0-9_-]{11}$').hasMatch(id)) {
      throw const FormatException('Unsupported media');
    }
    final duration = json['duration_ms'];
    if (duration != null && (duration is! int || duration < 0)) {
      throw const FormatException('Invalid duration');
    }
    return PlayableVideo(
      libraryItemId: requiredText(json, 'library_item_id'),
      externalVideoId: id,
      title: requiredText(json, 'title'),
      languageCode: requiredText(json, 'language_code'),
      durationMs: duration as int?,
    );
  }
}

class TranscriptSegmentView {
  const TranscriptSegmentView({
    required this.id,
    required this.sequence,
    required this.text,
    required this.startMs,
    required this.endMs,
    this.translation,
    this.romanization,
    this.learningObjects = const [],
  });
  final String id;
  final int sequence;
  final String text;
  final int startMs;
  final int endMs;
  final String? translation;
  final String? romanization;
  final List<TranscriptOccurrence> learningObjects;

  factory TranscriptSegmentView.fromJson(Map<String, Object?> json) {
    final start = json['start_ms'];
    final end = json['end_ms'];
    final sequence = json['sequence'];
    if (start is! int ||
        end is! int ||
        start < 0 ||
        end <= start ||
        sequence is! int ||
        sequence < 1) {
      throw const FormatException('Invalid segment timing');
    }
    String? translation;
    if (json['translation'] case final value?) {
      final object = videoObject(value);
      requiredText(object, 'language_code');
      translation = requiredText(object, 'text');
    }
    final romanizations = json['romanizations'];
    if (romanizations is! List) {
      throw const FormatException('Invalid romanizations');
    }
    final readings = <String>[];
    for (final value in romanizations) {
      final object = videoObject(value);
      requiredText(object, 'system');
      readings.add(requiredText(object, 'text'));
    }
    final text = requiredText(json, 'text');
    final codepointCount = text.runes.length;
    final occurrences = <TranscriptOccurrence>[];
    final rawOccurrences = json['learning_objects'];
    if (rawOccurrences is List) {
      for (final value in rawOccurrences) {
        try {
          final item = TranscriptOccurrence.fromJson(videoObject(value));
          if (item.endCodepoint <= codepointCount) occurrences.add(item);
        } catch (_) {
          // A malformed annotation cannot invalidate the playable transcript.
        }
      }
    }
    occurrences.sort((a, b) {
      final start = a.startCodepoint.compareTo(b.startCodepoint);
      if (start != 0) return start;
      final end = a.endCodepoint.compareTo(b.endCodepoint);
      return end != 0 ? end : a.learningObjectId.compareTo(b.learningObjectId);
    });
    return TranscriptSegmentView(
      id: requiredText(json, 'segment_id'),
      sequence: sequence,
      text: text,
      startMs: start,
      endMs: end,
      translation: translation,
      romanization: readings.isEmpty ? null : readings.first,
      learningObjects: List.unmodifiable(occurrences),
    );
  }
}

class TranscriptOccurrence {
  const TranscriptOccurrence({
    required this.learningObjectId,
    required this.startCodepoint,
    required this.endCodepoint,
    this.grammarKey,
  });

  final String learningObjectId;
  final int startCodepoint;
  final int endCodepoint;

  /// Set when the span is a grammar pattern rather than vocabulary.
  final String? grammarKey;

  factory TranscriptOccurrence.fromJson(Map<String, Object?> json) {
    final start = json['start_codepoint'];
    final end = json['end_codepoint'];
    if (start is! int || end is! int || start < 0 || end <= start) {
      throw const FormatException('Invalid occurrence offsets');
    }
    return TranscriptOccurrence(
      learningObjectId: requiredText(json, 'learning_object_id'),
      startCodepoint: start,
      endCodepoint: end,
      grammarKey: switch (json['grammar_key']) {
        final String key when key.isNotEmpty => key,
        _ => null,
      },
    );
  }
}

class VideoTranscript {
  VideoTranscript({
    required this.libraryItemId,
    required List<TranscriptSegmentView> segments,
    this.languageCode = '',
  }) : segments = List.unmodifiable(segments);
  final String libraryItemId;

  /// Transcript language; Chinese, Japanese and Thai are looked up per character.
  final String languageCode;
  bool get isUnspaced => const {'zh', 'ja', 'th'}.contains(languageCode);
  final List<TranscriptSegmentView> segments;
  bool get hasTranslation =>
      segments.any((segment) => segment.translation != null);
  bool get hasRomanization =>
      segments.any((segment) => segment.romanization != null);

  factory VideoTranscript.fromJson(Map<String, Object?> json) {
    final raw = json['segments'];
    if (raw is! List || raw.isEmpty) {
      throw const FormatException('Transcript unavailable');
    }
    final languageCode = requiredText(json, 'language_code');
    final segments = raw
        .map((value) => TranscriptSegmentView.fromJson(videoObject(value)))
        .toList();
    segments.sort((a, b) {
      final time = a.startMs.compareTo(b.startMs);
      return time == 0 ? a.sequence.compareTo(b.sequence) : time;
    });
    if (segments.map((segment) => segment.id).toSet().length !=
        segments.length) {
      throw const FormatException('Duplicate segment identity');
    }
    return VideoTranscript(
      libraryItemId: requiredText(json, 'library_item_id'),
      segments: segments,
      languageCode: languageCode,
    );
  }
}

String requiredText(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

Map<String, Object?> videoObject(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}

T decodeVideo<T>(T Function() decode) {
  try {
    return decode();
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid video response');
  }
}
