import '../../shared/activity/domain/activity_attempt_repository.dart';
import 'learning_session_models.dart';

abstract interface class LearningSessionRepository
    implements ActivityAttemptRepository {
  Future<LearningSessionSummary> startOrResumeVideoSession(
    String libraryItemId,
  );

  Future<LearningSessionNext> loadNext(String sessionId);
}
