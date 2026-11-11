import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../words/domain/words.dart';
import '../domain/learner_stats.dart';

const activityCalendarDays = 371;

DateTime activityDate(DateTime date, [int offset = 0]) =>
    DateTime(date.year, date.month, date.day + offset);

List<List<int?>> activityWeeks(
  ActivityCalendar calendar,
  DateTime today,
  int weeks,
) {
  final end = activityDate(today);
  final counts = {
    for (final day in calendar.days) activityDate(day.date): day.attempts,
  };
  final startOffset = -(end.weekday - 1) - (weeks - 1) * 7;
  return List.generate(
    weeks,
    (week) => List.generate(7, (day) {
      final date = activityDate(end, startOffset + week * 7 + day);
      return date.isAfter(end) ? null : counts[date] ?? 0;
    }),
  );
}

({int longest, int share, int average}) activityFacts(
  ActivityCalendar calendar,
  DateTime today,
  int days,
) {
  final attempts = {
    for (final day in calendar.days) activityDate(day.date): day.attempts,
  };
  var longest = 0, run = 0, total = 0, active = 0;
  for (var offset = 1 - days; offset <= 0; offset++) {
    final count = attempts[activityDate(today, offset)] ?? 0;
    if (count > 0) {
      total += count;
      active++;
      longest = math.max(longest, ++run);
    } else {
      run = 0;
    }
  }
  return (
    longest: longest,
    share: (active * 100 / days).round(),
    average: active == 0 ? 0 : (total / active).round(),
  );
}

List<int> dueWordCounts(List<MyWord> words, DateTime today) {
  final first = activityDate(today);
  final counts = List.filled(7, 0);
  final days = {
    for (var i = 0; i < counts.length; i++) activityDate(first, i): i,
  };
  for (final word in words) {
    final due = word.nextReviewAt;
    if (!word.saved || word.status != 'active' || due == null) continue;
    final date = activityDate(due.toLocal());
    final index = date.isBefore(first) ? 0 : days[date];
    if (index != null) counts[index]++;
  }
  return counts;
}

class ActivityHeatmap extends StatelessWidget {
  const ActivityHeatmap({
    required this.calendar,
    this.onTap,
    this.maxWeeks = 53,
    super.key,
  });

  final ActivityCalendar calendar;
  final VoidCallback? onTap;
  final int maxWeeks;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final today = DateTime.now();
    return LayoutBuilder(
      builder: (context, constraints) {
        const dayLabelWidth = 24.0;
        final available = math.max(0.0, constraints.maxWidth - dayLabelWidth);
        final weeks = (available / 10).floor().clamp(1, maxWeeks);
        final extent = math.min(24.0, available / weeks);
        final labelHeight = MediaQuery.textScalerOf(context).scale(13) + 5;
        final grid = activityWeeks(calendar, today, weeks);
        final counts = grid.expand((week) => week).whereType<int>();
        final peak = counts.fold(1, math.max);
        final total = counts.fold(0, (sum, n) => sum + n);
        final material = MaterialLocalizations.of(context);
        const shortMonths = [
          'Jan',
          'Feb',
          'Mar',
          'Apr',
          'May',
          'Jun',
          'Jul',
          'Aug',
          'Sep',
          'Oct',
          'Nov',
          'Dec',
        ];
        String monthLabel(DateTime date) => s.locale.languageCode == 'vi'
            ? 'Th${date.month}'
            : shortMonths[date.month - 1];
        final startOffset = -(today.weekday - 1) - (weeks - 1) * 7;
        final months = <int, DateTime>{};
        for (var index = 0; index < weeks * 7; index++) {
          final date = activityDate(today, startOffset + index);
          if (!date.isAfter(today) && date.day == 1) months[index ~/ 7] = date;
        }
        if (!months.keys.any((week) => week < 4)) {
          months[0] = activityDate(today, startOffset);
        }
        final empty = Color.lerp(
          theme.surfaceElevated,
          theme.textSecondary,
          .20,
        )!;
        final future = Color.lerp(
          theme.surfaceElevated,
          theme.textSecondary,
          .10,
        )!;
        Color color(int level) => Color.lerp(empty, theme.primary, level / 4)!;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Semantics(
              image: true,
              label: s.t('{n} practice attempts in the last {weeks} weeks', {
                'n': total,
                'weeks': weeks,
              }),
              child: InkWell(
                onTap: onTap,
                borderRadius: AppRadius.borderSm,
                child: Padding(
                  padding: EdgeInsets.only(
                    top: labelHeight,
                    left: dayLabelWidth,
                  ),
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          for (final (weekIndex, week) in grid.indexed)
                            Column(
                              children: [
                                for (final (dayIndex, attempts) in week.indexed)
                                  Container(
                                    key: ValueKey(
                                      activityDate(
                                        today,
                                        startOffset + weekIndex * 7 + dayIndex,
                                      ),
                                    ),
                                    margin: const EdgeInsets.all(1),
                                    width: math.max(0, extent - 2),
                                    height: math.max(0, extent - 2),
                                    decoration: BoxDecoration(
                                      color: attempts == null
                                          ? future
                                          : color((attempts / peak * 4).ceil()),
                                      borderRadius: BorderRadius.circular(2),
                                    ),
                                  ),
                              ],
                            ),
                        ],
                      ),
                      for (final day in [0, 2, 4])
                        Positioned(
                          left: -dayLabelWidth,
                          top: day * extent - 2,
                          child: Text(
                            material.narrowWeekdays[(day + 1) % 7],
                            style: Theme.of(context).textTheme.labelSmall,
                          ),
                        ),
                      for (final month in months.entries)
                        Positioned(
                          left: math.min(
                            month.key * extent,
                            math.max(0, weeks * extent - 36),
                          ),
                          top: -labelHeight,
                          child: Text(
                            monthLabel(month.value),
                            maxLines: 1,
                            style: Theme.of(context).textTheme.labelSmall,
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 3,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  s.t('Less'),
                  style: Theme.of(context).textTheme.labelSmall,
                ),
                for (var level = 0; level <= 4; level++)
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: color(level),
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                Text(
                  s.t('More'),
                  style: Theme.of(context).textTheme.labelSmall,
                ),
              ],
            ),
          ],
        );
      },
    );
  }
}

class DueWordsChart extends StatelessWidget {
  const DueWordsChart({required this.counts, super.key});

  final List<int> counts;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    final material = MaterialLocalizations.of(context);
    final peak = counts.fold(1, math.max);
    final today = DateTime.now();
    return Column(
      children: [
        Semantics(
          image: true,
          label: s.t('Words to review over the next {n} days: {counts}', {
            'n': counts.length,
            'counts': counts.join(', '),
          }),
          excludeSemantics: true,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (final (i, count) in counts.indexed)
                Expanded(
                  child: Column(
                    children: [
                      Text(
                        '$count',
                        style: Theme.of(context).textTheme.labelSmall,
                      ),
                      const SizedBox(height: 4),
                      FractionallySizedBox(
                        widthFactor: 0.65,
                        child: Container(
                          height: math.max(2, 48 * count / peak),
                          decoration: BoxDecoration(
                            color: i == 0
                                ? theme.primary
                                : theme.primaryContainer,
                            borderRadius: AppRadius.borderXs,
                          ),
                        ),
                      ),
                      const SizedBox(height: 4),
                      FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          i == 0
                              ? s.t('Today')
                              : material.narrowWeekdays[(today.weekday + i) %
                                    7],
                          maxLines: 1,
                          style: Theme.of(context).textTheme.labelSmall,
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
        if (counts.every((count) => count == 0)) ...[
          const SizedBox(height: 8),
          Text(s.t('No words come due in the next 7 days.')),
        ],
      ],
    );
  }
}
