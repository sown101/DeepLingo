import 'review_models.dart';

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
