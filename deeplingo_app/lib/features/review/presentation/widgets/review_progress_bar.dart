import 'package:flutter/material.dart';

import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_progress_bar.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';

/// Top bar for review sessions with progress tracking and close button.
class ReviewHeader extends StatelessWidget {
  const ReviewHeader({
    required this.progress,
    required this.onClose,
    this.currentStep,
    this.totalSteps,
    super.key,
  });

  final double progress;
  final VoidCallback onClose;
  final int? currentStep;
  final int? totalSteps;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.sm,
        vertical: AppSpacing.xs,
      ),
      child: Row(
        children: [
          AppIconButton(
            icon: Icons.close_rounded,
            tooltip: 'Leave review',
            onPressed: onClose,
            color: theme.textSecondary,
          ),
          const SizedBox(width: AppSpacing.sm),
          Expanded(
            child: AppProgressBar(
              progress: progress.clamp(0.0, 1.0),
              height: 8.0,
              color: theme.primary,
            ),
          ),
          if (currentStep != null && totalSteps != null) ...[
            const SizedBox(width: AppSpacing.md),
            Text(
              '$currentStep / $totalSteps',
              style: AppTypography.labelSmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
          ],
        ],
      ),
    );
  }
}
