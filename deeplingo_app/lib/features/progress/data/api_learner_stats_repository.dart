import '../../../core/api/api_client.dart';
import '../../review/domain/review_forecast.dart';
import '../domain/learner_stats.dart';

/// Minutes east of UTC on this device, used only to bucket days for display.
String _utcOffsetMinutes() =>
    DateTime.now().timeZoneOffset.inMinutes.toString();

class ApiLearnerStatsRepository
    implements
        LearnerStatsRepository,
        ReviewForecastRepository,
        PronunciationProgressRepository {
  const ApiLearnerStatsRepository(this._api);

  final ApiClient _api;

  @override
  Future<ActivityCalendar> loadActivityCalendar({int days = 84}) async =>
      decodeActivityCalendar(
        await _api.get(
          '/learner/me/activity-calendar',
          query: {'days': '$days', 'utc_offset_minutes': _utcOffsetMinutes()},
        ),
      );

  @override
  Future<List<PronunciationDay>> loadPronunciation(String language) async =>
      decodePronunciationProgress(
        await _api.get(
          '/learner/me/progress/pronunciation',
          query: {'language': language},
        ),
      );

  @override
  Future<ReviewForecast> loadForecast({int days = 7}) async =>
      decodeReviewForecast(
        await _api.get(
          '/learner/me/review-forecast',
          query: {'days': '$days', 'utc_offset_minutes': _utcOffsetMinutes()},
        ),
      );
}
