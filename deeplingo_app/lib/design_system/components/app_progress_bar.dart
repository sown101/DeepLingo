import 'package:flutter/material.dart';

import '../theme/app_theme_extension.dart';
import '../tokens/app_motion.dart';
import '../tokens/app_radius.dart';

/// Smooth animated progress bar for DeepLingo Frontend V2.
class AppProgressBar extends StatelessWidget {
  const AppProgressBar({
    required this.progress,
    this.height = 6.0,
    this.color,
    this.backgroundColor,
    this.semanticsLabel,
    super.key,
  }) : assert(
         progress >= 0.0 && progress <= 1.0,
         'Progress must be between 0.0 and 1.0',
       );

  final double progress;
  final double height;
  final Color? color;
  final Color? backgroundColor;
  final String? semanticsLabel;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final barColor = color ?? theme.primary;
    final trackColor = backgroundColor ?? theme.surfaceSubtle;

    return Semantics(
      label: semanticsLabel ?? 'Progress: ${(progress * 100).toInt()}%',
      value: '${(progress * 100).toInt()}%',
      child: Container(
        height: height,
        width: double.infinity,
        decoration: BoxDecoration(
          color: trackColor,
          borderRadius: AppRadius.borderFull,
        ),
        child: LayoutBuilder(
          builder: (context, constraints) {
            return Align(
              alignment: Alignment.centerLeft,
              child: AnimatedContainer(
                duration: AppMotion.progress,
                curve: AppMotion.decelerate,
                width: constraints.maxWidth * progress,
                height: height,
                decoration: BoxDecoration(
                  color: barColor,
                  borderRadius: AppRadius.borderFull,
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}
