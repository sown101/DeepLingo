import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../onboarding/application/onboarding_bloc.dart';
import '../../words/domain/words.dart';
import '../domain/learner_stats.dart';
import 'activity_charts.dart';

class ProgressScreen extends StatelessWidget {
  const ProgressScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final language = context
        .watch<OnboardingBloc?>()
        ?.state
        .profile
        .learningLanguageCode;
    return _ActivityHistory(
      key: ValueKey((context.watch<SessionManager?>()?.principalId, language)),
      language: language,
    );
  }
}

const _periods = [
  ('1 month', 30, 5),
  ('3 months', 91, 13),
  ('1 year', 365, 53),
];

class _ActivityHistory extends StatefulWidget {
  const _ActivityHistory({required this.language, super.key});

  final String? language;

  @override
  State<_ActivityHistory> createState() => _ActivityHistoryState();
}

class _ActivityHistoryState extends State<_ActivityHistory>
    with RevalidateWhenVisible {
  Future<ActivityCalendar>? _calendar;
  Future<List<MyWord>>? _words;
  Future<List<PronunciationDay>>? _pronunciation;
  int _period = 2;

  void _read() {
    _calendar = context.read<LearnerStatsRepository?>()?.loadActivityCalendar(
      days: activityCalendarDays,
    );
    if (widget.language case final language? when language.isNotEmpty) {
      _words = context.read<WordsRepository?>()?.list(languageCode: language);
      _pronunciation = context
          .read<PronunciationProgressRepository?>()
          ?.loadPronunciation(language);
    }
  }

  @override
  void initState() {
    super.initState();
    _read();
  }

  @override
  void revalidate() => setState(_read);

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(s.t('Progress'))),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: tabBarScrollPadding(context, const EdgeInsets.all(16)),
            children: [
              Wrap(
                spacing: 8,
                children: [
                  for (final (index, (label, _, _)) in _periods.indexed)
                    ChoiceChip(
                      label: Text(s.t(label)),
                      selected: index == _period,
                      onSelected: (_) => setState(() => _period = index),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              FutureBuilder(
                future: _calendar,
                builder: (context, snapshot) {
                  final calendar = snapshot.data;
                  if (snapshot.hasError || _calendar == null) {
                    return _error('Your activity could not be loaded.');
                  }
                  if (calendar == null) return Text(s.t('Loading activity…'));
                  return _ActivityCards(
                    calendar: calendar,
                    days: _periods[_period].$2,
                    weeks: _periods[_period].$3,
                  );
                },
              ),
              if (_words != null)
                FutureBuilder(
                  future: _words,
                  builder: (context, snapshot) {
                    if (snapshot.hasError) {
                      return _error('Your words could not be loaded.');
                    }
                    final words = snapshot.data;
                    if (words == null) return Text(s.t('Loading words…'));
                    final saved = words.where((word) => word.saved).toList();
                    final stages = [0, 0, 0, 0];
                    for (final word in saved) {
                      final stage = switch (word.rung) {
                        0 => 0,
                        1 || 2 => 1,
                        3 => 2,
                        _ => 3,
                      };
                      stages[stage]++;
                    }
                    return Column(
                      children: [
                        _ChartCard(
                          title: s.t('Words'),
                          children: [
                            Text('${saved.length} ${s.t('saved words')}'),
                            for (final (index, label) in [
                              'New',
                              'Recognised',
                              'Used with support',
                              'Used independently',
                            ].indexed)
                              ListTile(
                                dense: true,
                                title: Text(s.t(label)),
                                trailing: Text('${stages[index]}'),
                              ),
                          ],
                        ),
                        _ChartCard(
                          title: s.t('Words to review'),
                          children: [
                            DueWordsChart(
                              counts: dueWordCounts(words, DateTime.now()),
                            ),
                            AppTextButton(
                              label: s.t('Review now'),
                              onPressed: () => context.push(AppRoutes.review),
                            ),
                          ],
                        ),
                      ],
                    );
                  },
                ),
              if (_pronunciation != null)
                FutureBuilder(
                  future: _pronunciation,
                  builder: (context, snapshot) {
                    if (snapshot.hasError) {
                      return _error(
                        'Your pronunciation results could not be loaded.',
                      );
                    }
                    final days = snapshot.data;
                    if (days == null) return const SizedBox.shrink();
                    if (days.isEmpty) {
                      return _ChartCard(
                        title: s.t('Pronunciation'),
                        children: [
                          Text(
                            s.t(
                              'Speak with Tata to see your pronunciation here.',
                            ),
                          ),
                        ],
                      );
                    }
                    return _PronunciationCards(
                      days: days,
                      language: widget.language!,
                    );
                  },
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _error(String message) {
    final s = ReviewStrings.of(context);
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s.t(message)),
          AppTextButton(label: s.t('Retry'), onPressed: revalidate),
        ],
      ),
    );
  }
}

class _ActivityCards extends StatelessWidget {
  const _ActivityCards({
    required this.calendar,
    required this.days,
    required this.weeks,
  });
  final ActivityCalendar calendar;
  final int days;
  final int weeks;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final today = DateTime.now();
    final all = {
      for (final day in calendar.days) activityDate(day.date): day.attempts,
    };
    final counts = List.generate(
      days,
      (i) => all[activityDate(today, i - days + 1)] ?? 0,
    );
    var run = 0;
    var longest = 0;
    for (final count in counts) {
      run = count == 0 ? 0 : run + 1;
      longest = math.max(longest, run);
    }
    final active = counts.where((count) => count > 0).length;
    final total = counts.fold<int>(0, (sum, count) => sum + count);
    final attempts = List.generate(30, (i) {
      final date = activityDate(today, i - 29);
      return (date: date, value: (all[date] ?? 0).toDouble());
    });
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _ChartCard(
          title: s.t('Activity'),
          children: [
            Text(s.t('{n}-day streak', {'n': calendar.currentStreakDays})),
            Text(
              '${s.t('Longest streak')} · ${s.t('{n} days', {'n': longest})}',
            ),
            Text(
              s.t('{n} attempts on {days} days', {'n': total, 'days': active}),
            ),
            const SizedBox(height: 8),
            ActivityHeatmap(calendar: calendar, maxWeeks: weeks),
          ],
        ),
        _ChartCard(
          title: s.t('Attempts per day'),
          children: [
            Text(s.t('Last {n} days', {'n': 30})),
            _Bars(
              points: attempts,
              max: attempts.map((point) => point.value).fold(1.0, math.max),
            ),
          ],
        ),
      ],
    );
  }
}

class _PronunciationCards extends StatelessWidget {
  const _PronunciationCards({required this.days, required this.language});
  final List<PronunciationDay> days;
  final String language;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    const labels = [
      'Pronunciation score',
      'Accuracy',
      'Fluency',
      'Completeness',
      'Prosody',
    ];
    return _ChartCard(
      title: s.t('Pronunciation'),
      children: [
        Text(s.t('score by day')),
        for (final (index, metric) in PronunciationMetric.values.indexed)
          _metric(context, metric, labels[index]),
        Text(s.t('Sessions'), style: Theme.of(context).textTheme.titleMedium),
        _Bars(
          points: [
            for (final day in days)
              (date: day.date, value: day.sessions.toDouble()),
          ],
          max: days.fold(
            1.0,
            (max, day) => math.max(max, day.sessions.toDouble()),
          ),
        ),
      ],
    );
  }

  Widget _metric(
    BuildContext context,
    PronunciationMetric metric,
    String label,
  ) {
    final s = ReviewStrings.of(context);
    final points = [
      for (final day in days)
        if (day.scores[metric] case final value?)
          (date: day.date, value: value),
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s.t(label), style: Theme.of(context).textTheme.titleMedium),
          if (points.isEmpty)
            Text(
              s.t(switch (metric) {
                PronunciationMetric.prosody when !language.startsWith('en') =>
                  'Azure scores prosody only for English.',
                PronunciationMetric.completeness ||
                PronunciationMetric.prosody =>
                  'Shown from your next speaking practice.',
                _ => 'No score yet.',
              }),
            )
          else
            _Bars(points: points, max: 100),
        ],
      ),
    );
  }
}

class _Bars extends StatelessWidget {
  const _Bars({required this.points, required this.max});
  final List<({DateTime date, double value})> points;
  final double max;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final local = MaterialLocalizations.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: SizedBox(
        height: 68,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            for (final point in points)
              Expanded(
                child: Tooltip(
                  message:
                      '${local.formatCompactDate(point.date)} · ${point.value.round()}',
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 1),
                    child: Container(
                      height: math.max(2, point.value / max * 68),
                      decoration: BoxDecoration(
                        color: point.value == 0
                            ? theme.surfaceSubtle
                            : theme.primary,
                        borderRadius: const BorderRadius.vertical(
                          top: Radius.circular(4),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _ChartCard extends StatelessWidget {
  const _ChartCard({required this.title, required this.children});
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 8),
          ...children,
        ],
      ),
    ),
  );
}
