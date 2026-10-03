import '../../../core/errors/app_failure.dart';
import 'activity_execution.dart';
import '../../shared/activity/domain/activity_feedback.dart';

export '../../shared/activity/domain/activity_feedback.dart'
    show
        ActivityAnswer,
        ActivityAssessmentFeedback,
        ActivityAssessmentOutcome,
        ActivityAttemptReceipt,
        McqActivityAnswer,
        TextActivityAnswer;

typedef ReviewAnswer = ActivityAnswer;
typedef McqAnswer = McqActivityAnswer;
typedef TextAnswer = TextActivityAnswer;
typedef AttemptReceipt = ActivityAttemptReceipt;
typedef ReviewAssessmentOutcome = ActivityAssessmentOutcome;
typedef ReviewAssessmentFeedback = ActivityAssessmentFeedback;

enum ReviewSessionStatus {
  nothingDue,
  active,
  completed,
  materializationFailed,
}

class ReviewQueuePreview {
  const ReviewQueuePreview({
    required this.availableCount,
    required this.dueCount,
    required this.overdueCount,
    required this.newCount,
  });

  final int availableCount;
  final int dueCount;
  final int overdueCount;
  final int newCount;

  factory ReviewQueuePreview.fromJson(Map<String, Object?> json) =>
      ReviewQueuePreview(
        availableCount: _nonNegativeInt(json, 'available_count'),
        dueCount: _nonNegativeInt(json, 'due_count'),
        overdueCount: _nonNegativeInt(json, 'overdue_count'),
        newCount: _nonNegativeInt(json, 'new_count'),
      );
}

class ReviewProgress {
  const ReviewProgress({
    required this.total,
    required this.completed,
    required this.remaining,
    this.currentPosition,
  });

  const ReviewProgress.empty()
    : total = 0,
      completed = 0,
      remaining = 0,
      currentPosition = null;

  final int total;
  final int completed;
  final int remaining;
  final int? currentPosition;

  double get fraction => total == 0 ? 0 : completed / total;

  factory ReviewProgress.fromJson(Map<String, Object?> json) {
    final current = json['current_position'];
    if (current != null && (current is! int || current < 1)) {
      throw const FormatException('Invalid review progress position');
    }
    return ReviewProgress(
      total: _nonNegativeInt(json, 'total'),
      completed: _nonNegativeInt(json, 'completed'),
      remaining: _nonNegativeInt(json, 'remaining'),
      currentPosition: current as int?,
    );
  }
}

class ReviewSessionSnapshot {
  const ReviewSessionSnapshot({
    required this.status,
    required this.progress,
    this.sessionId,
    this.currentActivity,
    this.created = false,
  });

  final ReviewSessionStatus status;
  final String? sessionId;
  final ReviewProgress progress;
  final ActivityExecution? currentActivity;
  final bool created;

  factory ReviewSessionSnapshot.fromJson(Map<String, Object?> json) {
    final status = switch (json['status']) {
      'nothing_due' => ReviewSessionStatus.nothingDue,
      'active' => ReviewSessionStatus.active,
      'completed' => ReviewSessionStatus.completed,
      'materialization_failed' => ReviewSessionStatus.materializationFailed,
      _ => throw const FormatException('Invalid review session status'),
    };
    final session = json['session'];
    String? sessionId;
    if (session != null) {
      if (session is! Map || session['id'] is! String) {
        throw const FormatException('Invalid review session');
      }
      sessionId = session['id'] as String;
    }
    if (status == ReviewSessionStatus.active && sessionId == null) {
      throw const FormatException('Active review session has no identity');
    }
    final progressJson = json['progress'];
    if (progressJson is! Map) {
      throw const FormatException('Invalid review progress');
    }
    ActivityExecution? activity;
    final current = json['current_activity'];
    if (current != null) {
      if (current is! Map) {
        throw const FormatException('Invalid current activity');
      }
      activity = ActivityExecution.fromResultJson(
        Map<String, dynamic>.from(current),
      );
    }
    final created = json['created'];
    if (created != null && created is! bool) {
      throw const FormatException('Invalid created flag');
    }
    return ReviewSessionSnapshot(
      status: status,
      sessionId: sessionId,
      progress: ReviewProgress.fromJson(
        Map<String, Object?>.from(progressJson),
      ),
      currentActivity: activity,
      created: created as bool? ?? false,
    );
  }
}

int _nonNegativeInt(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! int || value < 0) {
    throw FormatException('Invalid $key');
  }
  return value;
}

T decodeReviewResponse<T>(T Function() decode) {
  try {
    return decode();
  } on AppFailure {
    rethrow;
  } catch (error) {
    throw UnknownFailure(detail: 'Invalid review response: $error');
  }
}
