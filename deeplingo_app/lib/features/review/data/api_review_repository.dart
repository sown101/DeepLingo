import '../../../core/api/api_client.dart';
import '../../../core/cache/read_cache.dart';
import '../../shared/activity/data/api_activity_attempt_repository.dart';
import '../../shared/activity/data/pending_attempt_store.dart';
import '../../shared/activity/domain/activity_attempt_repository.dart';
import '../domain/review_models.dart';
import '../domain/review_repository.dart';

class ApiReviewRepository implements ReviewRepository, PendingAttemptRecovery {
  ApiReviewRepository(
    this._api, {
    required PendingAttemptStore pending,
    this._cache,
  }) : _attempts = ApiActivityAttemptRepository(_api, pending: pending) {
    _attempts.setContext('review');
  }

  final ApiClient _api;
  final ReadCache? _cache;
  final ApiActivityAttemptRepository _attempts;

  static String _previewKey(int maxItems) => 'review.preview.$maxItems';

  @override
  Future<RecoveredActivityAttempt?> recoverPending() =>
      _attempts.recoverPending();

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) {
    Future<ReviewQueuePreview> load() async => _decode(
      await _api.get(
        '/learner/me/review-queue',
        query: {'max_items': '$maxItems'},
      ),
      ReviewQueuePreview.fromJson,
    );
    return _cache?.fetch(_previewKey(maxItems), load) ?? load();
  }

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) =>
      _cache?.peek<ReviewQueuePreview>(_previewKey(maxItems));

  @override
  Future<ReviewSessionSnapshot> startOrResume({int maxItems = 10}) async {
    final snapshot = _decode(
      await _api.post(
        '/learner/me/review-sessions',
        body: {'max_items': maxItems},
      ),
      ReviewSessionSnapshot.fromJson,
    );
    _attempts.setContext('review', snapshot.sessionId ?? '');
    return snapshot;
  }

  @override
  Future<ReviewSessionSnapshot> getSessionState(String sessionId) async =>
      _decode(
        await _api.get('/learner/me/review-sessions/$sessionId'),
        ReviewSessionSnapshot.fromJson,
      );

  @override
  Future<ReviewSessionSnapshot> getNextActivity(String sessionId) async =>
      _decode(
        await _api.get('/learner/me/review-sessions/$sessionId/next'),
        ReviewSessionSnapshot.fromJson,
      );

  @override
  Future<AttemptReceipt> submitAttempt(
    String sessionActivityId,
    ReviewAnswer answer,
  ) => _attempts.submitAttempt(sessionActivityId, answer);

  @override
  Future<ReviewAssessmentFeedback> assessAttempt(String attemptId) async =>
      _attempts.assessAttempt(attemptId);

  T _decode<T>(
    Object? response,
    T Function(Map<String, Object?> json) decode,
  ) => decodeReviewResponse(() {
    if (response is! Map) {
      throw const FormatException('Expected an object');
    }
    return decode(Map<String, Object?>.from(response));
  });
}
