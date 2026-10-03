import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../domain/activity_execution.dart';

/// Fallback renderer for unexpected or unsupported activity types.
class UnknownActivityRenderer implements ActivityRenderer {
  const UnknownActivityRenderer();

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    final theme = context.appTheme;
    final serverType = activity is UnknownActivity
        ? activity.serverType
        : 'unknown';

    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.xl),
      backgroundColor: theme.surfaceSubtle,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            Icons.extension_off_rounded,
            size: 40,
            color: theme.textSecondary,
          ),
          const SizedBox(height: AppSpacing.md),
          Text(
            'Activity in development',
            style: AppTypography.titleMedium.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            'Type: $serverType\nThis activity is not yet supported in this version.',
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
            textAlign: TextAlign.center,
          ),
        ],
      ),
    );
  }
}
