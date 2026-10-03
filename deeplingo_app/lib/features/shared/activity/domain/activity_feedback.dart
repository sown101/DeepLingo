import '../../../../core/errors/app_failure.dart';

sealed class ActivityAnswer {
  const ActivityAnswer();
  Map<String, Object?> toJson();
}

final class McqActivityAnswer extends ActivityAnswer {
  const McqActivityAnswer(this.selectedOption);
  final int selectedOption;

  @override
  Map<String, Object?> toJson() => {'selected_option': selectedOption};
}

final class TextActivityAnswer extends ActivityAnswer {
  const TextActivityAnswer(this.text);
  final String text;

  @override
  Map<String, Object?> toJson() => {'text': text};
}

class ActivityAttemptReceipt {
  const ActivityAttemptReceipt({required this.attemptId});
  final String attemptId;

  factory ActivityAttemptReceipt.fromJson(Map<String, Object?> json) {
    final attempt = json['attempt'];
    if (json['status'] != 'submitted' ||
        attempt is! Map ||
        attempt['attempt_id'] is! String ||
        (attempt['attempt_id'] as String).isEmpty) {
      throw const FormatException('Invalid attempt receipt');
    }
    return ActivityAttemptReceipt(attemptId: attempt['attempt_id'] as String);
  }
}

enum ActivityAssessmentOutcome { correct, incorrect, partial, uncertain }

class ActivityAssessmentFeedback {
  const ActivityAssessmentFeedback({
    required this.outcome,
    required this.correct,
    required this.score,
    this.feedbackText,
  });

  final ActivityAssessmentOutcome outcome;
  final bool? correct;
  final double? score;
  final String? feedbackText;

  factory ActivityAssessmentFeedback.fromJson(Map<String, Object?> json) {
    final status = json['status'];
    if (status != 'assessed' && status != 'unassessed') {
      throw const FormatException('Invalid assessment feedback');
    }
    final rawCorrect = json['correct'];
    if (rawCorrect != null && rawCorrect is! bool) {
      throw const FormatException('Invalid assessment correctness');
    }
    final rawScore = json['score'];
    if (rawScore != null &&
        (rawScore is! num || rawScore < 0 || rawScore > 1)) {
      throw const FormatException('Invalid assessment score');
    }
    final rawOutcome = json['outcome'];
    final outcome = rawOutcome == null
        ? switch (rawCorrect) {
            true => ActivityAssessmentOutcome.correct,
            false => ActivityAssessmentOutcome.incorrect,
            _ => throw const FormatException('Missing assessment outcome'),
          }
        : ActivityAssessmentOutcome.values.firstWhere(
            (value) => value.name == rawOutcome,
            orElse: () =>
                throw const FormatException('Invalid assessment outcome'),
          );
    if (outcome == ActivityAssessmentOutcome.uncertain) {
      if (status != 'unassessed' || rawCorrect != null || rawScore != null) {
        throw const FormatException('Invalid uncertain assessment feedback');
      }
    } else if (status != 'assessed' ||
        rawCorrect is! bool ||
        rawScore is! num) {
      throw const FormatException('Incomplete assessed feedback');
    }
    final text = json['feedback_text'];
    if (text != null && text is! String) {
      throw const FormatException('Invalid assessment feedback text');
    }
    return ActivityAssessmentFeedback(
      outcome: outcome,
      correct: rawCorrect as bool?,
      score: (rawScore as num?)?.toDouble(),
      feedbackText: text as String?,
    );
  }
}

T decodeActivityResponse<T>(T Function() decode) {
  try {
    return decode();
  } on AppFailure {
    rethrow;
  } catch (error) {
    throw UnknownFailure(detail: 'Invalid activity response: $error');
  }
}
