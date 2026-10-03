import 'package:flutter/material.dart';

import '../theme/app_theme_extension.dart';
import '../tokens/app_elevation.dart';
import '../tokens/app_radius.dart';
import '../tokens/app_spacing.dart';

enum AppCardVariant { elevated, outlined, filled }

/// Surface container card for DeepLingo Frontend V2.
class AppCard extends StatelessWidget {
  const AppCard({
    required this.child,
    this.variant = AppCardVariant.outlined,
    this.padding = AppSpacing.insetBase,
    this.onTap,
    this.borderRadius,
    this.backgroundColor,
    this.borderColor,
    super.key,
  });

  final Widget child;
  final AppCardVariant variant;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;
  final BorderRadius? borderRadius;
  final Color? backgroundColor;
  final Color? borderColor;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final radius = borderRadius ?? AppRadius.borderLg;

    final bg =
        backgroundColor ??
        switch (variant) {
          AppCardVariant.elevated => theme.surfaceElevated,
          AppCardVariant.outlined => theme.surface,
          AppCardVariant.filled => theme.surfaceSubtle,
        };

    final border = switch (variant) {
      AppCardVariant.elevated => Border.all(
        color: theme.border.withAlpha(80),
        width: 1,
      ),
      AppCardVariant.outlined => Border.all(
        color: borderColor ?? theme.border,
        width: 1.2,
      ),
      AppCardVariant.filled => null,
    };

    final shadows = switch (variant) {
      AppCardVariant.elevated => AppElevation.level1,
      _ => const <BoxShadow>[],
    };

    Widget content = Container(
      padding: padding,
      decoration: BoxDecoration(
        color: bg,
        borderRadius: radius,
        border: border,
        boxShadow: shadows,
      ),
      child: child,
    );

    if (onTap != null) {
      content = Material(
        color: Colors.transparent,
        child: InkWell(borderRadius: radius, onTap: onTap, child: content),
      );
    }

    return content;
  }
}
