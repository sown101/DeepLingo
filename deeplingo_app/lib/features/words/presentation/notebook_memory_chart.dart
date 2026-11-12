import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../domain/notebook_review.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';
import 'notebook_review_setup.dart';

class NotebookMemoryChart extends StatefulWidget {
  const NotebookMemoryChart({required this.words, super.key});

  final List<MyWord> words;

  @override
  State<NotebookMemoryChart> createState() => _NotebookMemoryChartState();
}

class _NotebookMemoryChartState extends State<NotebookMemoryChart> {
  bool _donut = false;

  static const _colors = [
    Color(0xFFBCA2FF),
    Color(0xFF6CB8F7),
    Color(0xFF39D6BC),
    Color(0xFFF7C66C),
    Color(0xFFF293A6),
  ];

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    const labels = [
      'New',
      'Recognised',
      'Recalled',
      'With a hint',
      'On my own',
    ];
    final counts = List.filled(labels.length, 0);
    final now = DateTime.now();
    final due = <MyWord>[];
    for (final word in widget.words) {
      if (!word.saved) continue;
      counts[math.min(word.rung, notebookReviewLevels.length - 1)]++;
      final next = word.nextReviewAt;
      if (word.status == 'active' && next != null && !next.isAfter(now)) {
        due.add(word);
      }
    }
    due.sort(
      (left, right) => left.nextReviewAt!.compareTo(right.nextReviewAt!),
    );
    final peak = counts.fold(1, math.max);
    void openLevel(int index) =>
        context.push('${AppRoutes.myWords}?level=$index');
    final labelHeight = MediaQuery.textScalerOf(context).scale(30);
    const barHeight = 72.0;
    return AppCard(
      variant: AppCardVariant.elevated,
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  s.t('Memory by level'),
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
              IconButton(
                tooltip: s.t(_donut ? 'Bar chart' : 'Donut chart'),
                onPressed: () => setState(() => _donut = !_donut),
                icon: AppIcon.named(
                  _donut ? WebIconName.chart : WebIconName.donut,
                ),
              ),
            ],
          ),
          if (_donut)
            Center(
              child: SizedBox.square(
                dimension: 84,
                child: CustomPaint(
                  painter: _MemoryDonut(counts, _colors, theme.border),
                  child: Center(
                    child: Text('${counts.fold(0, (a, b) => a + b)}'),
                  ),
                ),
              ),
            ),
          Row(
            children: [
              for (final (index, label) in labels.indexed)
                Expanded(
                  child: Semantics(
                    button: true,
                    label: s.t('See {n} words at level {level}', {
                      'n': counts[index],
                      'level': s.t(label),
                    }),
                    excludeSemantics: true,
                    onTap: () => openLevel(index),
                    child: InkWell(
                      key: ValueKey('notebook-memory-level-$index'),
                      borderRadius: AppRadius.borderSm,
                      onTap: () => openLevel(index),
                      child: Column(
                        children: [
                          Text('${counts[index]}'),
                          if (!_donut)
                            SizedBox(
                              height: barHeight,
                              child: Align(
                                alignment: Alignment.bottomCenter,
                                child: Container(
                                  width: 20,
                                  height: math.max(
                                    3.0,
                                    counts[index] * barHeight / peak,
                                  ),
                                  decoration: BoxDecoration(
                                    color: _colors[index].withValues(
                                      alpha: counts[index] == 0 ? .45 : 1,
                                    ),
                                    borderRadius: AppRadius.borderXs,
                                  ),
                                ),
                              ),
                            ),
                          SizedBox(
                            height: labelHeight,
                            child: Center(
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 2,
                                ),
                                child: Text(
                                  s.t(label),
                                  textAlign: TextAlign.center,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: Theme.of(context).textTheme.labelSmall,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          FilledButton(
            key: const Key('notebook-review-due'),
            style: FilledButton.styleFrom(
              minimumSize: const Size(48, 56),
              backgroundColor: theme.primaryContainer,
              foregroundColor: theme.onPrimaryContainer,
            ),
            onPressed: due.isEmpty
                ? null
                : () => openNotebookReviewSetup(
                    context,
                    scope: 'all',
                    words: due.map(NotebookMember.fromWord).toList(),
                    preselected: due.map((word) => word.conceptId).toList(),
                  ),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    s.t('+{n} words due for review', {'n': due.length}),
                  ),
                ),
                const AppMascot(size: 40),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MemoryDonut extends CustomPainter {
  const _MemoryDonut(this.counts, this.colors, this.track);

  final List<int> counts;
  final List<Color> colors;
  final Color track;

  @override
  void paint(Canvas canvas, Size size) {
    final bounds = (Offset.zero & size).deflate(7);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 14
      ..color = track;
    canvas.drawOval(bounds, paint);
    final total = counts.fold(0, (a, b) => a + b);
    if (total == 0) return;
    var start = -math.pi / 2;
    for (final (index, count) in counts.indexed) {
      final sweep = math.pi * 2 * count / total;
      canvas.drawArc(bounds, start, sweep, false, paint..color = colors[index]);
      start += sweep;
    }
  }

  @override
  bool shouldRepaint(_MemoryDonut oldDelegate) =>
      oldDelegate.counts != counts || oldDelegate.track != track;
}
