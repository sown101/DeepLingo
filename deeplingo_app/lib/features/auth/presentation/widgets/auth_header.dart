import 'package:flutter/material.dart';

import '../../../../core/l10n/review_strings.dart';

import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';

/// Branded hero block for DeepLingo authentication screens.
class AuthHeader extends StatelessWidget {
  const AuthHeader({
    this.title = 'DeepLingo',
    this.subtitle = 'Learn from the videos you already love.',
    this.phaseBadge,
    super.key,
  });

  final String title;
  final String subtitle;
  final String? phaseBadge;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return AppEntrance(
      child: Container(
        padding: const EdgeInsets.all(AppSpacing.xl),
        decoration: BoxDecoration(
          color: theme.primary,
          borderRadius: BorderRadius.circular(28),
        ),
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            Positioned(
              right: -70,
              top: -80,
              child: ExcludeSemantics(
                child: Container(
                  width: 200,
                  height: 200,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    border: Border.all(
                      color: theme.onPrimary.withAlpha(16),
                      width: 30,
                    ),
                  ),
                ),
              ),
            ),
            Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    ExcludeSemantics(
                      child: Container(
                        width: 36,
                        height: 36,
                        decoration: BoxDecoration(
                          color: theme.bg,
                          borderRadius: BorderRadius.circular(11),
                        ),
                        alignment: const Alignment(0, 0.45),
                        child: Container(
                          width: 18,
                          height: 4,
                          decoration: BoxDecoration(
                            color: theme.accent,
                            borderRadius: BorderRadius.circular(2),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.sm),
                    Text(
                      title,
                      style: AppTypography.titleLarge.copyWith(
                        color: theme.onPrimary,
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.3,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.xl),
                Text(
                  ReviewStrings.of(context).t(subtitle),
                  style: AppTypography.displayMedium.copyWith(
                    color: theme.onPrimary,
                    fontWeight: FontWeight.w800,
                    height: 1.1,
                    letterSpacing: -0.8,
                  ),
                ),
                if (phaseBadge != null) ...[
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    phaseBadge!,
                    style: AppTypography.labelSmall.copyWith(
                      color: theme.onPrimary.withAlpha(200),
                    ),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }
}
