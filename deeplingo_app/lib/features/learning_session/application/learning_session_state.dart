import '../../../core/errors/app_failure.dart';
import '../../shared/activity/domain/activity_execution.dart';
import '../../shared/activity/domain/activity_feedback.dart';

enum LearningSessionStage {
  idle,
  starting,
  loadingNext,
  ready,
  submittingAttempt,
  assessing,
  showingFeedback,
  completed,
  unsupportedActivity,
  error,
}

enum LearningSessionRetryAction { start, loadNext, assess, reconcile }

class LearningSessionState {
  const LearningSessionState({
    required this.stage,
    this.libraryItemId,
    this.sessionId,
    this.sessionCreated,
    this.activityCount = 0,
    this.completedCount = 0,
    this.activity,
    this.feedback,
    this.failure,
    this.retryAction,
    this.attemptOutcomeUnknown = false,
    this.known,
  });

  const LearningSessionState.idle() : this(stage: LearningSessionStage.idle);

  final LearningSessionStage stage;
  final String? libraryItemId;
  final String? sessionId;
  final bool? sessionCreated;
  final int activityCount;
  final int completedCount;
  final ActivityExecution? activity;
  final ActivityAssessmentFeedback? feedback;
  final AppFailure? failure;
  final LearningSessionRetryAction? retryAction;
  final bool attemptOutcomeUnknown;

  /// Known checks only: whether the finished check marked the word known.
  final bool? known;

  bool get canSubmit =>
      stage == LearningSessionStage.ready &&
      activity != null &&
      activity is! UnknownActivity;
}
