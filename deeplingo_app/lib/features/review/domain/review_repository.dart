import 'review_models.dart';

/// The queue preview counts at most `maxItems` selected items, so a preview of
/// one item can never say more than one. Screens that show a count ask for this
/// cap and show "20+" at it; the backend study plan uses the same cap.
const reviewCountCap = 20;

String reviewCountText(int count) =>
    count >= reviewCountCap ? '$reviewCountCap+' : '$count';

abstract interface class ReviewRepository {
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10});

  /// Last loaded preview for immediate display while [previewQueue] revalidates.
  ReviewQueuePreview? cachedPreview({int maxItems = 10});
  Future<ReviewSessionSnapshot> startOrResume({int maxItems = 10});
  Future<ReviewSessionSnapshot> getSessionState(String sessionId);
  Future<ReviewSessionSnapshot> getNextActivity(String sessionId);
  Future<AttemptReceipt> submitAttempt(
    String sessionActivityId,
    ReviewAnswer answer,
  );
  Future<ReviewAssessmentFeedback> assessAttempt(String attemptId);
}
