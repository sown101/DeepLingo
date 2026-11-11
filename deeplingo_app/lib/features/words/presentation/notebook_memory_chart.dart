import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../domain/notebook_review.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';
import 'notebook_review_setup.dart';

class NotebookMemoryChart extends StatelessWidget {
  const NotebookMemoryChart({required this.words, super.key});

  final List<MyWord> words;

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
    for (final word in words) {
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
    return AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            "${s.t('Memory')} ${s.t('by level')}",
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 6),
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
                          SizedBox(
                            height: 46,
                            child: Align(
                              alignment: Alignment.bottomCenter,
                              child: Container(
                                width: 20,
                                height: math.max(
                                  3.0,
                                  counts[index] * 46 / peak,
                                ),
                                decoration: BoxDecoration(
                                  color: counts[index] == 0
                                      ? theme.surfaceSubtle
                                      : Color.lerp(
                                          theme.primaryContainer,
                                          theme.primary,
                                          (index + 1) / labels.length,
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
            style: FilledButton.styleFrom(minimumSize: const Size(48, 48)),
            onPressed: due.isEmpty
                ? null
                : () => openNotebookReviewSetup(
                    context,
                    scope: 'all',
                    words: due.map(NotebookMember.fromWord).toList(),
                    preselected: due.map((word) => word.conceptId).toList(),
                  ),
            child: Text(
              "${s.t('Review now')} ${s.t(due.length == 1 ? '{n} word' : '{n} words', {'n': due.length})}",
            ),
          ),
        ],
      ),
    );
  }
}
