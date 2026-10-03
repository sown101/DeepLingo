import 'package:flutter/material.dart';

import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../application/activity_renderer.dart';
import '../domain/activity_execution.dart';
import '../domain/review_models.dart';
import 'renderers/composite_activity_renderer.dart';
import 'widgets/review_feedback_sheet.dart';
import 'widgets/review_progress_bar.dart';

/// Single unified review activity shell hosting any learning activity.
class ReviewActivityShell extends StatelessWidget {
  const ReviewActivityShell({
    required this.activity,
    required this.progress,
    required this.onClose,
    required this.onSubmit,
    this.renderer = const CompositeActivityRenderer(),
    this.currentStep,
    this.totalSteps,
    this.actionLabel = 'Check',
    this.isSubmitting = false,
    this.isActionEnabled = true,
    this.showFeedback = false,
    this.isCorrect = false,
    this.feedbackOutcome,
    this.feedbackTitle,
    this.feedbackExplanation,
    this.expectedAnswer,
    this.onNext,
    super.key,
  });

  final ActivityExecution activity;
  final double progress;
  final VoidCallback onClose;
  final VoidCallback onSubmit;
  final ActivityRenderer renderer;
  final int? currentStep;
  final int? totalSteps;
  final String actionLabel;
  final bool isSubmitting;
  final bool isActionEnabled;

  // Feedback parameters
  final bool showFeedback;
  final bool isCorrect;
  final ReviewAssessmentOutcome? feedbackOutcome;
  final String? feedbackTitle;
  final String? feedbackExplanation;
  final String? expectedAnswer;
  final VoidCallback? onNext;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Scaffold(
      backgroundColor: theme.bg,
      body: SafeArea(
        child: Column(
          children: [
            // Top Progress & Navigation Header
            ReviewHeader(
              progress: progress,
              onClose: onClose,
              currentStep: currentStep,
              totalSteps: totalSteps,
            ),
            const Divider(height: 1),

            // Scrollable Content & Activity Area
            Expanded(
              child: SingleChildScrollView(
                padding: AppSpacing.screenPadding,
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 600),
                    child: renderer.build(context, activity),
                  ),
                ),
              ),
            ),

            // Bottom Action Zone or Feedback Sheet
            if (showFeedback)
              ReviewFeedbackSheet(
                isCorrect: isCorrect,
                outcome: feedbackOutcome,
                title: feedbackTitle,
                explanation: feedbackExplanation,
                expectedAnswer: expectedAnswer,
                onContinue: onNext ?? () {},
              )
            else
              Container(
                padding: AppSpacing.screenPadding,
                decoration: BoxDecoration(
                  color: theme.surface,
                  border: Border(
                    top: BorderSide(color: theme.border, width: 1.0),
                  ),
                ),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 600),
                    child: AppPrimaryButton(
                      label: actionLabel,
                      isLoading: isSubmitting,
                      onPressed: isActionEnabled ? onSubmit : null,
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
