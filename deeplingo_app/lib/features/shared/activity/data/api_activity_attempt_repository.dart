import '../../../../core/api/api_client.dart';
import '../../../../core/errors/app_failure.dart';
import '../domain/activity_attempt_repository.dart';
import '../domain/activity_execution.dart';
import '../domain/activity_feedback.dart';
import 'pending_attempt_store.dart';

/// Answers an activity in one step: the server grades the answer from its stored
/// key and stores it. The submission id is saved before the request, so a lost
/// response is recovered by sending the same id again (the server replays its
/// result). The result is kept in memory for [assessAttempt], which therefore
/// asks the server nothing.
class ApiActivityAttemptRepository
    implements ActivityAttemptRepository, PendingAttemptRecovery {
  ApiActivityAttemptRepository(this._api, {required this._pending});
  final ApiClient _api;
  final PendingAttemptStore _pending;
  final _results = <String, ActivityAssessmentFeedback>{};
  String context = 'unscoped';
  String sessionId = '';
  void setContext(String value, [String session = '']) {
    context = value;
    sessionId = session;
  }

  @override
  Future<ActivityAttemptReceipt> submitAttempt(
    String sessionActivityId,
    ActivityAnswer answer,
  ) async {
    final principal = _api.session.principalId;
    final operationContext = context;
    final item = await _pending.prepare(
      operationContext,
      sessionId,
      sessionActivityId,
      answer,
    );
    try {
      final response = await _api.post(
        '/learner/me/session-activities/$sessionActivityId/answer',
        body: {
          'raw_response': item.answer.toJson(),
          'submission_id': item.submissionId,
        },
      );
      if (_api.session.principalId != principal) {
        throw const UnauthorizedFailure();
      }
      // The answer endpoint returns the narrow feedback, without a status field.
      _results[item.submissionId] = _decode(
        response,
        (json) => ActivityAssessmentFeedback.fromJson({
          ...json,
          'status': 'assessed',
        }),
      );
    } on AppFailure catch (failure) {
      // A closed or already answered question takes no answer: nothing is left to resend.
      if (_isFinished(failure)) {
        await _pending.discard(operationContext, item.submissionId);
      }
      rethrow;
    }
    return ActivityAttemptReceipt(attemptId: item.submissionId);
  }

  @override
  Future<RecoveredActivityAttempt?> recoverPending() async {
    final operationContext = context;
    final item = await _pending.read(operationContext);
    if (item == null) return null;
    final response = await _api.get(
      '/learner/me/session-activities/${item.activityId}/execute',
    );
    if (response is! Map) throw const ActivityUnavailable();
    final activity = ActivityExecution.fromResultJson(
      Map<String, dynamic>.from(response),
    );
    if (activity.sessionActivityId != item.activityId ||
        activity is UnknownActivity) {
      throw const ActivityUnavailable();
    }
    if (context != operationContext) throw const UnauthorizedFailure();
    final receipt = await submitAttempt(item.activityId, item.answer);
    return RecoveredActivityAttempt(
      activity: activity,
      receipt: receipt,
      sessionId: item.sessionId,
    );
  }

  @override
  Future<ActivityAssessmentFeedback> assessAttempt(String attemptId) async {
    final feedback = _results.remove(attemptId);
    if (feedback == null) throw const ActivityUnavailable();
    await _pending.discard(context, attemptId);
    return feedback;
  }

  static bool _isFinished(AppFailure failure) {
    final raw = failure.detail;
    final detail = raw is Map ? raw['detail'] : null;
    return failure.statusCode == 409 &&
        (detail == 'activity_closed' || detail == 'activity_answered');
  }

  T _decode<T>(
    Object? response,
    T Function(Map<String, Object?> json) decode,
  ) => decodeActivityResponse(() {
    if (response is! Map) throw const FormatException('Expected an object');
    return decode(Map<String, Object?>.from(response));
  });
}
