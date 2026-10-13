import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/errors/app_failure.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_entrance.dart';
import '../../../design_system/components/app_empty_state.dart';
import '../../../design_system/components/app_error_state.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/components/app_progress_ring.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/learner_skill.dart';
import '../../../design_system/components/app_tab_bar.dart';

class ProgressScreen extends StatefulWidget {
  const ProgressScreen({super.key});

  @override
  State<ProgressScreen> createState() => _ProgressScreenState();
}

class _ProgressScreenState extends State<ProgressScreen>
    with RevalidateWhenVisible {
  late Future<List<LearnerSkillState>> _skills;
  List<LearnerSkillState>? _cached;

  @override
  void initState() {
    super.initState();
    _cached = context.read<ProgressRepository>().cachedSkills;
    _skills = _load();
  }

  /// Background reload: keep the skills on screen if it fails.
  @override
  void revalidate() {
    _load().then((skills) {
      if (mounted) setState(() => _skills = Future.value(skills));
    }, onError: (Object _) {});
  }

  Future<List<LearnerSkillState>> _load() =>
      context.read<ProgressRepository>().loadSkills();

  Future<void> _refresh() async {
    final next = _load();
    setState(() {
      _skills = next;
    });
    try {
      await next;
    } catch (_) {
      // FutureBuilder presents a retryable error.
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(
        title: const Text('Progress'),
        actions: [
          IconButton(
            tooltip: 'Refresh Progress',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _refresh,
          ),
        ],
      ),
      body: FutureBuilder<List<LearnerSkillState>>(
        future: _skills,
        initialData: _cached,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done &&
              !snapshot.hasData) {
            return const AppLoading(message: 'Loading your progress…');
          }
          if (snapshot.hasError) {
            return AppErrorState(
              failure: snapshot.error is AppFailure
                  ? snapshot.error! as AppFailure
                  : const UnknownFailure(),
              onRetry: _refresh,
            );
          }
          final assessed = snapshot.requireData
              .where((state) => state.isAssessed)
              .toList();
          if (assessed.isEmpty) {
            return AppEmptyState(
              title: 'Progress starts with practice',
              message: 'No skill has been assessed yet. Complete a practice activity to see your progress.',
              icon: Icons.insights_outlined,
              actionLabel: 'Open Library',
              onAction: () => context.go(AppRoutes.library),
            );
          }
          return RefreshIndicator(
            onRefresh: _refresh,
            child: ListView(
              padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
              children: [
                Text(
                  'Skills from your practice',
                  style: AppTypography.headlineSmall.copyWith(
                    color: theme.textPrimary,
                  ),
                ),
                const SizedBox(height: AppSpacing.sm),
                Text(
                  'Estimates reflect assessed activities, not a language-level certification.',
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
                const SizedBox(height: AppSpacing.lg),
                for (final (index, state) in assessed.indexed) ...[
                  AppEntrance(
                    index: index,
                    child: AppCard(
                      child: Row(
                        children: [
                          AppProgressRing(
                            progress: state.score,
                            color: index.isOdd ? theme.accent : theme.primary,
                            semanticsLabel:
                                '${_label(state.skill)} practice estimate',
                          ),
                          const SizedBox(width: AppSpacing.lg),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${_label(state.skill)} · ${state.languageCode}',
                                  style: AppTypography.titleMedium.copyWith(
                                    color: theme.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: AppSpacing.xs),
                                Text(
                                  '${state.sampleCount} assessed ${state.sampleCount == 1 ? 'activity' : 'activities'}',
                                  style: AppTypography.caption.copyWith(
                                    color: theme.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: AppSpacing.md),
                ],
                Text(
                  'Speaking and pronunciation appear only after supported assessment evidence exists.',
                  style: AppTypography.caption.copyWith(
                    color: theme.textTertiary,
                  ),
                ),
                const SizedBox(height: AppSpacing.lg),
                AppSecondaryButton(
                  label: 'Open Review',
                  onPressed: () => context.go(AppRoutes.review),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

String _label(LearnerSkill skill) => switch (skill) {
  LearnerSkill.listening => 'Listening',
  LearnerSkill.reading => 'Reading',
  LearnerSkill.vocabulary => 'Vocabulary',
  LearnerSkill.grammar => 'Grammar',
  LearnerSkill.speaking => 'Speaking',
  LearnerSkill.pronunciation => 'Pronunciation',
};
