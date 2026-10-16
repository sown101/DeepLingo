import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../../shared/activity/data/api_activity_attempt_repository.dart';
import '../../shared/activity/data/pending_attempt_store.dart';
import '../../shared/activity/domain/activity_attempt_repository.dart';
import '../../shared/activity/domain/activity_feedback.dart';
import '../domain/learning_session_models.dart';
import '../domain/learning_session_repository.dart';

class ApiLearningSessionRepository
    implements LearningSessionRepository, PendingAttemptRecovery {
  ApiLearningSessionRepository(
    this._api, {
    required PendingAttemptStore pending,
  }) : _attempts = ApiActivityAttemptRepository(_api, pending: pending);

  final ApiClient _api;
  final ApiActivityAttemptRepository _attempts;

  @override
  Future<RecoveredActivityAttempt?> recoverPending() =>
      _attempts.recoverPending();

  @override
  Future<LearningSessionSummary> startOrResumeVideoSession(
    String libraryItemId,
  ) async {
    _attempts.setContext('practice:$libraryItemId');
    try {
      final summary = _decode(
        await _api.post(
          '/learner/me/library/videos/$libraryItemId/learning-sessions',
        ),
        LearningSessionSummary.fromJson,
      );
      _attempts.setContext('practice:$libraryItemId', summary.sessionId);
      return summary;
    } on AppFailure catch (failure) {
      switch (learningSessionErrorCode(failure)) {
        case 'learning_not_ready':
        case 'learning_language_not_ready':
          throw ServerFailure(
            statusCode: failure.statusCode,
            detail: {'code': learningSessionErrorCode(failure)},
          );
        case 'practice_unavailable':
          throw ServerFailure(
            statusCode: failure.statusCode,
            detail: {'code': 'practice_unavailable'},
          );
        default:
          rethrow;
      }
    }
  }

  @override
  Future<LearningSessionSummary> startKnownCheck(
    String libraryItemId,
    String learningObjectId,
  ) async {
    _attempts.setContext('known:$learningObjectId');
    final summary = _decode(
      await _api.post(
        '/learner/me/library/videos/$libraryItemId/known-checks',
        body: {'learning_object_id': learningObjectId},
      ),
      LearningSessionSummary.fromJson,
    );
    _attempts.setContext('known:$learningObjectId', summary.sessionId);
    return summary;
  }

  @override
  Future<LearningSessionSummary> startExamplePractice(String conceptId) async {
    _attempts.setContext('example:$conceptId');
    final summary = _decode(
      await _api.post(
        '/learner/me/words/${Uri.encodeComponent(conceptId)}/practice',
        body: const <String, Object?>{},
      ),
      LearningSessionSummary.fromJson,
    );
    _attempts.setContext('example:$conceptId', summary.sessionId);
    return summary;
  }

  @override
  Future<LearningSessionNext> loadNext(String sessionId) async => _decode(
    await _api.get('/learner/me/video-learning-sessions/$sessionId/next'),
    LearningSessionNext.fromJson,
  );

  @override
  Future<ActivityAttemptReceipt> submitAttempt(
    String sessionActivityId,
    ActivityAnswer answer,
  ) => _attempts.submitAttempt(sessionActivityId, answer);

  @override
  Future<ActivityAssessmentFeedback> assessAttempt(String attemptId) =>
      _attempts.assessAttempt(attemptId);

  T _decode<T>(
    Object? response,
    T Function(Map<String, Object?> json) decode,
  ) => decodeActivityResponse(() {
    if (response is! Map) throw const FormatException('Expected an object');
    return decode(Map<String, Object?>.from(response));
  });
}
