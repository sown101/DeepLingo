import 'package:flutter/material.dart';

import 'app_icon.dart';
import '../../core/errors/app_failure.dart';
import '../theme/app_theme_extension.dart';
import '../tokens/app_spacing.dart';
import '../tokens/app_typography.dart';
import 'app_buttons.dart';

/// Maps AppFailure to learner-safe presentation messages and icons.
abstract final class FailurePresenter {
  static (String title, String message, IconData icon) present(
    AppFailure failure,
  ) {
    return switch (failure) {
      NetworkFailure() => (
        'No Connection',
        'Unable to reach DeepLingo. Please check your internet connection.',
        Icons.wifi_off_rounded,
      ),
      UnauthorizedFailure() => (
        'Session Expired',
        'Your session has expired. Please sign in to continue.',
        Icons.lock_clock_rounded,
      ),
      SubmissionConflictFailure() => (
        'Submission conflict',
        failure.message,
        Icons.lock_outline_rounded,
      ),
      ValidationFailure() => (
        'Check Your Input',
        failure.message.isNotEmpty
            ? failure.message
            : 'Please check the information you entered.',
        Icons.edit_note_rounded,
      ),
      ServerFailure() => (
        'Service Unavailable',
        'DeepLingo is momentarily unavailable. Our team is on it.',
        Icons.cloud_off_rounded,
      ),
      NoReviewAvailable() => (
        'All Caught Up',
        'You have completed all pending reviews for now.',
        Icons.check_circle_outline_rounded,
      ),
      ActivityUnavailable() => (
        'Activity Not Ready',
        'This learning activity is currently unavailable.',
        Icons.hourglass_empty_rounded,
      ),
      UnknownFailure() => (
        'Something Went Wrong',
        'An unexpected error occurred. Please try again.',
        Icons.error_outline_rounded,
      ),
    };
  }
}

/// Full-page or container error view for recoverable failures.
class AppErrorState extends StatelessWidget {
  const AppErrorState({
    required this.failure,
    this.onRetry,
    this.retryLabel = 'Try Again',
    super.key,
  });

  final AppFailure failure;
  final VoidCallback? onRetry;
  final String retryLabel;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final (title, message, icon) = FailurePresenter.present(failure);

    return Center(
      child: Padding(
        padding: AppSpacing.screenPadding,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 64,
              height: 64,
              decoration: BoxDecoration(
                color: theme.errorContainer,
                shape: BoxShape.circle,
              ),
              child: AppIcon(icon, size: 32, color: theme.error),
            ),
            const SizedBox(height: AppSpacing.lg),
            Text(
              title,
              style: AppTypography.titleLarge.copyWith(
                color: theme.textPrimary,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: AppSpacing.sm),
            Text(
              message,
              style: AppTypography.bodyMedium.copyWith(
                color: theme.textSecondary,
              ),
              textAlign: TextAlign.center,
            ),
            if (onRetry != null) ...[
              const SizedBox(height: AppSpacing.xl),
              AppPrimaryButton(
                label: retryLabel,
                onPressed: onRetry,
                fullWidth: false,
                icon: Icons.refresh_rounded,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
