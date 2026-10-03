import '../../../shared/activity/presentation/activity_feedback_sheet.dart';

class ReviewFeedbackSheet extends ActivityFeedbackSheet {
  const ReviewFeedbackSheet({
    required super.isCorrect,
    required super.onContinue,
    super.outcome,
    super.title,
    super.explanation,
    super.expectedAnswer,
    super.key,
  });
}
