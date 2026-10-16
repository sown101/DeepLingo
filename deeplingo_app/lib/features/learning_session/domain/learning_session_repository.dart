import '../../shared/activity/domain/activity_attempt_repository.dart';
import 'learning_session_models.dart';

abstract interface class LearningSessionRepository
    implements ActivityAttemptRepository {
  Future<LearningSessionSummary> startOrResumeVideoSession(
    String libraryItemId,
  );

  /// ADR-020 "I know this": a short server-graded check on one occurrence.
  Future<LearningSessionSummary> startKnownCheck(
    String libraryItemId,
    String learningObjectId,
  );

  Future<LearningSessionNext> loadNext(String sessionId);
}
