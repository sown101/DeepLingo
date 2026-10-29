/// Read-only projections of server word stages and derived speaking evidence.
/// Viewing these values never grades a word or changes its review schedule.
library;

const wordStageLabels = [
  'Seen',
  'Recognised',
  'Recalled',
  'Used with a hint',
  'Used on your own',
  'Durable',
];

final progressUuid = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
final _cursor = RegExp(r'^[A-Za-z0-9_-]{1,512}$');
const _wordStatuses = {'backlog', 'active', 'suspended', 'known'};
const _historyStatuses = {
  'queued',
  'processing',
  'projecting',
  'completed',
  'failed',
  'expired',
};

class ProgressWord {
  const ProgressWord({
    required this.conceptId,
    required this.languageCode,
    required this.text,
    required this.saved,
    required this.status,
    required this.rung,
    this.gloss,
    this.nextReviewAt,
  });

  final String conceptId;
  final String languageCode;
  final String text;
  final String? gloss;
  final bool saved;
  final String status;
  final int rung;
  final DateTime? nextReviewAt;

  factory ProgressWord.fromJson(Map<String, Object?> json) {
    final rung = json['rung'];
    final saved = json['saved'];
    final status = json['status'];
    final language = json['language_code'];
    if (rung is! int ||
        rung < 0 ||
        rung > 5 ||
        saved is! bool ||
        !_wordStatuses.contains(status) ||
        !{'en', 'zh'}.contains(language)) {
      throw const FormatException('Invalid word progress');
    }
    final gloss = json['gloss'];
    if (gloss != null && gloss is! String) {
      throw const FormatException('Invalid word gloss');
    }
    return ProgressWord(
      conceptId: _uuid(json['concept_id']),
      languageCode: language as String,
      text: _text(json['text']),
      gloss: gloss as String?,
      saved: saved,
      status: status as String,
      rung: rung,
      nextReviewAt: json['next_review_at'] == null
          ? null
          : _date(json['next_review_at']),
    );
  }
}

class WordProgress {
  WordProgress(List<ProgressWord> words, {DateTime? now}) {
    final when = now ?? DateTime.now();
    stages = List.generate(
      6,
      (rung) => words.where((w) => w.rung == rung).length,
    );
    due = words
        .where(
          (w) =>
              (w.status == 'active' || w.status == 'known') &&
              w.nextReviewAt != null &&
              !w.nextReviewAt!.isAfter(when),
        )
        .toList();
    toPractise = words
        .where(
          (w) =>
              w.saved &&
              w.rung < 4 &&
              (w.status == 'active' || w.status == 'backlog'),
        )
        .toList();
  }

  late final List<int> stages;
  late final List<ProgressWord> due;
  late final List<ProgressWord> toPractise;
}

class SpeakingWord {
  const SpeakingWord({required this.conceptId, required this.text});
  final String conceptId;
  final String text;
}

class SpeakingUse extends SpeakingWord {
  const SpeakingUse({
    required super.conceptId,
    required super.text,
    required this.kind,
  });
  final String kind;
}

class SpeakingHistoryItem {
  const SpeakingHistoryItem({
    required this.sessionId,
    required this.languageCode,
    required this.libraryItemId,
    required this.occurredAt,
    required this.status,
    required this.targets,
    required this.events,
  });

  final String sessionId;
  final String languageCode;
  final String? libraryItemId;
  final DateTime occurredAt;
  final String status;
  final List<SpeakingWord> targets;
  final List<SpeakingUse> events;

  bool get pending => {'queued', 'processing', 'projecting'}.contains(status);

  factory SpeakingHistoryItem.fromJson(Map<String, Object?> json) {
    final status = json['status'];
    final language = json['language_code'];
    final rawTargets = json['targets'];
    final rawEvents = json['events'];
    if (!_historyStatuses.contains(status) ||
        !json.containsKey('library_item_id') ||
        !{'en', 'zh'}.contains(language) ||
        rawTargets is! List ||
        rawTargets.length > 12 ||
        rawEvents is! List ||
        rawEvents.length > 12) {
      throw const FormatException('Invalid speaking history');
    }
    final targets = rawTargets.map((raw) {
      final row = _object(raw);
      return SpeakingWord(
        conceptId: _uuid(row['concept_id']),
        text: _text(row['text'], max: 120),
      );
    }).toList();
    final events = rawEvents.map((raw) {
      final row = _object(raw);
      final kind = row['kind'];
      if (kind != 'framed_use' && kind != 'spontaneous_use') {
        throw const FormatException('Invalid speaking use');
      }
      return SpeakingUse(
        conceptId: _uuid(row['concept_id']),
        text: _text(row['text'], max: 120),
        kind: kind as String,
      );
    }).toList();
    final ids = targets.map((w) => w.conceptId).toSet();
    if (ids.length != targets.length ||
        events.map((w) => w.conceptId).toSet().length != events.length ||
        events.any((event) => !ids.contains(event.conceptId)) ||
        (status != 'completed' && events.isNotEmpty)) {
      throw const FormatException('Inconsistent speaking evidence');
    }
    return SpeakingHistoryItem(
      sessionId: _uuid(json['session_id']),
      languageCode: language as String,
      libraryItemId: json['library_item_id'] == null
          ? null
          : _uuid(json['library_item_id']),
      occurredAt: _date(json['occurred_at']),
      status: status as String,
      targets: targets,
      events: events,
    );
  }
}

class SpeakingHistoryPage {
  const SpeakingHistoryPage({required this.sessions, required this.nextCursor});
  final List<SpeakingHistoryItem> sessions;
  final String? nextCursor;

  factory SpeakingHistoryPage.fromJson(Object? raw) {
    final page = _object(raw);
    final sessions = page['sessions'];
    final next = page['next_cursor'];
    if (sessions is! List ||
        sessions.length > 50 ||
        !page.containsKey('next_cursor') ||
        !(next == null || (next is String && _cursor.hasMatch(next)))) {
      throw const FormatException('Invalid speaking history page');
    }
    final parsed = sessions
        .map((row) => SpeakingHistoryItem.fromJson(_object(row)))
        .toList();
    if (parsed.map((item) => item.sessionId).toSet().length != parsed.length) {
      throw const FormatException('Duplicate speaking session');
    }
    return SpeakingHistoryPage(sessions: parsed, nextCursor: next as String?);
  }
}

List<ProgressWord> parseProgressWords(Object? raw, String languageCode) {
  final words = _object(raw)['words'];
  if (words is! List) throw const FormatException('Invalid words response');
  final result = words
      .map((row) => ProgressWord.fromJson(_object(row)))
      .toList();
  if (result.any((word) => word.languageCode != languageCode) ||
      result.map((word) => word.conceptId).toSet().length != result.length) {
    throw const FormatException('Inconsistent word progress');
  }
  return result;
}

abstract interface class LearningProgressRepository {
  Future<List<ProgressWord>> loadWords(String languageCode);
  Future<SpeakingHistoryPage> loadSpeakingHistory(
    String languageCode, {
    String? libraryItemId,
    String? cursor,
  });
}

Map<String, Object?> _object(Object? raw) {
  if (raw is! Map) throw const FormatException('Expected an object');
  return Map<String, Object?>.from(raw);
}

String _uuid(Object? raw) {
  if (raw is! String || !progressUuid.hasMatch(raw)) {
    throw const FormatException('Invalid progress identity');
  }
  return raw;
}

String _text(Object? raw, {int? max}) {
  if (raw is! String ||
      raw.trim().isEmpty ||
      (max != null && raw.length > max)) {
    throw const FormatException('Invalid progress text');
  }
  return raw;
}

DateTime _date(Object? raw) {
  if (raw is! String || raw.length > 64) {
    throw const FormatException('Invalid progress time');
  }
  final match = RegExp(
    r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(?:Z|([+-])(\d{2}):(\d{2}))$',
  ).firstMatch(raw);
  if (match == null) throw const FormatException('Invalid progress time');
  final parts = [
    for (var index = 1; index <= 6; index++) int.parse(match.group(index)!),
  ];
  final calendar = DateTime.utc(parts[0], parts[1], parts[2]);
  if (calendar.year != parts[0] ||
      calendar.month != parts[1] ||
      calendar.day != parts[2] ||
      parts[3] > 23 ||
      parts[4] > 59 ||
      parts[5] > 59 ||
      (match.group(7) != null &&
          (int.parse(match.group(8)!) > 23 ||
              int.parse(match.group(9)!) > 59))) {
    throw const FormatException('Invalid progress time');
  }
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) throw const FormatException('Invalid progress time');
  return parsed;
}
