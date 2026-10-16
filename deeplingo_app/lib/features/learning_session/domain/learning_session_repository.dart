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

  /// ADR-020 section 7: one "choose the meaning" question on a saved word's example
  /// sentence. The app sends the word id only; the server picks the example and options.
  Future<LearningSessionSummary> startExamplePractice(String conceptId);

  Future<LearningSessionNext> loadNext(String sessionId);
}
