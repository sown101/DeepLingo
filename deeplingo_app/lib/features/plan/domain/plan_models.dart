import '../../../core/errors/app_failure.dart';

/// Daily study plan (ADR-021 G1). The backend chooses the proposals and their
/// order; the app shows them, records the learner's choice and opens the
/// existing screen for an accepted one.
enum PlanItemKind { review, conversation, videoPractice, myWords, addVideo }

enum PlanItemStatus { open, accepted, dismissed }

enum PlanCompanionEntry { video, review, home }

class PlanItem {
  const PlanItem({
    required this.id,
    required this.kind,
    required this.status,
    required this.minutes,
    required this.reason,
    this.itemCount,
    this.libraryItemId,
    this.videoTitle,
    this.companionEntry,
  });

  final String id;
  final PlanItemKind kind;
  final PlanItemStatus status;
  final int minutes;
  final String reason;
  final int? itemCount;
  final String? libraryItemId;
  final String? videoTitle;
  final PlanCompanionEntry? companionEntry;

  factory PlanItem.fromJson(Map<String, Object?> json) {
    final kind = _kinds[_text(json, 'kind')];
    final status = _statuses[_text(json, 'status')];
    if (kind == null || status == null) {
      throw const FormatException('Invalid plan item');
    }
    final library = json['library_item_id'] == null
        ? null
        : _uuid(json, 'library_item_id');
    final entryName = json['companion_entry'] == null
        ? null
        : _text(json, 'companion_entry');
    final entry = entryName == null ? null : _entries[entryName];
    if (entryName != null && entry == null) {
      throw const FormatException('Invalid companion entry');
    }
    // Same shape rules as the backend: a conversation names its entry, and a
    // video target always comes with the learner's library item.
    if ((kind == PlanItemKind.conversation) != (entry != null)) {
      throw const FormatException('Invalid conversation entry');
    }
    final needsVideo =
        kind == PlanItemKind.videoPractice || entry == PlanCompanionEntry.video;
    if (needsVideo != (library != null)) {
      throw const FormatException('Invalid video target');
    }
    final minutes = _int(json, 'minutes');
    if (minutes < 1) throw const FormatException('Invalid minutes');
    return PlanItem(
      id: _uuid(json, 'id'),
      kind: kind,
      status: status,
      minutes: minutes,
      reason: _text(json, 'reason'),
      itemCount: json['item_count'] == null ? null : _int(json, 'item_count'),
      libraryItemId: library,
      videoTitle: json['video_title'] == null
          ? null
          : _text(json, 'video_title'),
      companionEntry: entry,
    );
  }

  PlanItem withStatus(PlanItemStatus value) => PlanItem(
    id: id,
    kind: kind,
    status: value,
    minutes: minutes,
    reason: reason,
    itemCount: itemCount,
    libraryItemId: libraryItemId,
    videoTitle: videoTitle,
    companionEntry: companionEntry,
  );
}

class StudyPlan {
  const StudyPlan({
    required this.planId,
    required this.day,
    required this.languageCode,
    required this.intro,
    required this.items,
  });

  final String planId;
  final String day;
  final String languageCode;
  final String intro;
  final List<PlanItem> items;

  StudyPlan replacing(PlanItem item) => StudyPlan(
    planId: planId,
    day: day,
    languageCode: languageCode,
    intro: intro,
    items: [for (final other in items) other.id == item.id ? item : other],
  );
}

StudyPlan decodeStudyPlan(Object? value) {
  try {
    final json = _object(value);
    final day = _text(json, 'day');
    if (!_day.hasMatch(day)) throw const FormatException('Invalid day');
    final items = json['items'];
    if (items is! List) throw const FormatException('Invalid items');
    return StudyPlan(
      planId: _uuid(json, 'plan_id'),
      day: day,
      languageCode: _text(json, 'language_code'),
      intro: _text(json, 'intro'),
      items: [for (final item in items) PlanItem.fromJson(_object(item))],
    );
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid study plan response');
  }
}

PlanItem decodePlanItem(Object? value) {
  try {
    return PlanItem.fromJson(_object(value));
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid study plan response');
  }
}

/// The learner's local calendar date, which names today's plan.
String localDay([DateTime? now]) {
  final date = now ?? DateTime.now();
  String pad(int value) => value.toString().padLeft(2, '0');
  return '${date.year}-${pad(date.month)}-${pad(date.day)}';
}

const _kinds = {
  'review': PlanItemKind.review,
  'conversation': PlanItemKind.conversation,
  'video_practice': PlanItemKind.videoPractice,
  'my_words': PlanItemKind.myWords,
  'add_video': PlanItemKind.addVideo,
};
const _statuses = {
  'open': PlanItemStatus.open,
  'accepted': PlanItemStatus.accepted,
  'dismissed': PlanItemStatus.dismissed,
};
const _entries = {
  'video': PlanCompanionEntry.video,
  'review': PlanCompanionEntry.review,
  'home': PlanCompanionEntry.home,
};
final _uuidPattern = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
final _day = RegExp(r'^\d{4}-\d{2}-\d{2}$');

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}

String _text(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String _uuid(Map<String, Object?> json, String key) {
  final value = _text(json, key);
  if (!_uuidPattern.hasMatch(value)) throw FormatException('Invalid $key');
  return value;
}

int _int(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! int || value < 0) throw FormatException('Invalid $key');
  return value;
}
