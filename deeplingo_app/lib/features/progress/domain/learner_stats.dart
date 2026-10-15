import '../../../core/errors/app_failure.dart';

/// Read-only learner statistics served by the backend. These are projections
/// for display; the client never computes or changes learner state from them.

class ActivityDay {
  const ActivityDay({required this.date, required this.attempts});

  final DateTime date;
  final int attempts;
}

class ActivityCalendar {
  const ActivityCalendar({
    required this.days,
    required this.activeDays,
    required this.currentStreakDays,
  });

  final List<ActivityDay> days;
  final int activeDays;
  final int currentStreakDays;
}

/// Stored ConceptMastery states (backend enum `mastery_state`).
enum MasteryState { unknown, introduced, familiar, understood, weak, mastered }

class MasteryStateCount {
  const MasteryStateCount({required this.state, required this.count});

  final MasteryState state;
  final int count;
}

class StrongConcept {
  const StrongConcept({
    required this.conceptId,
    required this.text,
    required this.languageCode,
    required this.overall,
  });

  final String conceptId;
  final String text;
  final String languageCode;
  final double overall;
}

class MasterySummary {
  const MasterySummary({
    required this.totalConcepts,
    required this.assessedConcepts,
    required this.byState,
    required this.strongest,
  });

  final int totalConcepts;
  final int assessedConcepts;
  final List<MasteryStateCount> byState;
  final List<StrongConcept> strongest;
}

abstract interface class LearnerStatsRepository {
  Future<ActivityCalendar> loadActivityCalendar({int days = 84});
  Future<MasterySummary> loadMasterySummary({int strongest = 5});
}

final _dateRe = RegExp(r'^\d{4}-\d{2}-\d{2}$');
final _uuidRe = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);

int _count(Object? value) {
  if (value is! int || value < 0) throw const FormatException('Invalid count');
  return value;
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}

DateTime _date(Object? value) {
  if (value is! String || !_dateRe.hasMatch(value)) {
    throw const FormatException('Invalid date');
  }
  return DateTime.parse(value);
}

/// Strict decoder: malformed or inconsistent responses fail closed.
ActivityCalendar decodeActivityCalendar(Object? response) {
  try {
    final json = _object(response);
    final rawDays = json['days'];
    if (rawDays is! List) throw const FormatException('Expected days');
    final days = [
      for (final item in rawDays)
        ActivityDay(
          date: _date(_object(item)['date']),
          attempts: _count(_object(item)['attempts']),
        ),
    ];
    final active = _count(json['active_days']);
    final streak = _count(json['current_streak_days']);
    if (active != days.where((d) => d.attempts > 0).length ||
        streak > days.length) {
      throw const FormatException('Inconsistent calendar');
    }
    return ActivityCalendar(
      days: List.unmodifiable(days),
      activeDays: active,
      currentStreakDays: streak,
    );
  } catch (_) {
    throw const UnknownFailure();
  }
}

MasterySummary decodeMasterySummary(Object? response) {
  try {
    final json = _object(response);
    final rawStates = json['by_state'];
    final rawStrongest = json['strongest'];
    if (rawStates is! List || rawStrongest is! List) {
      throw const FormatException('Expected lists');
    }
    final total = _count(json['total_concepts']);
    final assessed = _count(json['assessed_concepts']);
    final byState = [
      for (final item in rawStates)
        MasteryStateCount(
          state: MasteryState.values.byName(_object(item)['state'] as String),
          count: _count(_object(item)['count']),
        ),
    ];
    final strongest = [for (final item in rawStrongest) _strong(_object(item))];
    if (byState.fold<int>(0, (sum, s) => sum + s.count) != total ||
        assessed > total) {
      throw const FormatException('Inconsistent mastery summary');
    }
    return MasterySummary(
      totalConcepts: total,
      assessedConcepts: assessed,
      byState: List.unmodifiable(byState),
      strongest: List.unmodifiable(strongest),
    );
  } catch (_) {
    throw const UnknownFailure();
  }
}

StrongConcept _strong(Map<String, Object?> json) {
  final id = json['concept_id'];
  final text = json['text'];
  final language = json['language_code'];
  final overall = json['overall'];
  if (id is! String ||
      !_uuidRe.hasMatch(id) ||
      text is! String ||
      text.isEmpty ||
      language is! String ||
      language.isEmpty ||
      overall is! num ||
      !overall.isFinite ||
      overall < 0 ||
      overall > 1) {
    throw const FormatException('Invalid strong concept');
  }
  return StrongConcept(
    conceptId: id,
    text: text,
    languageCode: language,
    overall: overall.toDouble(),
  );
}
