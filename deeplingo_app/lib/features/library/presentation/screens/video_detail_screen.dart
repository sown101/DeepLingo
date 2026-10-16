import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_error_state.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../companion/domain/companion_models.dart';
import '../../application/video_detail_cubit.dart';
import '../../domain/library_models.dart';
import '../../domain/library_repository.dart';
import '../widgets/video_status_presentation.dart';
import '../../../../design_system/components/app_tab_bar.dart';

class VideoDetailScreen extends StatelessWidget {
  const VideoDetailScreen({required this.libraryItemId, super.key});

  final String libraryItemId;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => VideoDetailCubit(
      repository: context.read<LibraryRepository>(),
      libraryItemId: libraryItemId,
    )..load(),
    child: const VideoDetailView(),
  );
}

class VideoDetailView extends StatelessWidget {
  const VideoDetailView({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('Video details')),
      body: SafeArea(
        bottom: false,
        child: BlocBuilder<VideoDetailCubit, VideoDetailState>(
          builder: (context, state) => switch (state.status) {
            VideoDetailLoadStatus.initial || VideoDetailLoadStatus.loading =>
              const AppLoading(message: 'Loading video…'),
            VideoDetailLoadStatus.failure => AppErrorState(
              failure: state.failure!,
              onRetry: context.read<VideoDetailCubit>().load,
            ),
            VideoDetailLoadStatus.loaded => _DetailContent(
              detail: state.detail!,
            ),
          },
        ),
      ),
    );
  }
}

class _DetailContent extends StatelessWidget {
  const _DetailContent({required this.detail});

  final LibraryVideoDetail detail;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return SingleChildScrollView(
      padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppEntrance(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(24),
                  child: AspectRatio(
                    aspectRatio: 16 / 9,
                    child: Stack(
                      fit: StackFit.expand,
                      children: [
                        _DetailThumbnail(url: detail.thumbnailUrl),
                        if (detail.processingStatus ==
                            VideoProcessingStatus.ready)
                          Center(
                            child: Container(
                              width: 64,
                              height: 64,
                              decoration: BoxDecoration(
                                color: theme.accent,
                                shape: BoxShape.circle,
                                boxShadow: const [
                                  BoxShadow(
                                    color: Color(0x4D000000),
                                    blurRadius: 24,
                                    offset: Offset(0, 10),
                                  ),
                                ],
                              ),
                              child: const Icon(
                                Icons.play_arrow_rounded,
                                color: Colors.white,
                                size: 34,
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(height: AppSpacing.xl),
              Text(
                detail.title,
                style: AppTypography.headlineLarge.copyWith(
                  color: theme.textPrimary,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              Wrap(
                spacing: AppSpacing.md,
                runSpacing: AppSpacing.xs,
                children: [
                  _MetaLabel(
                    icon: Icons.language_rounded,
                    label: detail.languageCode.toUpperCase(),
                  ),
                  if (detail.durationMs case final duration?)
                    _MetaLabel(
                      icon: Icons.schedule_rounded,
                      label: _duration(duration),
                    ),
                  _MetaLabel(
                    icon: detail.transcriptAvailable
                        ? Icons.subtitles_rounded
                        : Icons.subtitles_off_rounded,
                    label: detail.transcriptAvailable
                        ? 'Transcript ready'
                        : 'Transcript not ready',
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.xl),
              Builder(
                builder: (context) {
                  final status = VideoStatusPresentation.forStatus(
                    detail.processingStatus,
                  );
                  return AppCard(
                    variant: AppCardVariant.filled,
                    child: Row(
                      children: [
                        Icon(status.icon, color: status.color(theme)),
                        const SizedBox(width: AppSpacing.md),
                        Expanded(
                          child: Text(
                            status.detailMessage,
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.textPrimary,
                            ),
                          ),
                        ),
                      ],
                    ),
                  );
                },
              ),
              if (detail.processingStatus == VideoProcessingStatus.ready) ...[
                const SizedBox(height: AppSpacing.lg),
                AppEntrance(
                  index: 1,
                  child: _ActionTile(
                    title: 'Watch',
                    subtitle: 'With an interactive transcript',
                    icon: Icons.play_arrow_rounded,
                    emphasized: true,
                    onTap: () => context.push(
                      AppRoutes.libraryWatchPath(detail.libraryItemId),
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.sm),
                AppEntrance(
                  index: 2,
                  child: _ActionTile(
                    title: 'Dictation',
                    subtitle: 'Write each sentence you hear',
                    icon: Icons.edit_note_rounded,
                    iconColor: theme.accent,
                    onTap: () => context.push(
                      AppRoutes.libraryWatchPath(
                        detail.libraryItemId,
                        mode: 'dictation',
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.sm),
                AppEntrance(
                  index: 2,
                  child: _ActionTile(
                    title: 'Shadowing',
                    subtitle: 'Repeat sentences after the video',
                    icon: Icons.graphic_eq_rounded,
                    iconColor: theme.warning,
                    onTap: () => context.push(
                      AppRoutes.libraryWatchPath(
                        detail.libraryItemId,
                        mode: 'shadowing',
                      ),
                    ),
                  ),
                ),
              ],
              const SizedBox(height: AppSpacing.lg),
              switch (detail.learningStatus) {
                LearningPreparationStatus.notStarted ||
                LearningPreparationStatus.processing =>
                  const _LearningStatusCard(
                    icon: Icons.sync_rounded,
                    message: 'Preparing learning material.',
                  ),
                LearningPreparationStatus.ready => Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AppEntrance(
                      index: 3,
                      child: _PracticeButton(
                        libraryItemId: detail.libraryItemId,
                        onReturned: () =>
                            context.read<VideoDetailCubit>().load(),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    AppEntrance(
                      index: 4,
                      child: _ActionTile(
                        title: 'Talk about it',
                        subtitle: 'A short voice chat with your companion',
                        icon: Icons.forum_rounded,
                        iconColor: theme.primary,
                        onTap: () => context.push(
                          AppRoutes.companionPath(
                            CompanionEntry.video,
                            libraryItemId: detail.libraryItemId,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
                LearningPreparationStatus.noContent =>
                  const _LearningStatusCard(
                    icon: Icons.menu_book_outlined,
                    message: 'No practice items are available for this video.',
                  ),
                LearningPreparationStatus.failed => const _LearningStatusCard(
                  icon: Icons.error_outline_rounded,
                  message: 'Learning material could not be prepared. Please try again later.',
                  isError: true,
                ),
                LearningPreparationStatus.unknown => const _LearningStatusCard(
                  icon: Icons.help_outline_rounded,
                  message: 'Practice availability is temporarily unavailable.',
                ),
              },
              if (detail.description?.trim().isNotEmpty == true) ...[
                const SizedBox(height: AppSpacing.xl),
                Text(
                  'About this video',
                  style: AppTypography.titleMedium.copyWith(
                    color: theme.textPrimary,
                  ),
                ),
                const SizedBox(height: AppSpacing.sm),
                Text(
                  detail.description!,
                  style: AppTypography.bodyMedium.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _PracticeButton extends StatefulWidget {
  const _PracticeButton({
    required this.libraryItemId,
    required this.onReturned,
  });

  final String libraryItemId;
  final VoidCallback onReturned;

  @override
  State<_PracticeButton> createState() => _PracticeButtonState();
}

class _PracticeButtonState extends State<_PracticeButton> {
  bool _opening = false;

  Future<void> _openPractice() async {
    if (_opening) return;
    setState(() => _opening = true);
    try {
      await context.push(AppRoutes.libraryPracticePath(widget.libraryItemId));
    } finally {
      if (mounted) {
        setState(() => _opening = false);
        widget.onReturned();
      }
    }
  }

  @override
  Widget build(BuildContext context) => _ActionTile(
    title: 'Practice',
    subtitle: 'Words from this video',
    icon: Icons.check_rounded,
    loading: _opening,
    onTap: _opening ? null : _openPractice,
  );
}

/// A tappable row card: icon badge, title and a short description.
class _ActionTile extends StatelessWidget {
  const _ActionTile({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.onTap,
    this.iconColor,
    this.emphasized = false,
    this.loading = false,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final VoidCallback? onTap;
  final Color? iconColor;
  final bool emphasized;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final fg = emphasized ? theme.onPrimary : theme.textPrimary;
    final sub = emphasized
        ? theme.onPrimary.withAlpha(200)
        : theme.textSecondary;
    return Semantics(
      button: true,
      enabled: onTap != null,
      child: AppCard(
        onTap: onTap,
        borderRadius: BorderRadius.circular(18),
        backgroundColor: emphasized ? theme.primary : null,
        borderColor: emphasized ? theme.primary : null,
        padding: const EdgeInsets.all(14),
        child: Row(
          children: [
            Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                color: emphasized
                    ? theme.onPrimary.withAlpha(36)
                    : (iconColor ?? theme.accent),
                borderRadius: BorderRadius.circular(14),
              ),
              child: loading
                  ? const Padding(
                      padding: EdgeInsets.all(12),
                      child: CircularProgressIndicator(
                        strokeWidth: 2.4,
                        color: Colors.white,
                      ),
                    )
                  : Icon(icon, color: Colors.white, size: 22),
            ),
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: AppTypography.titleSmall.copyWith(
                      color: fg,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    subtitle,
                    style: AppTypography.caption.copyWith(color: sub),
                  ),
                ],
              ),
            ),
            Icon(Icons.chevron_right_rounded, color: sub),
          ],
        ),
      ),
    );
  }
}

class _LearningStatusCard extends StatelessWidget {
  const _LearningStatusCard({
    required this.icon,
    required this.message,
    this.isError = false,
  });

  final IconData icon;
  final String message;
  final bool isError;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return AppCard(
      variant: AppCardVariant.filled,
      child: Row(
        children: [
          Icon(icon, color: isError ? theme.error : theme.primary),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Text(
              message,
              style: AppTypography.bodyMedium.copyWith(
                color: theme.textPrimary,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DetailThumbnail extends StatelessWidget {
  const _DetailThumbnail({this.url});

  final String? url;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final resolved = url?.trim();
    if (resolved == null || resolved.isEmpty) {
      return ColoredBox(
        color: theme.surfaceSubtle,
        child: Icon(
          Icons.ondemand_video_rounded,
          color: theme.textTertiary,
          size: 52,
        ),
      );
    }
    return Image.network(
      resolved,
      fit: BoxFit.cover,
      errorBuilder: (_, _, _) => ColoredBox(
        color: theme.surfaceSubtle,
        child: Icon(
          Icons.broken_image_outlined,
          color: theme.textTertiary,
          size: 52,
        ),
      ),
    );
  }
}

class _MetaLabel extends StatelessWidget {
  const _MetaLabel({required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 16, color: theme.textSecondary),
        const SizedBox(width: AppSpacing.xs),
        Text(
          label,
          style: AppTypography.caption.copyWith(color: theme.textSecondary),
        ),
      ],
    );
  }
}

String _duration(int milliseconds) {
  final duration = Duration(milliseconds: milliseconds);
  final minutes = duration.inMinutes;
  final seconds = duration.inSeconds.remainder(60).toString().padLeft(2, '0');
  return '$minutes:$seconds';
}
