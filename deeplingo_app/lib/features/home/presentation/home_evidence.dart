import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../progress/domain/learner_stats.dart';
import '../../progress/presentation/activity_charts.dart';

class HomeEvidence extends StatelessWidget {
  const HomeEvidence({
    required this.calendar,
    required this.showActivity,
    required this.calendarFailed,
    required this.dueCounts,
    required this.showWords,
    required this.wordsFailed,
    required this.retryActivity,
    required this.retryWords,
    required this.openProgress,
    required this.openReview,
    super.key,
  });

  final ActivityCalendar? calendar;
  final bool showActivity;
  final bool calendarFailed;
  final List<int>? dueCounts;
  final bool showWords;
  final bool wordsFailed;
  final VoidCallback retryActivity;
  final VoidCallback retryWords;
  final VoidCallback openProgress;
  final VoidCallback openReview;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (showActivity)
          AppCard(
            variant: AppCardVariant.elevated,
            child: calendarFailed
                ? _Failed(
                    message: s.t('Your activity could not be loaded.'),
                    retry: retryActivity,
                  )
                : calendar == null
                ? Text(s.t('Loading activity…'))
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      ActivityHeatmap(
                        calendar: calendar!,
                        onTap: openProgress,
                        maxWeeks: 13,
                      ),
                      const SizedBox(height: 8),
                      _ActivityFacts(calendar: calendar!),
                    ],
                  ),
          ),
        if (showActivity && showWords) const SizedBox(height: 12),
        if (showWords)
          AppCard(
            variant: AppCardVariant.elevated,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          s.t('Words to review'),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        Text(
                          s.t('Next 7 days'),
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                    AppPrimaryButton(
                      label: s.t('Review now'),
                      onPressed: openReview,
                      fullWidth: false,
                      compact: true,
                    ),
                  ],
                ),
                if (wordsFailed)
                  _Failed(
                    message: s.t('Your words could not be loaded.'),
                    retry: retryWords,
                  )
                else if (dueCounts case final counts?)
                  DueWordsChart(counts: counts)
                else
                  Text(s.t('Loading words…')),
              ],
            ),
          ),
      ],
    );
  }
}

class _ActivityFacts extends StatelessWidget {
  const _ActivityFacts({required this.calendar});

  final ActivityCalendar calendar;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final facts = activityFacts(calendar, DateTime.now(), 365);
    return Text(
      [
        "${s.t('Current streak')} ${s.t('{n} days', {'n': calendar.currentStreakDays})}",
        "${s.t('Longest')} ${s.t('{n} days', {'n': facts.longest})}",
        "${s.t('Practised on')} ${facts.share}% ${s.t('of days')}",
        "${s.t('Average')} ${facts.average}${s.t('/day')}",
      ].join(' · '),
      style: Theme.of(context).textTheme.labelSmall,
    );
  }
}

class _Failed extends StatelessWidget {
  const _Failed({required this.message, required this.retry});

  final String message;
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(message),
      AppTextButton(
        label: ReviewStrings.of(context).t('Retry'),
        onPressed: retry,
      ),
    ],
  );
}
