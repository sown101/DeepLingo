import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../domain/learner_stats.dart';

class ProgressScreen extends StatelessWidget {
  const ProgressScreen({super.key});

  @override
  Widget build(BuildContext context) => _ActivityHistory(
    key: ValueKey(context.watch<SessionManager?>()?.principalId),
  );
}

class _ActivityHistory extends StatefulWidget {
  const _ActivityHistory({super.key});

  @override
  State<_ActivityHistory> createState() => _ActivityHistoryState();
}

class _ActivityHistoryState extends State<_ActivityHistory>
    with RevalidateWhenVisible {
  Future<ActivityCalendar>? _calendar;

  @override
  void initState() {
    super.initState();
    _calendar = context.read<LearnerStatsRepository?>()?.loadActivityCalendar();
  }

  @override
  void revalidate() {
    setState(() {
      _calendar = context
          .read<LearnerStatsRepository?>()
          ?.loadActivityCalendar();
    });
  }

  @override
  Widget build(BuildContext context) {
    final strings = ReviewStrings.of(context);
    final colors = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: Text(strings.t('Progress'))),
      body: FutureBuilder<ActivityCalendar>(
        future: _calendar,
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }
          final calendar = snapshot.data;
          if (calendar == null || snapshot.hasError) {
            return Center(
              child: TextButton(
                onPressed: revalidate,
                child: Text(strings.t('Retry')),
              ),
            );
          }
          return ListView(
            padding: tabBarScrollPadding(context, const EdgeInsets.all(16)),
            children: [
              Text(
                strings.t('{n}-day streak', {'n': calendar.currentStreakDays}),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 4,
                runSpacing: 4,
                children: [
                  for (final day in calendar.days)
                    Tooltip(
                      message:
                          '${MaterialLocalizations.of(context).formatMediumDate(day.date)} · ${day.attempts}',
                      child: Container(
                        width: 16,
                        height: 16,
                        decoration: BoxDecoration(
                          color: day.attempts > 0
                              ? colors.primary
                              : colors.surfaceContainerHighest,
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ),
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}
