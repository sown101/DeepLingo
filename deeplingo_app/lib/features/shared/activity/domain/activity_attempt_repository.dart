import 'activity_feedback.dart';
import 'activity_execution.dart';

class RecoveredActivityAttempt {
  const RecoveredActivityAttempt({
    required this.activity,
    required this.receipt,
    required this.sessionId,
  });
  final ActivityExecution activity;
  final ActivityAttemptReceipt receipt;
  final String sessionId;
}

abstract interface class PendingAttemptRecovery {
  Future<RecoveredActivityAttempt?> recoverPending();
}

abstract interface class ActivityAttemptRepository {
  Future<ActivityAttemptReceipt> submitAttempt(
    String sessionActivityId,
    ActivityAnswer answer,
  );

  Future<ActivityAssessmentFeedback> assessAttempt(String attemptId);
}
