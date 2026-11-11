import '../../../core/errors/app_failure.dart';

enum VideoProcessingStatus {
  pending,
  processing,
  ready,
  failed,
  unknown;

  static VideoProcessingStatus fromJson(Object? value) {
    if (value is! String) {
      throw const FormatException('Invalid video processing status');
    }
    return switch (value) {
      'pending' => VideoProcessingStatus.pending,
      'processing' => VideoProcessingStatus.processing,
      'ready' => VideoProcessingStatus.ready,
      'failed' => VideoProcessingStatus.failed,
      _ => VideoProcessingStatus.unknown,
    };
  }

  bool get isProcessing =>
      this == VideoProcessingStatus.pending ||
      this == VideoProcessingStatus.processing;

  bool get isTerminal =>
      this == VideoProcessingStatus.ready ||
      this == VideoProcessingStatus.failed ||
      this == VideoProcessingStatus.unknown;
}

enum LearningPreparationStatus {
  notStarted,
  processing,
  ready,
  noContent,
  failed,
  unknown;

  static LearningPreparationStatus fromJson(Object? value) {
    if (value is! String) return LearningPreparationStatus.unknown;
    return switch (value) {
      'not_started' => LearningPreparationStatus.notStarted,
      'processing' => LearningPreparationStatus.processing,
      'ready' => LearningPreparationStatus.ready,
      'no_content' => LearningPreparationStatus.noContent,
      'failed' => LearningPreparationStatus.failed,
      _ => LearningPreparationStatus.unknown,
    };
  }
}

class LibraryVideoFailure {
  const LibraryVideoFailure({required this.code, required this.retryable});

  final String code;
  final bool retryable;

  factory LibraryVideoFailure.fromJson(Map<String, Object?> json) =>
      LibraryVideoFailure(
        code: _requiredString(json, 'code'),
        retryable: _requiredBool(json, 'retryable'),
      );

  String get displayMessage => switch (code) {
    'invalid_video_url' => 'This YouTube link is not valid.',
    'video_unavailable' => 'This video is unavailable.',
    'transcript_unavailable' => 'This video does not have a usable transcript.',
    'unsupported_content' => 'This video is not supported yet.',
    _ => 'We could not prepare this video. Please try again later.',
  };
}

class LibraryVideoSummary {
  const LibraryVideoSummary({
    required this.libraryItemId,
    required this.videoId,
    required this.title,
    required this.source,
    required this.processingStatus,
    this.learningStatus = LearningPreparationStatus.notStarted,
    this.learningObjectCount,
    required this.languageCode,
    required this.addedAt,
    this.thumbnailUrl,
    this.durationMs,
    this.failure,
  });

  final String libraryItemId;
  final String videoId;
  final String title;
  final String? thumbnailUrl;
  final int? durationMs;
  final String source;
  final VideoProcessingStatus processingStatus;
  final LearningPreparationStatus learningStatus;
  final int? learningObjectCount;
  final String languageCode;
  final DateTime addedAt;
  final LibraryVideoFailure? failure;

  factory LibraryVideoSummary.fromJson(
    Map<String, Object?> json,
  ) => LibraryVideoSummary(
    libraryItemId: _requiredString(json, 'library_item_id'),
    videoId: _requiredString(json, 'video_id'),
    title: _requiredString(json, 'title'),
    thumbnailUrl: _optionalString(json, 'thumbnail_url'),
    durationMs: _optionalNonNegativeInt(json, 'duration_ms'),
    source: _requiredString(json, 'source'),
    processingStatus: VideoProcessingStatus.fromJson(json['processing_status']),
    learningStatus: LearningPreparationStatus.fromJson(
      json['learning_status'] ?? 'not_started',
    ),
    learningObjectCount: _optionalNonNegativeInt(json, 'learning_object_count'),
    languageCode: _requiredString(json, 'language_code'),
    addedAt: _requiredDateTime(json, 'added_at'),
    failure: _optionalFailure(json['failure']),
  );
}

class LibraryVideoDetail extends LibraryVideoSummary {
  const LibraryVideoDetail({
    required super.libraryItemId,
    required super.videoId,
    required super.title,
    required super.source,
    required super.processingStatus,
    super.learningStatus,
    super.learningObjectCount,
    required super.languageCode,
    required super.addedAt,
    required this.transcriptAvailable,
    super.thumbnailUrl,
    super.durationMs,
    super.failure,
    this.description,
  });

  final String? description;
  final bool transcriptAvailable;

  factory LibraryVideoDetail.fromJson(
    Map<String, Object?> json,
  ) => LibraryVideoDetail(
    libraryItemId: _requiredString(json, 'library_item_id'),
    videoId: _requiredString(json, 'video_id'),
    title: _requiredString(json, 'title'),
    thumbnailUrl: _optionalString(json, 'thumbnail_url'),
    durationMs: _optionalNonNegativeInt(json, 'duration_ms'),
    source: _requiredString(json, 'source'),
    processingStatus: VideoProcessingStatus.fromJson(json['processing_status']),
    learningStatus: LearningPreparationStatus.fromJson(
      json['learning_status'] ?? 'not_started',
    ),
    learningObjectCount: _optionalNonNegativeInt(json, 'learning_object_count'),
    languageCode: _requiredString(json, 'language_code'),
    addedAt: _requiredDateTime(json, 'added_at'),
    failure: _optionalFailure(json['failure']),
    description: _optionalString(json, 'description'),
    transcriptAvailable: _requiredBool(json, 'transcript_available'),
  );
}

enum LibraryImportCommandStatus { accepted, reused, retryAccepted }

class LibraryVideoImportResult {
  const LibraryVideoImportResult({
    required this.commandStatus,
    required this.item,
  });

  final LibraryImportCommandStatus commandStatus;
  final LibraryVideoDetail item;

  factory LibraryVideoImportResult.fromJson(Map<String, Object?> json) {
    final commandStatus = switch (json['command_status']) {
      'accepted' => LibraryImportCommandStatus.accepted,
      'reused' => LibraryImportCommandStatus.reused,
      'retry_accepted' => LibraryImportCommandStatus.retryAccepted,
      _ => throw const FormatException('Invalid import command status'),
    };
    final item = json['item'];
    if (item is! Map) throw const FormatException('Invalid imported item');
    return LibraryVideoImportResult(
      commandStatus: commandStatus,
      item: LibraryVideoDetail.fromJson(Map<String, Object?>.from(item)),
    );
  }
}

String _requiredString(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String? _optionalString(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! String) throw FormatException('Invalid $key');
  return value;
}

int? _optionalNonNegativeInt(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! int || value < 0) throw FormatException('Invalid $key');
  return value;
}

bool _requiredBool(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! bool) throw FormatException('Invalid $key');
  return value;
}

DateTime _requiredDateTime(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String) throw FormatException('Invalid $key');
  final parsed = DateTime.tryParse(value);
  if (parsed == null) throw FormatException('Invalid $key');
  return parsed;
}

LibraryVideoFailure? _optionalFailure(Object? value) {
  if (value == null) return null;
  if (value is! Map) throw const FormatException('Invalid failure');
  return LibraryVideoFailure.fromJson(Map<String, Object?>.from(value));
}

T decodeLibraryResponse<T>(T Function() decode) {
  try {
    return decode();
  } on AppFailure {
    rethrow;
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid Library response');
  }
}

enum VideoCoverageLabel { suitable, challenging, hard }

class VideoCoverage {
  const VideoCoverage(this.label, this.fraction);

  final VideoCoverageLabel label;
  final double fraction;
}
