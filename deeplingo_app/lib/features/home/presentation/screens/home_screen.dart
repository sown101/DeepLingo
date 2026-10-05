import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_error_state.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../library/domain/library_repository.dart';
import '../../../progress/domain/learner_skill.dart';
import '../../../review/domain/review_models.dart';
import '../../../review/domain/review_repository.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late Future<_HomeData> _data;

  @override
  void initState() {
    super.initState();
    _data = _load();
  }

  Future<_HomeData> _load() async {
    final results = await Future.wait<Object>([
      context.read<ReviewRepository>().previewQueue(maxItems: 1),
      context.read<LibraryRepository>().loadLibrary(),
      context.read<ProgressRepository>().loadSkills(),
    ]);
    return _HomeData(
      review: results[0] as ReviewQueuePreview,
      libraryCount: (results[1] as List).length,
      assessedSkillCount: (results[2] as List<LearnerSkillState>)
          .where((state) => state.isAssessed)
          .length,
    );
  }

  Future<void> _refresh() async {
    final next = _load();
    setState(() {
      _data = next;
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
        title: const Text('Home'),
        actions: [
          IconButton(
            tooltip: 'Refresh Home',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _refresh,
          ),
        ],
      ),
      body: FutureBuilder<_HomeData>(
        future: _data,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return const AppLoading(message: 'Loading your learning journey…');
          }
          if (snapshot.hasError) {
            return AppErrorState(
              failure: snapshot.error is AppFailure
                  ? snapshot.error! as AppFailure
                  : const UnknownFailure(),
              onRetry: _refresh,
            );
          }
          final data = snapshot.requireData;
          final bool hasReviewDue = data.review.availableCount > 0;

          return RefreshIndicator(
            onRefresh: _refresh,
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 600),
                child: ListView(
                  padding: AppSpacing.screenPadding,
                  children: [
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
                            data.libraryCount == 0
                                ? 'Add a video to your Library to begin.'
                                : 'Pick up from your Library. Your videos are ready whenever you are.',
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.textSecondary,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.md),
                          !hasReviewDue
                              ? AppPrimaryButton(
                                  label: data.libraryCount == 0
                                      ? 'Open Library'
                                      : 'Continue in Library',
                                  onPressed: () => context.go(AppRoutes.library),
                                )
                              : AppSecondaryButton(
                                  label: data.libraryCount == 0
                                      ? 'Open Library'
                                      : 'Continue in Library',
                                  onPressed: () => context.go(AppRoutes.library),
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
                            data.assessedSkillCount == 0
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
                            onPressed: () => context.push(AppRoutes.speakingJam),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

class _HomeData {
  const _HomeData({
    required this.review,
    required this.libraryCount,
    required this.assessedSkillCount,
  });
  final ReviewQueuePreview review;
  final int libraryCount;
  final int assessedSkillCount;
}
