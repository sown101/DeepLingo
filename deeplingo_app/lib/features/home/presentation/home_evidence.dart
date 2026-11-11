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
    return AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (showActivity)
            if (calendarFailed)
              _Failed(
                message: s.t('Your activity could not be loaded.'),
                retry: retryActivity,
              )
            else if (calendar case final loaded?)
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ActivityHeatmap(calendar: loaded, onTap: openProgress),
                  Text(s.t('{n}-day streak', {'n': loaded.currentStreakDays})),
                ],
              )
            else
              Text(s.t('Loading activity…')),
          if (showActivity && showWords) const Divider(height: 24),
          if (showWords) ...[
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
        ],
      ),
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
