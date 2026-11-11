import 'package:flutter/material.dart';

import 'app_icon.dart';
import '../theme/app_theme_extension.dart';
import '../tokens/app_radius.dart';
import '../tokens/app_spacing.dart';
import '../tokens/app_typography.dart';

enum AppBannerSeverity { error, success, warning, info }

/// Reusable banner for product alerts, feedback, and error reporting.
class AppBanner extends StatelessWidget {
  const AppBanner({
    required this.message,
    this.title,
    this.severity = AppBannerSeverity.info,
    this.actionLabel,
    this.onAction,
    this.onDismiss,
    super.key,
  });

  final String message;
  final String? title;
  final AppBannerSeverity severity;
  final String? actionLabel;
  final VoidCallback? onAction;
  final VoidCallback? onDismiss;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    final (bg, border, fg, icon) = switch (severity) {
      AppBannerSeverity.error => (
        theme.errorContainer,
        theme.error,
        theme.error,
        Icons.error_outline_rounded,
      ),
      AppBannerSeverity.success => (
        theme.successContainer,
        theme.success,
        theme.success,
        Icons.check_circle_outline_rounded,
      ),
      AppBannerSeverity.warning => (
        theme.warningContainer,
        theme.warning,
        theme.warning,
        Icons.warning_amber_rounded,
      ),
      AppBannerSeverity.info => (
        theme.primaryContainer,
        theme.primary,
        theme.primary,
        Icons.info_outline_rounded,
      ),
    };

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.base,
        vertical: AppSpacing.md,
      ),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: AppRadius.borderMd,
        border: Border.all(color: border.withAlpha(120), width: 1.2),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppIcon(icon, color: fg, size: 22),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (title != null) ...[
                  Text(
                    title!,
                    style: AppTypography.titleSmall.copyWith(
                      color: theme.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                ],
                Text(
                  message,
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textPrimary,
                    height: 1.4,
                  ),
                ),
                if (actionLabel != null && onAction != null) ...[
                  const SizedBox(height: AppSpacing.xs),
                  Semantics(
                    button: true,
                    label: actionLabel,
                    child: GestureDetector(
                      onTap: onAction,
                      child: Text(
                        actionLabel!,
                        style: AppTypography.labelSmall.copyWith(
                          color: fg,
                          fontWeight: FontWeight.w600,
                          decoration: TextDecoration.underline,
                        ),
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (onDismiss != null) ...[
            const SizedBox(width: AppSpacing.xs),
            IconButton(
              icon: AppIcon(
                Icons.close_rounded,
                size: 18,
                color: theme.textSecondary,
              ),
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 44, minHeight: 44),
              onPressed: onDismiss,
              tooltip: 'Dismiss',
            ),
          ],
        ],
      ),
    );
  }
}
