import 'package:flutter/material.dart';

import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_chip.dart';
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
    this.isRetrying = false,
    super.key,
  });

  final LibraryVideoSummary video;
  final VoidCallback? onOpen;
  final VoidCallback? onRetry;
  final bool isRetrying;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final status = VideoStatusPresentation.forStatus(video.processingStatus);

    return AppCard(
      key: ValueKey('library-video-${video.libraryItemId}'),
      padding: AppSpacing.insetMd,
      onTap: video.processingStatus == VideoProcessingStatus.ready
          ? onOpen
          : null,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ClipRRect(
                borderRadius: AppRadius.borderSm,
                child: SizedBox(
                  width: 112,
                  height: 72,
                  child: _Thumbnail(url: video.thumbnailUrl),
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
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      _metadata(video),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: AppTypography.caption.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    AppChip(
                      label: status.label,
                      leading: Icon(
                        status.icon,
                        size: 15,
                        color: status.color(theme),
                      ),
                    ),
                  ],
                ),
              ),
              if (video.processingStatus == VideoProcessingStatus.ready)
                Icon(Icons.chevron_right_rounded, color: theme.textTertiary),
            ],
          ),
          if (video.processingStatus.isProcessing) ...[
            const SizedBox(height: AppSpacing.md),
            LinearProgressIndicator(
              minHeight: 3,
              color: theme.primary,
              backgroundColor: theme.surfaceSubtle,
            ),
          ],
          if (video.processingStatus == VideoProcessingStatus.failed) ...[
            const SizedBox(height: AppSpacing.md),
            Text(
              video.failure?.displayMessage ??
                  'We could not prepare this video. Please try again later.',
              style: AppTypography.bodySmall.copyWith(color: theme.error),
            ),
            if (video.failure?.retryable == true && onRetry != null) ...[
              const SizedBox(height: AppSpacing.sm),
              Align(
                alignment: Alignment.centerLeft,
                child: AppTextButton(
                  label: isRetrying ? 'Retrying…' : 'Retry',
                  icon: Icons.refresh_rounded,
                  onPressed: isRetrying ? null : onRetry,
                ),
              ),
            ],
          ],
          if (video.processingStatus == VideoProcessingStatus.unknown) ...[
            const SizedBox(height: AppSpacing.md),
            Text(
              'This video’s status is temporarily unavailable.',
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
          ],
        ],
      ),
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
        child: Icon(
          Icons.ondemand_video_rounded,
          color: theme.textTertiary,
          size: 28,
        ),
      ),
    );
  }
}

String _metadata(LibraryVideoSummary video) {
  final parts = <String>[
    video.languageCode.toUpperCase(),
    if (video.durationMs case final milliseconds?)
      _formatDuration(milliseconds),
  ];
  return parts.join(' · ');
}

String _formatDuration(int milliseconds) {
  final duration = Duration(milliseconds: milliseconds);
  final minutes = duration.inMinutes;
  final seconds = duration.inSeconds.remainder(60).toString().padLeft(2, '0');
  return '$minutes:$seconds';
}
