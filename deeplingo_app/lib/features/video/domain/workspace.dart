import 'video_models.dart';

/// Where the learner is in one Library video: the saved watch position and the study part.
/// The server resolves the part against its current transcript; the app only selects segment ids.
enum RegionPreparationState {
  pending,
  processing,
  ready,
  noContent,
  failed,
  budgetExhausted,
  transcriptUnavailable,
  regionUnavailable,
  unavailable,
  busy;

  static RegionPreparationState parse(Object? value) => switch (value) {
    'pending' => pending,
    'processing' => processing,
    'ready' => ready,
    'no_content' => noContent,
    'failed' => failed,
    'budget_exhausted' => budgetExhausted,
    'transcript_unavailable' => transcriptUnavailable,
    'region_unavailable' => regionUnavailable,
    'unavailable' => unavailable,
    'busy' => busy,
    _ => throw const FormatException('Invalid preparation status'),
  };
}

/// Readiness of the part's learning content, prepared once on the server.
class RegionPreparation {
  const RegionPreparation({
    required this.status,
    required this.usableCount,
    required this.retryable,
    this.resetAt,
    this.questionsStatus,
  });

  final RegionPreparationState status;
  final int usableCount;
  final bool retryable;
  final DateTime? resetAt;

  /// `ready`, `none` or `failed`; null until the part's questions are prepared.
  final String? questionsStatus;

  /// Still being prepared: worth reading again shortly.
  bool get inProgress =>
      status == RegionPreparationState.pending ||
      status == RegionPreparationState.processing;

  factory RegionPreparation.fromJson(Map<String, Object?> json) {
    final retryable = json['retryable'];
    final reset = json['reset_at'];
    final questions = json['questions_status'];
    if (retryable is! bool ||
        (reset != null &&
            (reset is! String || DateTime.tryParse(reset) == null)) ||
        (questions != null &&
            questions != 'ready' &&
            questions != 'none' &&
            questions != 'failed')) {
      throw const FormatException('Invalid preparation');
    }
    return RegionPreparation(
      status: RegionPreparationState.parse(json['status']),
      usableCount: _int(json['usable_count'], 0),
      retryable: retryable,
      resetAt: reset == null ? null : DateTime.parse(reset as String),
      questionsStatus: questions as String?,
    );
  }
}

class StudyRegion {
  const StudyRegion({
    required this.transcriptId,
    required this.startSegmentId,
    required this.endSegmentId,
    required this.startMs,
    required this.endMs,
    required this.segmentCount,
    this.preparation,
  });

  final String transcriptId;
  final String startSegmentId;
  final String endSegmentId;
  final int startMs;
  final int endMs;
  final int segmentCount;
  final RegionPreparation? preparation;

  factory StudyRegion.fromJson(Map<String, Object?> json) {
    final startMs = _int(json['start_ms'], 0);
    final endMs = _int(json['end_ms'], 1);
    if (endMs <= startMs) throw const FormatException('Invalid study part');
    final preparation = json['preparation'];
    return StudyRegion(
      transcriptId: _uuid(json['transcript_id']),
      startSegmentId: _uuid(json['start_segment_id']),
      endSegmentId: _uuid(json['end_segment_id']),
      startMs: startMs,
      endMs: endMs,
      segmentCount: _int(json['segment_count'], 1),
      preparation: preparation == null
          ? null
          : RegionPreparation.fromJson(_object(preparation)),
    );
  }
}

class VideoWorkspace {
  const VideoWorkspace({
    required this.libraryItemId,
    required this.positionMs,
    required this.region,
  });

  final String libraryItemId;
  final int? positionMs;
  final StudyRegion? region;

  /// A response for another Library item is never applied to this one.
  factory VideoWorkspace.fromJson(Object? raw, String libraryItemId) {
    final json = _object(raw);
    final id = _uuid(json['library_item_id']);
    if (id.toLowerCase() != libraryItemId.toLowerCase()) {
      throw const FormatException('Wrong item');
    }
    final position = json['position_ms'];
    final region = json['region'];
    return VideoWorkspace(
      libraryItemId: id,
      positionMs: position == null ? null : _int(position, 0),
      region: region == null ? null : StudyRegion.fromJson(_object(region)),
    );
  }
}

/// The part's sentences in display order; empty when this transcript does not hold it.
List<TranscriptSegmentView> regionSegments(
  List<TranscriptSegmentView> segments,
  StudyRegion? region,
) {
  if (region == null) return const [];
  final start = segments.indexWhere((s) => s.id == region.startSegmentId);
  final end = segments.indexWhere((s) => s.id == region.endSegmentId);
  return start >= 0 && end >= start
      ? segments.sublist(start, end + 1)
      : const [];
}

String formatClock(int milliseconds) {
  final total = (milliseconds < 0 ? 0 : milliseconds) ~/ 1000;
  final hours = total ~/ 3600;
  final minutes = (total % 3600) ~/ 60;
  final seconds = (total % 60).toString().padLeft(2, '0');
  return hours > 0
      ? '$hours:${minutes.toString().padLeft(2, '0')}:$seconds'
      : '${minutes.toString().padLeft(2, '0')}:$seconds';
}

final _uuidPattern = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);

String _uuid(Object? value) {
  if (value is! String || !_uuidPattern.hasMatch(value)) {
    throw const FormatException('Invalid id');
  }
  return value;
}

int _int(Object? value, int min) {
  if (value is! int || value < min) {
    throw const FormatException('Invalid number');
  }
  return value;
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}
