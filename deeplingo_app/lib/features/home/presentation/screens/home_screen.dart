import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_error_state.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../companion/domain/companion_models.dart';
import '../../../library/domain/library_repository.dart';
import '../../../progress/domain/learner_skill.dart';
import '../../../review/domain/review_models.dart';
import '../../../review/domain/review_repository.dart';
import '../../../../design_system/components/app_tab_bar.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with RevalidateWhenVisible {
  ReviewQueuePreview? _review;
  int? _libraryCount;
  int? _assessedSkillCount;
  Object? _error;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    // Last known values render immediately; the load below revalidates them.
    _review = context.read<ReviewRepository>().cachedPreview(maxItems: 1);
    _libraryCount = context.read<LibraryRepository>().cachedLibrary?.length;
    final skills = context.read<ProgressRepository>().cachedSkills;
    _assessedSkillCount = skills == null ? null : _assessedCount(skills);
    _load(explicit: true);
  }

  static int _assessedCount(List<LearnerSkillState> skills) =>
      skills.where((state) => state.isAssessed).length;

  /// Each part renders as soon as it arrives. Explicit loads surface failures;
  /// background revalidation keeps the data already on screen.
  Future<void> _load({required bool explicit}) async {
    final generation = ++_generation;
    if (explicit && _error != null) setState(() => _error = null);
    void apply(VoidCallback update) {
      if (mounted && generation == _generation) setState(update);
    }

    Future<void> part<V>(
      Future<V> request,
      void Function(V value) onValue,
    ) async {
      try {
        final value = await request;
        apply(() => onValue(value));
      } catch (error) {
        if (explicit) apply(() => _error ??= error);
      }
    }

    await Future.wait([
      part(
        context.read<ReviewRepository>().previewQueue(maxItems: 1),
        (value) => _review = value,
      ),
      part(
        context.read<LibraryRepository>().loadLibrary(),
        (value) => _libraryCount = value.length,
      ),
      part(
        context.read<ProgressRepository>().loadSkills(),
        (value) => _assessedSkillCount = _assessedCount(value),
      ),
    ]);
  }

  @override
  void revalidate() => _load(explicit: false);

  Future<void> _refresh() => _load(explicit: true);

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(
        title: const Text('Home'),
        actions: [
          IconButton(
            tooltip: 'Refresh Home',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _refresh,
          ),
        ],
      ),
      body: Builder(
        builder: (context) {
          if (_error case final error?) {
            return AppErrorState(
              failure: error is AppFailure ? error : const UnknownFailure(),
              onRetry: _refresh,
            );
          }
          final libraryCount = _libraryCount;
          final assessedSkillCount = _assessedSkillCount;
          if (libraryCount == null || assessedSkillCount == null) {
            return const AppLoading(message: 'Loading your learning journey…');
          }
          final review = _review;
          final bool hasReviewDue = (review?.availableCount ?? 0) > 0;

          return RefreshIndicator(
            onRefresh: _refresh,
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 600),
                child: ListView(
                  padding: tabBarScrollPadding(
                    context,
                    AppSpacing.screenPadding,
                  ),
                  children: _staggered([
                    Text(
                      'Your next step',
                      style: AppTypography.headlineSmall.copyWith(
                        color: theme.textPrimary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      'Pick up where you left off or practice what is due.',
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    AppCard(
                      variant: hasReviewDue
                          ? AppCardVariant.elevated
                          : AppCardVariant.outlined,
                      backgroundColor: hasReviewDue
                          ? theme.primaryContainer
                          : null,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.auto_stories_rounded,
                                size: 20,
                                color: hasReviewDue
                                    ? theme.primary
                                    : theme.textSecondary,
                              ),
                              const SizedBox(width: AppSpacing.xs),
                              Expanded(
                                child: Text(
                                  'Review',
                                  style: AppTypography.titleLarge.copyWith(
                                    color: theme.textPrimary,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          if (review == null)
                            Row(
                              children: [
                                const SizedBox.square(
                                  dimension: 16,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                ),
                                const SizedBox(width: AppSpacing.xs),
                                Text(
                                  'Checking review…',
                                  style: AppTypography.bodyMedium.copyWith(
                                    color: theme.textSecondary,
                                  ),
                                ),
                              ],
                            )
                          else
                            Text(
                              hasReviewDue
                                  ? 'Review is available now.'
                                  : 'No review is available right now.',
                              style: AppTypography.bodyMedium.copyWith(
                                color: theme.textSecondary,
                              ),
                            ),
                          const SizedBox(height: AppSpacing.md),
                          hasReviewDue
                              ? AppPrimaryButton(
                                  label: 'Open Review',
                                  onPressed: () => context.go(AppRoutes.review),
                                )
                              : AppSecondaryButton(
                                  label: 'Open Review',
                                  onPressed: () => context.go(AppRoutes.review),
                                ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.local_library_rounded,
                                size: 20,
                                color: !hasReviewDue
                                    ? theme.primary
                                    : theme.textSecondary,
                              ),
                              const SizedBox(width: AppSpacing.xs),
                              Expanded(
                                child: Text(
                                  'Continue learning',
                                  style: AppTypography.titleLarge.copyWith(
                                    color: theme.textPrimary,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          Text(
                            libraryCount == 0
                                ? 'Add a video to your Library to begin.'
                                : 'Pick up from your Library. Your videos are ready whenever you are.',
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.textSecondary,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.md),
                          !hasReviewDue
                              ? AppPrimaryButton(
                                  label: libraryCount == 0
                                      ? 'Open Library'
                                      : 'Continue in Library',
                                  onPressed: () =>
                                      context.go(AppRoutes.library),
                                )
                              : AppSecondaryButton(
                                  label: libraryCount == 0
                                      ? 'Open Library'
                                      : 'Continue in Library',
                                  onPressed: () =>
                                      context.go(AppRoutes.library),
                                ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.insights_rounded,
                                size: 20,
                                color: theme.textSecondary,
                              ),
                              const SizedBox(width: AppSpacing.xs),
                              Expanded(
                                child: Text(
                                  'Your progress',
                                  style: AppTypography.titleLarge.copyWith(
                                    color: theme.textPrimary,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          Text(
                            assessedSkillCount == 0
                                ? 'Your practice progress will appear here after assessment.'
                                : 'Practice evidence is available for your skills.',
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.textSecondary,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.md),
                          AppSecondaryButton(
                            label: 'View Progress',
                            onPressed: () => context.go(AppRoutes.progress),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.record_voice_over_rounded,
                                size: 20,
                                color: theme.accent,
                              ),
                              const SizedBox(width: AppSpacing.xs),
                              Expanded(
                                child: Text(
                                  'Speak for one minute',
                                  style: AppTypography.titleLarge.copyWith(
                                    color: theme.textPrimary,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          Text(
                            'Talk about a topic for 60 seconds. Hints pop up with words you have already learned.',
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.textSecondary,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.md),
                          AppSecondaryButton(
                            label: 'Start speaking',
                            icon: Icons.mic_rounded,
                            onPressed: () =>
                                context.push(AppRoutes.speakingJam),
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          AppSecondaryButton(
                            label: 'Talk with your companion',
                            icon: Icons.forum_rounded,
                            onPressed: () => context.push(
                              AppRoutes.companionPath(CompanionEntry.home),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ]),
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Staggers the entrance of Home sections; spacers are left untouched.
List<Widget> _staggered(List<Widget> children) {
  var index = 0;
  return [
    for (final child in children)
      child is SizedBox ? child : AppEntrance(index: index++, child: child),
  ];
}
