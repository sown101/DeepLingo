import 'package:flutter/material.dart';

import '../../../../design_system/components/app_icon.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_radius.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../domain/library_models.dart';
import 'video_status_presentation.dart';

class LibraryVideoCard extends StatelessWidget {
  const LibraryVideoCard({
    required this.video,
    this.onOpen,
    this.onRetry,
    this.onRetryPreparation,
    this.coverage,
    this.isRetrying = false,
    super.key,
  });

  final LibraryVideoSummary video;
  final VoidCallback? onOpen;
  final VoidCallback? onRetry;
  final VoidCallback? onRetryPreparation;
  final VideoCoverage? coverage;
  final bool isRetrying;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final ready = video.processingStatus == VideoProcessingStatus.ready;
    final retryPreparation =
        ready && video.learningStatus == LearningPreparationStatus.failed;
    final retryProcessing =
        video.processingStatus == VideoProcessingStatus.failed &&
        video.failure?.retryable == true;
    final retry = retryPreparation
        ? onRetryPreparation
        : retryProcessing
        ? onRetry
        : null;
    final count = video.learningObjectCount;
    final status = ready
        ? switch (video.learningStatus) {
            LearningPreparationStatus.ready => 'Ready for practice',
            LearningPreparationStatus.processing =>
              'Preparing learning material…',
            LearningPreparationStatus.noContent =>
              'No practice material available',
            LearningPreparationStatus.failed => 'Practice preparation failed',
            _ => count == null ? 'Ready' : 'Ready to watch',
          }
        : VideoStatusPresentation.forStatus(video.processingStatus).label;
    return AppCard(
      key: ValueKey('library-video-${video.libraryItemId}'),
      variant: AppCardVariant.elevated,
      padding: EdgeInsets.zero,
      onTap: ready ? onOpen : null,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ClipRRect(
            borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
            child: LayoutBuilder(
              builder: (context, constraints) => SizedBox(
                height: (constraints.maxWidth * 9 / 16)
                    .clamp(0, 220)
                    .toDouble(),
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    _Thumbnail(url: video.thumbnailUrl),
                    Positioned(
                      left: 8,
                      bottom: 8,
                      child: _ThumbnailLabel(
                        text: s.t(switch (video.languageCode) {
                          'en' => 'English',
                          'zh' => 'Chinese',
                          'vi' => 'Vietnamese',
                          _ => video.languageCode,
                        }),
                      ),
                    ),
                    if (video.durationMs case final int duration
                        when duration > 0)
                      Positioned(
                        right: 8,
                        bottom: 8,
                        child: _ThumbnailLabel(text: _formatDuration(duration)),
                      ),
                  ],
                ),
              ),
            ),
          ),
          Padding(
            padding: AppSpacing.insetBase,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  video.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: AppTypography.headlineSmall,
                ),
                if (coverage case final estimate? when ready) ...[
                  const SizedBox(height: 8),
                  _CoverageBar(coverage: estimate),
                ],
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  alignment: WrapAlignment.spaceBetween,
                  children: [
                    Text(
                      s.t(status),
                      style: AppTypography.caption.copyWith(
                        color: theme.textTertiary,
                      ),
                    ),
                    if (ready &&
                        video.learningStatus ==
                            LearningPreparationStatus.ready &&
                        count != null)
                      Text(
                        s.t(
                          count == 1
                              ? '{n} learning item'
                              : '{n} learning items',
                          {'n': count},
                        ),
                        style: AppTypography.caption.copyWith(
                          color: theme.textTertiary,
                        ),
                      ),
                  ],
                ),
                if (video.processingStatus == VideoProcessingStatus.failed)
                  Text(
                    s.t(
                      video.failure?.displayMessage ?? 'We could not prepare this video. Please try again later.',
                    ),
                    style: AppTypography.bodySmall.copyWith(color: theme.error),
                  ),
                if (retry != null)
                  AppSecondaryButton(
                    label: s.t(
                      isRetrying
                          ? 'Retrying…'
                          : retryPreparation
                          ? 'Retry preparation'
                          : 'Retry',
                    ),
                    onPressed: isRetrying ? null : retry,
                    fullWidth: false,
                    compact: true,
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _ThumbnailLabel extends StatelessWidget {
  const _ThumbnailLabel({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: context.appTheme.surface.withAlpha(235),
      borderRadius: AppRadius.borderSm,
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      child: Text(
        text,
        style: AppTypography.caption.copyWith(fontWeight: FontWeight.w600),
      ),
    ),
  );
}

class _CoverageBar extends StatelessWidget {
  const _CoverageBar({required this.coverage});
  final VideoCoverage coverage;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    final (label, color) = switch (coverage.label) {
      VideoCoverageLabel.suitable => ('Comfortable', theme.success),
      VideoCoverageLabel.challenging => ('Challenging', theme.accent),
      VideoCoverageLabel.hard => ('Hard', theme.error),
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          s.t('{v1} · about {v2} known', {
            'v1': s.t(label),
            'v2': '${(coverage.fraction * 100).round()}%',
          }),
          style: AppTypography.caption,
        ),
        const SizedBox(height: 4),
        LinearProgressIndicator(
          value: coverage.fraction,
          minHeight: 4,
          borderRadius: AppRadius.borderFull,
          color: color,
          backgroundColor: theme.surfaceSubtle,
        ),
      ],
    );
  }
}

class _Thumbnail extends StatelessWidget {
  const _Thumbnail({this.url});

  final String? url;

  @override
  Widget build(BuildContext context) {
    final resolved = url?.trim();
    if (resolved == null || resolved.isEmpty) return const _FallbackThumbnail();
    return Image.network(
      resolved,
      fit: BoxFit.cover,
      errorBuilder: (_, _, _) => const _FallbackThumbnail(),
    );
  }
}

class _FallbackThumbnail extends StatelessWidget {
  const _FallbackThumbnail();

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return ColoredBox(
      color: theme.surfaceSubtle,
      child: Center(
        child: AppIcon(
          Icons.ondemand_video_rounded,
          color: theme.textTertiary,
          size: 28,
        ),
      ),
    );
  }
}

String _formatDuration(int milliseconds) {
  final duration = Duration(milliseconds: milliseconds);
  final minutes = duration.inMinutes;
  final seconds = duration.inSeconds.remainder(60).toString().padLeft(2, '0');
  return '$minutes:$seconds';
}
