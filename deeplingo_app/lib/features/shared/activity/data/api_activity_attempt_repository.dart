import '../../../../core/api/api_client.dart';
import '../../../../core/errors/app_failure.dart';
import '../domain/activity_attempt_repository.dart';
import '../domain/activity_execution.dart';
import '../domain/activity_feedback.dart';
import 'pending_attempt_store.dart';

class ApiActivityAttemptRepository
    implements ActivityAttemptRepository, PendingAttemptRecovery {
  ApiActivityAttemptRepository(this._api, {required this._pending});
  final ApiClient _api;
  final PendingAttemptStore _pending;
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
    if (item.attemptId != null) {
      return ActivityAttemptReceipt(attemptId: item.attemptId!);
    }
    final response = await _api.post(
      '/learner/me/session-activities/$sessionActivityId/attempts',
      body: {
        'raw_response': item.answer.toJson(),
        'submission_id': item.submissionId,
      },
    );
    if (_api.session.principalId != principal) {
      throw const UnauthorizedFailure();
    }
    final receipt = _decode(response, ActivityAttemptReceipt.fromJson);
    await _pending.receipt(
      operationContext,
      item.submissionId,
      receipt.attemptId,
    );
    return receipt;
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
    final principal = _api.session.principalId;
    final feedback = _decode(
      await _api.post('/learner/me/attempts/$attemptId/assess'),
      ActivityAssessmentFeedback.fromJson,
    );
    if (_api.session.principalId != principal) {
      throw const UnauthorizedFailure();
    }
    await _pending.complete(attemptId);
    return feedback;
  }

  T _decode<T>(
    Object? response,
    T Function(Map<String, Object?> json) decode,
  ) => decodeActivityResponse(() {
    if (response is! Map) throw const FormatException('Expected an object');
    return decode(Map<String, Object?>.from(response));
  });
}
