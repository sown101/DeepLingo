import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_error_state.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/components/app_tab_bar.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../companion/domain/companion_models.dart';
import '../../../library/domain/library_models.dart';
import '../../../library/domain/library_repository.dart';
import '../../../plan/presentation/study_plan_card.dart';
import '../../../progress/domain/learner_skill.dart';
import '../../../progress/domain/learner_stats.dart';
import '../../../review/domain/review_models.dart';
import '../../../review/domain/review_repository.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with RevalidateWhenVisible {
  ReviewQueuePreview? _review;
  int? _libraryCount;
  List<LibraryVideoSummary> _videos = const [];
  int? _assessedSkillCount;
  ActivityCalendar? _calendar;
  Object? _error;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    // Last known values render immediately; the load below revalidates them.
    _review = context.read<ReviewRepository>().cachedPreview(
      maxItems: reviewCountCap,
    );
    final cachedLibrary = context.read<LibraryRepository>().cachedLibrary;
    _libraryCount = cachedLibrary?.length;
    _videos = cachedLibrary ?? const [];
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

    // Secondary panel: a failed or missing calendar never blocks Home.
    final stats = context.read<LearnerStatsRepository?>();
    if (stats != null) {
      stats
          .loadActivityCalendar(days: 7)
          .then((value) => apply(() => _calendar = value))
          .catchError((Object _) {});
    }

    await Future.wait([
      part(
        context.read<ReviewRepository>().previewQueue(
          maxItems: reviewCountCap,
        ),
        (value) => _review = value,
      ),
      part(context.read<LibraryRepository>().loadLibrary(), (value) {
        _libraryCount = value.length;
        _videos = value;
      }),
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
          final continueVideo = _videos
              .where((v) => v.processingStatus == VideoProcessingStatus.ready)
              .firstOrNull;

          return RefreshIndicator(
            onRefresh: _refresh,
            child: SafeArea(
              bottom: false,
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 600),
                  child: ListView(
                    padding: tabBarScrollPadding(
                      context,
                      const EdgeInsets.fromLTRB(20, 16, 20, 24),
                    ),
                    children: _staggered([
                      _Header(onProfile: () => context.go(AppRoutes.profile)),
                      const SizedBox(height: AppSpacing.lg),
                      if (_calendar case final calendar?) ...[
                        _StreakCard(calendar: calendar),
                        const SizedBox(height: AppSpacing.md),
                      ],
                      const StudyPlanCard(),
                      const SizedBox(height: AppSpacing.md),
                      _TodayPlan(
                        review: _review,
                        onOpen: () => context.go(AppRoutes.review),
                      ),
                      const SizedBox(height: AppSpacing.lg),
                      _ContinueWatching(
                        video: continueVideo,
                        libraryEmpty: libraryCount == 0,
                        onOpenVideo: continueVideo == null
                            ? null
                            : () => context.push(
                                AppRoutes.libraryVideoPath(
                                  continueVideo.libraryItemId,
                                ),
                              ),
                        onOpenLibrary: () => context.go(AppRoutes.library),
                      ),
                      const SizedBox(height: AppSpacing.lg),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: _PracticeTile(
                              title: 'Talk with your companion',
                              subtitle: 'Short voice chat',
                              icon: Icons.forum_rounded,
                              background: theme.accentContainer,
                              iconBackground: theme.accent,
                              onTap: () => context.push(
                                AppRoutes.companionPath(CompanionEntry.home),
                              ),
                            ),
                          ),
                          const SizedBox(width: AppSpacing.md),
                          Expanded(
                            child: _PracticeTile(
                              title: 'Speak for one minute',
                              subtitle: 'Hints from your words',
                              icon: Icons.timer_rounded,
                              background: theme.primaryContainer,
                              iconBackground: theme.primary,
                              onTap: () => context.push(AppRoutes.speakingJam),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.md),
                      _ProgressLine(
                        assessedSkillCount: assessedSkillCount,
                        onOpen: () => context.go(AppRoutes.progress),
                      ),
                    ]),
                  ),
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

const _weekdays = [
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  'Sunday',
];
const _months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

class _Header extends StatelessWidget {
  const _Header({required this.onProfile});

  final VoidCallback onProfile;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final now = DateTime.now();
    final greeting = now.hour < 12
        ? 'Good morning'
        : now.hour < 18
        ? 'Good afternoon'
        : 'Good evening';
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${_weekdays[now.weekday - 1]}, ${now.day} ${_months[now.month - 1]}',
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              const SizedBox(height: 2),
              Semantics(
                header: true,
                child: Text(
                  greeting,
                  style: AppTypography.displayMedium.copyWith(
                    color: theme.textPrimary,
                    fontWeight: FontWeight.w800,
                    letterSpacing: -0.6,
                  ),
                ),
              ),
            ],
          ),
        ),
        Semantics(
          button: true,
          label: 'Profile',
          excludeSemantics: true,
          child: InkWell(
            onTap: onProfile,
            customBorder: const CircleBorder(),
            child: Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                color: theme.primaryContainer,
                shape: BoxShape.circle,
              ),
              child: Icon(Icons.person_rounded, color: theme.primary),
            ),
          ),
        ),
      ],
    );
  }
}

class _StreakCard extends StatelessWidget {
  const _StreakCard({required this.calendar});

  final ActivityCalendar calendar;

  static const _letters = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final days = calendar.days;
    final last7 = days.length > 7 ? days.sublist(days.length - 7) : days;
    final streak = calendar.currentStreakDays;
    final active = last7.where((d) => d.attempts > 0).length;
    return AppCard(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      borderRadius: BorderRadius.circular(20),
      child: Row(
        children: [
          Icon(
            Icons.local_fire_department_rounded,
            color: theme.accent,
            size: 30,
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '$streak-day streak',
                  style: AppTypography.titleSmall.copyWith(
                    color: theme.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 6),
                Semantics(
                  label:
                      'Practised on $active of the last ${last7.length} days',
                  child: ExcludeSemantics(
                    child: Row(
                      children: [
                        for (final (index, day) in last7.indexed)
                          Expanded(
                            child: Column(
                              children: [
                                AppEntrance(
                                  index: index,
                                  child: _StreakDot(
                                    active: day.attempts > 0,
                                    today: index == last7.length - 1,
                                  ),
                                ),
                                const SizedBox(height: 3),
                                Text(
                                  _letters[day.date.weekday - 1],
                                  style: AppTypography.caption.copyWith(
                                    color: theme.textTertiary,
                                    fontSize: 10,
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _StreakDot extends StatelessWidget {
  const _StreakDot({required this.active, required this.today});

  final bool active;
  final bool today;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Container(
      width: 18,
      height: 18,
      decoration: BoxDecoration(
        color: active ? theme.accent : theme.surface,
        borderRadius: BorderRadius.circular(6),
        border: active
            ? null
            : Border.all(
                color: today ? theme.accent : theme.border,
                width: today ? 2 : 1.4,
              ),
      ),
    );
  }
}

class _TodayPlan extends StatelessWidget {
  const _TodayPlan({required this.review, required this.onOpen});

  final ReviewQueuePreview? review;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final review = this.review;
    final available = review?.availableCount ?? 0;
    final String title;
    final String? subtitle;
    if (review == null) {
      title = 'Checking review…';
      subtitle = null;
    } else if (available > 0) {
      final noun = available == 1 ? 'word' : 'words';
      title = '${reviewCountText(available)} $noun to review';
      subtitle = 'Review is available now.';
    } else {
      title = 'You are all caught up';
      subtitle = 'No review is available right now.';
    }
    return Container(
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        color: theme.primary,
        borderRadius: BorderRadius.circular(24),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'TODAY’S PLAN',
            style: AppTypography.labelSmall.copyWith(
              color: theme.onPrimary.withAlpha(180),
              fontWeight: FontWeight.w700,
              letterSpacing: 1.2,
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          Row(
            children: [
              ExcludeSemantics(
                child: SizedBox.square(
                  dimension: 60,
                  child: TweenAnimationBuilder<double>(
                    tween: Tween(begin: 0, end: available > 0 ? 0.65 : 1),
                    duration: const Duration(milliseconds: 1100),
                    curve: Curves.easeOutCubic,
                    builder: (context, value, _) => CircularProgressIndicator(
                      value: value,
                      strokeWidth: 6,
                      color: theme.accent,
                      backgroundColor: theme.onPrimary.withAlpha(36),
                      strokeCap: StrokeCap.round,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: AppSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: AppTypography.headlineSmall.copyWith(
                        color: theme.onPrimary,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    if (subtitle != null) ...[
                      const SizedBox(height: 4),
                      Text(
                        subtitle,
                        style: AppTypography.bodySmall.copyWith(
                          color: theme.onPrimary.withAlpha(200),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.lg),
          SizedBox(
            width: double.infinity,
            height: 52,
            child: FilledButton.icon(
              style: FilledButton.styleFrom(
                backgroundColor: theme.bg,
                foregroundColor: theme.primary,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                ),
                textStyle: AppTypography.labelLarge.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
              onPressed: onOpen,
              iconAlignment: IconAlignment.end,
              icon: const Icon(Icons.arrow_forward_rounded),
              label: const Text('Open Review'),
            ),
          ),
        ],
      ),
    );
  }
}

class _ContinueWatching extends StatelessWidget {
  const _ContinueWatching({
    required this.video,
    required this.libraryEmpty,
    required this.onOpenVideo,
    required this.onOpenLibrary,
  });

  final LibraryVideoSummary? video;
  final bool libraryEmpty;
  final VoidCallback? onOpenVideo;
  final VoidCallback onOpenLibrary;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final video = this.video;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                'Continue watching',
                style: AppTypography.titleMedium.copyWith(
                  color: theme.textPrimary,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            TextButton(
              onPressed: onOpenLibrary,
              child: Text(
                libraryEmpty ? 'Open Library' : 'Continue in Library',
              ),
            ),
          ],
        ),
        const SizedBox(height: AppSpacing.xs),
        if (video == null)
          Text(
            libraryEmpty
                ? 'Add a video to your Library to begin.'
                : 'Pick up from your Library. Your videos are ready whenever you are.',
            style: AppTypography.bodyMedium.copyWith(
              color: theme.textSecondary,
            ),
          )
        else
          AppCard(
            onTap: onOpenVideo,
            padding: const EdgeInsets.all(10),
            borderRadius: BorderRadius.circular(18),
            child: Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(12),
                  child: Container(
                    width: 96,
                    height: 64,
                    color: const Color(0xFF2E3F39),
                    child: video.thumbnailUrl == null
                        ? Icon(
                            Icons.play_circle_outline_rounded,
                            color: theme.onPrimary.withAlpha(200),
                          )
                        : Image.network(
                            video.thumbnailUrl!,
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => Icon(
                              Icons.play_circle_outline_rounded,
                              color: theme.onPrimary.withAlpha(200),
                            ),
                          ),
                  ),
                ),
                const SizedBox(width: AppSpacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        video.title,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: AppTypography.titleSmall.copyWith(
                          color: theme.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        video.languageCode.toUpperCase(),
                        style: AppTypography.caption.copyWith(
                          color: theme.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
                Icon(Icons.chevron_right_rounded, color: theme.textTertiary),
              ],
            ),
          ),
      ],
    );
  }
}

class _PracticeTile extends StatelessWidget {
  const _PracticeTile({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.background,
    required this.iconBackground,
    required this.onTap,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final Color background;
  final Color iconBackground;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Semantics(
      button: true,
      child: AppCard(
        onTap: onTap,
        variant: AppCardVariant.filled,
        backgroundColor: background,
        borderRadius: BorderRadius.circular(18),
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: iconBackground,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Icon(icon, color: Colors.white, size: 20),
            ),
            const SizedBox(height: AppSpacing.sm),
            Text(
              title,
              style: AppTypography.titleSmall.copyWith(
                color: theme.textPrimary,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              subtitle,
              style: AppTypography.caption.copyWith(
                color: theme.textSecondary,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ProgressLine extends StatelessWidget {
  const _ProgressLine({required this.assessedSkillCount, required this.onOpen});

  final int assessedSkillCount;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return AppCard(
      onTap: onOpen,
      borderRadius: BorderRadius.circular(18),
      padding: const EdgeInsets.all(16),
      child: Row(
        children: [
          Icon(Icons.insights_rounded, color: theme.success),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Your progress',
                  style: AppTypography.titleSmall.copyWith(
                    color: theme.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  assessedSkillCount == 0
                      ? 'Your practice progress will appear here after assessment.'
                      : 'Practice evidence is available for your skills.',
                  style: AppTypography.caption.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: AppSpacing.sm),
          Text(
            'View Progress',
            style: AppTypography.labelMedium.copyWith(
              color: theme.primary,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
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
