import 'package:flutter/material.dart';

import '../../../../design_system/components/app_icon.dart';
import '../../../../../design_system/components/app_buttons.dart';
import '../../../../../design_system/components/app_entrance.dart';
import '../../../../../design_system/tokens/app_motion.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../domain/activity_feedback.dart';

/// Bottom feedback drawer revealed after learner attempt submission.
class ActivityFeedbackSheet extends StatelessWidget {
  const ActivityFeedbackSheet({
    required this.isCorrect,
    required this.onContinue,
    this.outcome,
    this.title,
    this.explanation,
    this.expectedAnswer,
    super.key,
  });

  final bool isCorrect;
  final ActivityAssessmentOutcome? outcome;
  final VoidCallback onContinue;
  final String? title;
  final String? explanation;
  final String? expectedAnswer;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    final resolvedOutcome =
        outcome ??
        (isCorrect
            ? ActivityAssessmentOutcome.correct
            : ActivityAssessmentOutcome.incorrect);
    final (bgColor, fgColor, defaultTitle, icon) = switch (resolvedOutcome) {
      ActivityAssessmentOutcome.correct => (
        theme.successContainer,
        theme.success,
        'Correct',
        Icons.check_circle_rounded,
      ),
      ActivityAssessmentOutcome.incorrect => (
        theme.errorContainer,
        theme.error,
        'Incorrect',
        Icons.cancel_rounded,
      ),
      ActivityAssessmentOutcome.partial => (
        theme.warningContainer,
        theme.warning,
        'Partly correct',
        Icons.adjust_rounded,
      ),
      ActivityAssessmentOutcome.uncertain => (
        theme.warningContainer,
        theme.warning,
        'Unable to assess',
        Icons.help_rounded,
      ),
    };

    // Motion reflects the outcome the server returned; it never decides it.
    final Widget heading = Row(
      children: [
        resolvedOutcome == ActivityAssessmentOutcome.correct
            ? AppPop(child: AppIcon(icon, color: fgColor, size: 28))
            : AppIcon(icon, color: fgColor, size: 28),
        const SizedBox(width: AppSpacing.sm),
        Flexible(
          child: Text(
            title ?? defaultTitle,
            style: AppTypography.headlineSmall.copyWith(
              color: fgColor,
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ],
    );
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;

    final sheet = Container(
      width: double.infinity,
      decoration: BoxDecoration(
        color: bgColor,
        borderRadius: AppRadius.sheetTop,
        border: Border(
          top: BorderSide(color: fgColor.withAlpha(80), width: 1.5),
        ),
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: AppSpacing.screenPadding,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              resolvedOutcome == ActivityAssessmentOutcome.incorrect
                  ? AppShake(child: heading)
                  : heading,
              if (expectedAnswer != null) ...[
                const SizedBox(height: AppSpacing.sm),
                Text(
                  'Correct answer: $expectedAnswer',
                  style: AppTypography.bodyMedium.copyWith(
                    color: theme.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
              if (explanation != null) ...[
                const SizedBox(height: AppSpacing.xs),
                Text(
                  explanation!,
                  style: AppTypography.explanationText.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ],
              const SizedBox(height: AppSpacing.lg),
              AppPrimaryButton(label: 'Continue', onPressed: onContinue),
            ],
          ),
        ),
      ),
    );

    if (reduceMotion) return sheet;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 1, end: 0),
      duration: AppMotion.sheetEnter,
      curve: AppMotion.decelerate,
      // A short lift + fade keeps Continue on screen (and tappable) from
      // the first frame.
      builder: (context, t, child) => Opacity(
        opacity: 1 - t,
        child: FractionalTranslation(
          translation: Offset(0, 0.2 * t),
          child: child,
        ),
      ),
      child: sheet,
    );
  }
}
