import 'package:flutter/material.dart';

import 'app_icon.dart';
import '../theme/app_theme_extension.dart';
import '../tokens/app_motion.dart';
import '../tokens/app_spacing.dart';
import '../tokens/app_typography.dart';

/// Primary call-to-action button for DeepLingo Frontend V2.
class AppPrimaryButton extends StatelessWidget {
  const AppPrimaryButton({
    required this.label,
    this.onPressed,
    this.isLoading = false,
    this.icon,
    this.fullWidth = true,
    this.compact = false,
    super.key,
  });

  final String label;
  final VoidCallback? onPressed;
  final bool isLoading;
  final IconData? icon;
  final bool fullWidth;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final isEnabled = onPressed != null && !isLoading;

    final height = compact ? 44.0 : (fullWidth ? 50.0 : 44.0);
    final duration = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : AppMotion.normal;
    final child = SizedBox(
      height: height,
      child: ElevatedButton(
        onPressed: isEnabled ? onPressed : null,
        style: ElevatedButton.styleFrom(
          backgroundColor: theme.primaryHover,
          foregroundColor: theme.onPrimary,
          minimumSize: Size(fullWidth ? double.infinity : 44, height),
          animationDuration: duration,
          textStyle: AppTypography.labelLarge.copyWith(
            fontSize: compact ? 15 : 17,
          ),
          disabledBackgroundColor: theme.surfaceSubtle,
          disabledForegroundColor: theme.textDisabled,
          elevation: 0,
          shape: const StadiumBorder(),
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.lg,
            vertical: AppSpacing.xs,
          ),
        ),
        child: isLoading
            ? SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(
                  strokeWidth: 2.4,
                  valueColor: AlwaysStoppedAnimation<Color>(theme.onPrimary),
                ),
              )
            : Row(
                mainAxisSize: fullWidth ? MainAxisSize.max : MainAxisSize.min,
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  if (icon != null) ...[
                    AppIcon(icon, size: 20),
                    const SizedBox(width: AppSpacing.sm),
                  ],
                  Flexible(
                    child: Text(
                      label,
                      overflow: TextOverflow.ellipsis,
                      maxLines: 1,
                    ),
                  ),
                ],
              ),
      ),
    );

    return fullWidth ? SizedBox(width: double.infinity, child: child) : child;
  }
}

/// Secondary / Outlined action button.
class AppSecondaryButton extends StatelessWidget {
  const AppSecondaryButton({
    required this.label,
    this.onPressed,
    this.isLoading = false,
    this.icon,
    this.fullWidth = true,
    this.compact = false,
    super.key,
  });

  final String label;
  final VoidCallback? onPressed;
  final bool isLoading;
  final IconData? icon;
  final bool fullWidth;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final isEnabled = onPressed != null && !isLoading;

    final height = compact ? 44.0 : (fullWidth ? 50.0 : 44.0);
    final duration = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : AppMotion.normal;
    final child = SizedBox(
      height: height,
      child: OutlinedButton(
        onPressed: isEnabled ? onPressed : null,
        style: OutlinedButton.styleFrom(
          foregroundColor: theme.onPrimaryContainer,
          backgroundColor: theme.primaryContainer,
          disabledBackgroundColor: theme.surfaceSubtle,
          disabledForegroundColor: theme.textDisabled,
          minimumSize: Size(fullWidth ? double.infinity : 44, height),
          animationDuration: duration,
          textStyle: AppTypography.labelLarge.copyWith(
            fontSize: compact ? 15 : 17,
          ),
          side: BorderSide.none,
          shape: const StadiumBorder(),
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.lg,
            vertical: AppSpacing.xs,
          ),
        ),
        child: isLoading
            ? SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(
                  strokeWidth: 2.4,
                  valueColor: AlwaysStoppedAnimation<Color>(theme.primary),
                ),
              )
            : Row(
                mainAxisSize: fullWidth ? MainAxisSize.max : MainAxisSize.min,
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  if (icon != null) ...[
                    AppIcon(icon, size: 20),
                    const SizedBox(width: AppSpacing.sm),
                  ],
                  Flexible(
                    child: Text(
                      label,
                      overflow: TextOverflow.ellipsis,
                      maxLines: 1,
                    ),
                  ),
                ],
              ),
      ),
    );

    return fullWidth ? SizedBox(width: double.infinity, child: child) : child;
  }
}

/// Inline text action button.
class AppTextButton extends StatelessWidget {
  const AppTextButton({
    required this.label,
    this.onPressed,
    this.icon,
    super.key,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return TextButton(
      onPressed: onPressed,
      style: TextButton.styleFrom(
        foregroundColor: theme.onPrimaryContainer,
        disabledForegroundColor: theme.textDisabled,
        minimumSize: const Size(44, 44),
        textStyle: AppTypography.labelMedium,
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.sm,
          vertical: AppSpacing.xs,
        ),
        shape: const StadiumBorder(),
      ),
      child: icon != null
          ? Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                AppIcon(icon, size: 16),
                const SizedBox(width: AppSpacing.xs),
                Flexible(child: Text(label, overflow: TextOverflow.ellipsis)),
              ],
            )
          : Text(label),
    );
  }
}

/// Accessible icon button adhering to minimum 48x48 touch targets.
class AppIconButton extends StatelessWidget {
  const AppIconButton({
    required this.icon,
    required this.onPressed,
    required this.tooltip,
    this.color,
    this.size = 22,
    super.key,
  });

  final IconData icon;
  final VoidCallback? onPressed;
  final String tooltip;
  final Color? color;
  final double size;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return IconButton(
      icon: AppIcon(icon, size: size),
      tooltip: tooltip,
      onPressed: onPressed,
      color: color ?? theme.textPrimary,
      constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
      splashRadius: 24,
    );
  }
}
