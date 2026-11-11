import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../../design_system/theme/app_theme_extension.dart';

typedef DailyPlotPoint = ({DateTime date, double value});

String plotDate(DateTime date) =>
    '${date.day.toString().padLeft(2, '0')}/${date.month.toString().padLeft(2, '0')}';

class DailyActivityPlot extends StatelessWidget {
  const DailyActivityPlot({
    required this.points,
    required this.maximum,
    required this.plotKey,
    this.line = false,
    super.key,
  });

  final List<DailyPlotPoint> points;
  final double maximum;
  final Key plotKey;
  final bool line;

  @override
  Widget build(BuildContext context) {
    if (points.isEmpty) return const SizedBox.shrink();
    final theme = context.appTheme;
    final labels = Theme.of(context).textTheme.labelSmall
        ?.copyWith(color: theme.textSecondary);
    final local = MaterialLocalizations.of(context);
    final plotHeight = math.max(
      80.0,
      MediaQuery.textScalerOf(context).scale(49),
    );
    String describe(DailyPlotPoint point) =>
        '${local.formatCompactDate(point.date)} · ${point.value.round()}';

    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Column(
        children: [
          SizedBox(
            height: plotHeight,
            child: Row(
              children: [
                if (line) ...[
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      for (final value in [100, 50, 0])
                        Text('$value', style: labels),
                    ],
                  ),
                  const SizedBox(width: 8),
                ],
                Expanded(
                  child: CustomPaint(
                    key: plotKey,
                    painter: _PlotPainter(
                      points: points,
                      maximum: maximum,
                      line: line,
                      ink: theme.primary,
                      grid: theme.border,
                    ),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        for (final point in points)
                          Expanded(
                            child: Tooltip(
                              message: describe(point),
                              child: const SizedBox.expand(),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Row(
              mainAxisAlignment: points.length == 1
                  ? MainAxisAlignment.center
                  : MainAxisAlignment.spaceBetween,
              children: [
                Text(plotDate(points.first.date), style: labels),
                if (points.length > 1)
                  Text(plotDate(points.last.date), style: labels),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _PlotPainter extends CustomPainter {
  const _PlotPainter({
    required this.points,
    required this.maximum,
    required this.line,
    required this.ink,
    required this.grid,
  });

  final List<DailyPlotPoint> points;
  final double maximum;
  final bool line;
  final Color ink, grid;

  @override
  void paint(Canvas canvas, Size size) {
    if (size.width <= 8 || size.height <= 16) return;
    const top = 8.0;
    final bottom = size.height - 8;
    final height = bottom - top;
    final gridPaint = Paint()..color = grid;
    for (final fraction in [0, .5, 1]) {
      final y = top + height * fraction;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), gridPaint);
    }

    final paint = Paint()
      ..color = ink
      ..strokeWidth = 2
      ..strokeCap = StrokeCap.round;
    double yFor(double value) =>
        bottom - height * (value / maximum).clamp(0, 1);
    if (line) {
      final offsets = [
        for (final (index, point) in points.indexed)
          Offset(
            points.length == 1
                ? size.width / 2
                : 4 + (size.width - 8) * index / (points.length - 1),
            yFor(point.value),
          ),
      ];
      for (var index = 1; index < offsets.length; index++) {
        canvas.drawLine(offsets[index - 1], offsets[index], paint);
      }
      for (final offset in offsets) {
        canvas.drawCircle(offset, 3, paint);
      }
    } else {
      final slot = size.width / points.length;
      final width = math.min(16.0, slot * .65);
      for (final (index, point) in points.indexed) {
        if (point.value == 0) continue;
        final center = slot * (index + .5);
        final rect = Rect.fromLTRB(
          center - width / 2,
          yFor(point.value),
          center + width / 2,
          bottom,
        );
        canvas.drawRRect(
          RRect.fromRectAndRadius(rect, const Radius.circular(3)),
          paint,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_PlotPainter oldDelegate) =>
      oldDelegate.points != points ||
      oldDelegate.maximum != maximum ||
      oldDelegate.line != line ||
      oldDelegate.ink != ink ||
      oldDelegate.grid != grid;
}
