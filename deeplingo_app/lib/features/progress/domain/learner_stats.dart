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

abstract interface class LearnerStatsRepository {
  Future<ActivityCalendar> loadActivityCalendar({int days = 84});
}

final _dateRe = RegExp(r'^\d{4}-\d{2}-\d{2}$');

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
