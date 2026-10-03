import 'package:flutter/material.dart';

import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_radius.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';

/// Clean, branded header for DeepLingo authentication screens.
class AuthHeader extends StatelessWidget {
  const AuthHeader({
    this.title = 'DeepLingo',
    this.subtitle = 'Language mastery through authentic content',
    this.phaseBadge = 'Authentication · F1',
    super.key,
  });

  final String title;
  final String subtitle;
  final String? phaseBadge;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        // Brand Mark
        Container(
          width: 56,
          height: 56,
          decoration: BoxDecoration(
            color: theme.primary,
            borderRadius: AppRadius.borderLg,
            boxShadow: [
              BoxShadow(
                color: theme.primary.withAlpha(60),
                blurRadius: 16,
                offset: const Offset(0, 4),
              ),
            ],
          ),
          child: Center(
            child: Icon(
              Icons.auto_stories_rounded,
              color: theme.onPrimary,
              size: 28,
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.md),

        // Brand Name
        Text(
          title,
          style: AppTypography.displayMedium.copyWith(
            color: theme.textPrimary,
            letterSpacing: -0.5,
          ),
        ),
        const SizedBox(height: AppSpacing.xs),

        // Subtitle
        Text(
          subtitle,
          style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary),
          textAlign: TextAlign.center,
        ),

        // Phase badge
        if (phaseBadge != null) ...[
          const SizedBox(height: AppSpacing.sm),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
            decoration: BoxDecoration(
              color: theme.primaryContainer,
              borderRadius: AppRadius.borderFull,
            ),
            child: Text(
              phaseBadge!,
              style: AppTypography.labelSmall.copyWith(
                color: theme.primary,
                fontWeight: FontWeight.w600,
                letterSpacing: 0.2,
              ),
            ),
          ),
        ],
      ],
    );
  }
}
