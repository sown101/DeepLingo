import '../../../core/errors/app_failure.dart';

/// Read-only projection of scheduled review due dates (backend
/// `/learner/me/review-forecast`). Display only; never drives a session.

enum ForecastReviewMode {
  conceptToMeaning('concept_to_meaning'),
  meaningToConcept('meaning_to_concept'),
  audioToText('audio_to_text'),
  textToMeaning('text_to_meaning'),
  productionPrompt('production_prompt'),
  shadowingPrompt('shadowing_prompt');

  const ForecastReviewMode(this.wire);
  final String wire;

  static ForecastReviewMode parse(Object? value) => values.firstWhere(
    (mode) => mode.wire == value,
    orElse: () => throw const FormatException('Unsupported review mode'),
  );
}

class ForecastDay {
  const ForecastDay({required this.date, required this.due});

  final DateTime date;
  final int due;
}

class ForecastModeCount {
  const ForecastModeCount({required this.mode, required this.due});

  final ForecastReviewMode mode;
  final int due;
}

class ReviewForecast {
  const ReviewForecast({
    required this.dueNow,
    required this.days,
    required this.dueNowByMode,
  });

  final int dueNow;
  final List<ForecastDay> days;
  final List<ForecastModeCount> dueNowByMode;
}

abstract interface class ReviewForecastRepository {
  Future<ReviewForecast> loadForecast({int days = 7});
}

final _dateRe = RegExp(r'^\d{4}-\d{2}-\d{2}$');

ReviewForecast decodeReviewForecast(Object? response) {
  try {
    if (response is! Map) throw const FormatException('Expected object');
    final json = Map<String, Object?>.from(response);
    final rawDays = json['days'];
    final rawModes = json['due_now_by_mode'];
    final dueNow = json['due_now'];
    if (rawDays is! List || rawModes is! List || dueNow is! int || dueNow < 0) {
      throw const FormatException('Invalid forecast');
    }
    final days = [
      for (final item in rawDays) _day(Map<String, Object?>.from(item as Map)),
    ];
    final modes = [
      for (final item in rawModes)
        _mode(Map<String, Object?>.from(item as Map)),
    ];
    if (modes.fold<int>(0, (sum, m) => sum + m.due) != dueNow) {
      throw const FormatException('Inconsistent forecast');
    }
    return ReviewForecast(
      dueNow: dueNow,
      days: List.unmodifiable(days),
      dueNowByMode: List.unmodifiable(modes),
    );
  } catch (_) {
    throw const UnknownFailure();
  }
}

ForecastDay _day(Map<String, Object?> json) {
  final date = json['date'];
  final due = json['due'];
  if (date is! String || !_dateRe.hasMatch(date) || due is! int || due < 0) {
    throw const FormatException('Invalid forecast day');
  }
  return ForecastDay(date: DateTime.parse(date), due: due);
}

ForecastModeCount _mode(Map<String, Object?> json) {
  final due = json['due'];
  if (due is! int || due < 0) throw const FormatException('Invalid mode count');
  return ForecastModeCount(
    mode: ForecastReviewMode.parse(json['review_mode']),
    due: due,
  );
}
