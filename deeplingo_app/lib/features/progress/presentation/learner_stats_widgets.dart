import 'package:flutter/material.dart';

import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_entrance.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/learner_stats.dart';

/// Display names for stored mastery states; no thresholds are applied here.
const masteryStateLabels = <MasteryState, String>{
  MasteryState.mastered: 'Mastered',
  MasteryState.understood: 'Understood',
  MasteryState.familiar: 'Familiar',
  MasteryState.introduced: 'Introduced',
  MasteryState.weak: 'Needs practice',
  MasteryState.unknown: 'Not yet assessed',
};

const _stateOrder = [
  MasteryState.mastered,
  MasteryState.understood,
  MasteryState.familiar,
  MasteryState.introduced,
  MasteryState.weak,
  MasteryState.unknown,
];

const _stateColors = <MasteryState, Color>{
  MasteryState.mastered: Color(0xFFE08A56),
  MasteryState.understood: Color(0xFFF3C3A2),
  MasteryState.familiar: Color(0xFFA9D5C4),
  MasteryState.introduced: Color(0xFF6FAE96),
  MasteryState.weak: Color(0xFFDCA145),
  MasteryState.unknown: Color(0x4DFFFFFF),
};

/// Dark "Words you're learning" card: stacked bar of stored states.
class MasterySummaryCard extends StatelessWidget {
  const MasterySummaryCard({required this.summary, super.key});

  final MasterySummary summary;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final counts = {for (final s in summary.byState) s.state: s.count};
    final present = _stateOrder.where((s) => (counts[s] ?? 0) > 0).toList();
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: theme.primary,
        borderRadius: BorderRadius.circular(24),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Expanded(
                child: Text(
                  'Words you’re learning',
                  style: AppTypography.bodyMedium.copyWith(
                    color: theme.onPrimary.withAlpha(200),
                  ),
                ),
              ),
              TweenAnimationBuilder<double>(
                tween: Tween(
                  begin: reduceMotion ? summary.totalConcepts.toDouble() : 0,
                  end: summary.totalConcepts.toDouble(),
                ),
                duration: const Duration(milliseconds: 900),
                curve: Curves.easeOutCubic,
                builder: (context, value, _) => Text(
                  '${value.round()}',
                  style: AppTypography.displayMedium.copyWith(
                    color: theme.onPrimary,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.md),
          Semantics(
            label: present
                .map((s) => '${masteryStateLabels[s]} ${counts[s]}')
                .join(', '),
            child: ExcludeSemantics(
              child: ClipRRect(
                borderRadius: BorderRadius.circular(7),
                child: SizedBox(
                  height: 14,
                  child: Row(
                    children: [
                      for (final (index, state) in present.indexed) ...[
                        if (index > 0) const SizedBox(width: 3),
                        Expanded(
                          flex: counts[state]!,
                          child: TweenAnimationBuilder<double>(
                            tween: Tween(begin: reduceMotion ? 1 : 0, end: 1),
                            duration: const Duration(milliseconds: 900),
                            curve: Curves.easeOutCubic,
                            builder: (context, value, child) => Align(
                              alignment: Alignment.centerLeft,
                              child: FractionallySizedBox(
                                widthFactor: value,
                                heightFactor: 1,
                                child: child,
                              ),
                            ),
                            child: ColoredBox(color: _stateColors[state]!),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          Wrap(
            spacing: 16,
            runSpacing: 6,
            children: [
              for (final state in present)
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(
                        color: _stateColors[state],
                        borderRadius: BorderRadius.circular(3),
                      ),
                    ),
                    const SizedBox(width: 6),
                    Text(
                      '${masteryStateLabels[state]} ${counts[state]}',
                      style: AppTypography.caption.copyWith(
                        color: theme.onPrimary.withAlpha(200),
                      ),
                    ),
                  ],
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// "Strongest words" card from the server-ranked list.
class StrongestWordsCard extends StatelessWidget {
  const StrongestWordsCard({required this.words, super.key});

  final List<StrongConcept> words;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return AppCard(
      borderRadius: BorderRadius.circular(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Strongest words',
            style: AppTypography.titleSmall.copyWith(
              color: theme.textPrimary,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          for (final (index, word) in words.indexed) ...[
            if (index > 0) const SizedBox(height: AppSpacing.md),
            Row(
              children: [
                ConstrainedBox(
                  constraints: const BoxConstraints(minWidth: 56),
                  child: Text(
                    word.text,
                    style: AppTypography.titleMedium.copyWith(
                      color: theme.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: AppSpacing.md),
                Expanded(
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: TweenAnimationBuilder<double>(
                      tween: Tween(begin: 0, end: word.overall),
                      duration: const Duration(milliseconds: 900),
                      curve: Curves.easeOutCubic,
                      builder: (context, value, _) => LinearProgressIndicator(
                        value: value,
                        minHeight: 8,
                        color: theme.success,
                        backgroundColor: theme.surfaceSubtle,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: AppSpacing.sm),
                SizedBox(
                  width: 40,
                  child: Text(
                    '${(word.overall * 100).round()}%',
                    textAlign: TextAlign.right,
                    style: AppTypography.labelMedium.copyWith(
                      color: theme.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// Week-column heatmap of practice days (oldest first, today last).
class ActivityHeatmap extends StatelessWidget {
  const ActivityHeatmap({required this.calendar, super.key});

  final ActivityCalendar calendar;

  static int _level(int attempts) => attempts <= 0
      ? 0
      : attempts <= 2
      ? 1
      : attempts <= 5
      ? 2
      : 3;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final shades = [
      theme.surfaceSubtle,
      const Color(0xFFF3D3BE),
      const Color(0xFFE08A56),
      theme.accent,
    ];
    final days = calendar.days;
    final columns = (days.length / 7).ceil();
    return Semantics(
      label:
          'Practised on ${calendar.activeDays} of the last ${days.length} days',
      child: ExcludeSemantics(
        child: SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (var column = 0; column < columns; column++)
                Padding(
                  padding: const EdgeInsets.only(right: 4),
                  child: Column(
                    children: [
                      for (var row = 0; row < 7; row++)
                        if (column * 7 + row < days.length)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: AppEntrance(
                              index: column,
                              child: Container(
                                width: 14,
                                height: 14,
                                decoration: BoxDecoration(
                                  color:
                                      shades[_level(
                                        days[column * 7 + row].attempts,
                                      )],
                                  borderRadius: BorderRadius.circular(4),
                                  border: column * 7 + row == days.length - 1
                                      ? Border.all(
                                          color: theme.primary,
                                          width: 1.6,
                                        )
                                      : null,
                                ),
                              ),
                            ),
                          ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
