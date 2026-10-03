import '../../../core/errors/app_failure.dart';
import '../domain/activity_execution.dart';
import '../domain/review_models.dart';

enum ReviewUiStage {
  idle,
  loadingSession,
  ready,
  submittingAttempt,
  assessing,
  showingFeedback,
  loadingNext,
  completed,
  error,
}

enum ReviewRetryAction { start, reloadSession, assess, next, reconcile }

enum ReviewCompletion { sessionCompleted, nothingDue }

class ReviewUiState {
  const ReviewUiState({
    required this.stage,
    this.sessionId,
    this.activity,
    this.progress = const ReviewProgress.empty(),
    this.feedback,
    this.failure,
    this.retryAction,
    this.completion,
  });

  const ReviewUiState.idle() : this(stage: ReviewUiStage.idle);

  final ReviewUiStage stage;
  final String? sessionId;
  final ActivityExecution? activity;
  final ReviewProgress progress;
  final ReviewAssessmentFeedback? feedback;
  final AppFailure? failure;
  final ReviewRetryAction? retryAction;
  final ReviewCompletion? completion;

  bool get canSubmit =>
      stage == ReviewUiStage.ready && activity is! UnknownActivity;
}
