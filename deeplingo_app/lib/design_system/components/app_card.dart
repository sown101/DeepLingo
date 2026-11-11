import 'package:flutter/material.dart';

import '../theme/app_theme_extension.dart';
import '../tokens/app_elevation.dart';
import '../tokens/app_motion.dart';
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
    final radius =
        borderRadius ??
        (variant == AppCardVariant.elevated
            ? AppRadius.borderXxl
            : AppRadius.borderLg);

    final bg =
        backgroundColor ??
        switch (variant) {
          AppCardVariant.elevated => theme.surfaceElevated,
          AppCardVariant.outlined => theme.surface,
          AppCardVariant.filled => theme.surfaceSubtle,
        };

    final border = switch (variant) {
      AppCardVariant.elevated => null,
      AppCardVariant.outlined => Border.all(
        color: borderColor ?? theme.border,
        width: 1.2,
      ),
      AppCardVariant.filled => null,
    };

    final shadows = switch (variant) {
      AppCardVariant.elevated =>
        Theme.of(context).brightness == Brightness.dark
            ? AppElevation.darkLevel1
            : AppElevation.level2,
      _ => const <BoxShadow>[],
    };

    final body = Padding(padding: padding, child: child);
    final content = DecoratedBox(
      decoration: BoxDecoration(
        color: bg,
        borderRadius: radius,
        border: border,
        boxShadow: shadows,
      ),
      child: Material(
        type: MaterialType.transparency,
        child: onTap == null
            ? body
            : InkWell(borderRadius: radius, onTap: onTap, child: body),
      ),
    );
    return onTap == null ? content : _PressScale(child: content);
  }
}

/// Subtle press-down feedback for tappable cards.
class _PressScale extends StatefulWidget {
  const _PressScale({required this.child});

  final Widget child;

  @override
  State<_PressScale> createState() => _PressScaleState();
}

class _PressScaleState extends State<_PressScale> {
  bool _pressed = false;

  void _set(bool value) {
    if (_pressed != value) setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Listener(
      onPointerDown: (_) => _set(true),
      onPointerUp: (_) => _set(false),
      onPointerCancel: (_) => _set(false),
      child: AnimatedScale(
        scale: _pressed && !reduceMotion ? 0.98 : 1,
        duration: reduceMotion ? Duration.zero : AppMotion.fast,
        curve: AppMotion.decelerate,
        child: widget.child,
      ),
    );
  }
}
