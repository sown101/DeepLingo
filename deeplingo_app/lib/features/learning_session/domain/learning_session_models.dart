import '../../../core/errors/app_failure.dart';
import '../../shared/activity/domain/activity_execution.dart';

enum LearningSessionStatus { planned, active, completed, materializationFailed }

class LearningSessionSummary {
  const LearningSessionSummary({
    required this.sessionId,
    required this.sessionType,
    required this.status,
    required this.created,
    required this.activityCount,
    this.nextSessionActivityId,
  });

  final String sessionId;
  final String sessionType;
  final LearningSessionStatus status;
  final bool created;
  final int activityCount;
  final String? nextSessionActivityId;

  factory LearningSessionSummary.fromJson(Map<String, Object?> json) {
    final rawId = json['session_id'];
    final rawType = json['session_type'];
    final rawStatus = json['status'];
    final rawCreated = json['created'];
    final rawCount = json['activity_count'];
    final rawNextId = json['next_session_activity_id'];
    final status = _status(rawStatus);
    if (rawId is! String ||
        rawId.isEmpty ||
        rawType != 'practice' ||
        rawCreated is! bool ||
        rawCount is! int ||
        rawCount < 1 ||
        (rawNextId != null && rawNextId is! String)) {
      throw const FormatException('Invalid learning session start response');
    }
    return LearningSessionSummary(
      sessionId: rawId,
      sessionType: rawType as String,
      status: status,
      created: rawCreated,
      activityCount: rawCount,
      nextSessionActivityId: rawNextId as String?,
    );
  }
}

class LearningSessionNext {
  const LearningSessionNext({
    required this.sessionId,
    required this.status,
    required this.activityCount,
    required this.completedCount,
    this.currentActivity,
    this.known,
  });

  final String sessionId;
  final LearningSessionStatus status;
  final int activityCount;
  final int completedCount;
  final ActivityExecution? currentActivity;

  /// Known checks only (ADR-020): the server's decision once the check is done.
  final bool? known;

  factory LearningSessionNext.fromJson(Map<String, Object?> json) {
    final rawId = json['session_id'];
    final rawStatus = json['status'];
    final rawActivityCount = json['activity_count'];
    final rawCompletedCount = json['completed_count'];
    final rawActivity = json['current_activity'];
    final rawKnown = json['known'];
    final status = _status(rawStatus);
    if (rawKnown != null && rawKnown is! bool) {
      throw const FormatException(
        'Invalid learning session progression response',
      );
    }
    if (rawId is! String ||
        rawId.isEmpty ||
        rawActivityCount is! int ||
        rawActivityCount < 1 ||
        rawCompletedCount is! int ||
        rawCompletedCount < 0 ||
        rawCompletedCount > rawActivityCount ||
        (rawActivity != null && rawActivity is! Map)) {
      throw const FormatException(
        'Invalid learning session progression response',
      );
    }
    final current = rawActivity == null
        ? null
        : ActivityExecution.fromResultJson(
            Map<String, dynamic>.from(rawActivity as Map),
          );
    if ((status == LearningSessionStatus.active && current == null) ||
        (status != LearningSessionStatus.active && current != null)) {
      throw const FormatException(
        'Inconsistent learning session activity state',
      );
    }
    return LearningSessionNext(
      sessionId: rawId,
      status: status,
      activityCount: rawActivityCount,
      completedCount: rawCompletedCount,
      currentActivity: current,
      known: rawKnown as bool?,
    );
  }
}

LearningSessionStatus _status(Object? value) => switch (value) {
  'planned' => LearningSessionStatus.planned,
  'active' => LearningSessionStatus.active,
  'completed' => LearningSessionStatus.completed,
  'materialization_failed' => LearningSessionStatus.materializationFailed,
  _ => throw const FormatException('Invalid learning session status'),
};

String? learningSessionErrorCode(AppFailure failure) {
  final detail = failure.detail;
  if (detail is! Map) return null;
  final nested = detail['detail'];
  if (nested is Map && nested['code'] is String) {
    return nested['code'] as String;
  }
  return detail['code'] is String ? detail['code'] as String : null;
}
