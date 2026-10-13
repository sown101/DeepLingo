import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme/app_theme_extension.dart';
import '../tokens/app_typography.dart';

/// Circular progress ring that sweeps to [progress] (0..1) once.
///
/// Presents a server-provided value; it never computes one.
class AppProgressRing extends StatelessWidget {
  const AppProgressRing({
    required this.progress,
    required this.semanticsLabel,
    this.size = 88,
    this.strokeWidth = 9,
    this.color,
    super.key,
  });

  final double progress;
  final String semanticsLabel;
  final double size;
  final double strokeWidth;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final target = progress.clamp(0.0, 1.0);
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Semantics(
      label: semanticsLabel,
      value: '${(target * 100).round()}%',
      child: ExcludeSemantics(
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: reduceMotion ? target : 0, end: target),
          duration: const Duration(milliseconds: 1100),
          curve: Curves.easeOutCubic,
          builder: (context, value, _) => SizedBox.square(
            dimension: size,
            child: CustomPaint(
              painter: _RingPainter(
                value: value,
                strokeWidth: strokeWidth,
                track: theme.surfaceSubtle,
                fill: color ?? theme.primary,
              ),
              child: Center(
                child: Text(
                  '${(value * 100).round()}%',
                  style: AppTypography.titleMedium.copyWith(
                    color: theme.textPrimary,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter({
    required this.value,
    required this.strokeWidth,
    required this.track,
    required this.fill,
  });

  final double value;
  final double strokeWidth;
  final Color track;
  final Color fill;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    final circle = rect.deflate(strokeWidth / 2);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = strokeWidth
      ..strokeCap = StrokeCap.round;
    canvas.drawArc(circle, 0, math.pi * 2, false, paint..color = track);
    if (value > 0) {
      canvas.drawArc(
        circle,
        -math.pi / 2,
        math.pi * 2 * value,
        false,
        paint..color = fill,
      );
    }
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.value != value || old.fill != fill || old.track != track;
}
