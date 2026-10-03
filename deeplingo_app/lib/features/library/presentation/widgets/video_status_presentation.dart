import 'package:flutter/material.dart';

import '../../../../design_system/theme/app_theme_extension.dart';
import '../../domain/library_models.dart';

/// Presentation mapper unifying VideoProcessingStatus display metadata.
class VideoStatusPresentation {
  const VideoStatusPresentation({
    required this.label,
    required this.detailMessage,
    required this.icon,
    required this.colorResolver,
  });

  final String label;
  final String detailMessage;
  final IconData icon;
  final Color Function(AppCustomTheme theme) colorResolver;

  Color color(AppCustomTheme theme) => colorResolver(theme);

  static VideoStatusPresentation forStatus(VideoProcessingStatus status) =>
      switch (status) {
        VideoProcessingStatus.pending => VideoStatusPresentation(
          label: 'Waiting to process',
          detailMessage: 'Waiting to prepare this video.',
          icon: Icons.schedule_rounded,
          colorResolver: (theme) => theme.warning,
        ),
        VideoProcessingStatus.processing => VideoStatusPresentation(
          label: 'Preparing video',
          detailMessage: 'Preparing this video for learning.',
          icon: Icons.sync_rounded,
          colorResolver: (theme) => theme.primary,
        ),
        VideoProcessingStatus.ready => VideoStatusPresentation(
          label: 'Ready',
          detailMessage: 'This video is ready.',
          icon: Icons.check_circle_outline_rounded,
          colorResolver: (theme) => theme.success,
        ),
        VideoProcessingStatus.failed => VideoStatusPresentation(
          label: 'Couldn’t process',
          detailMessage: 'This video could not be prepared.',
          icon: Icons.error_outline_rounded,
          colorResolver: (theme) => theme.error,
        ),
        VideoProcessingStatus.unknown => VideoStatusPresentation(
          label: 'Status unavailable',
          detailMessage: 'Video status is temporarily unavailable.',
          icon: Icons.help_outline_rounded,
          colorResolver: (theme) => theme.textSecondary,
        ),
      };
}
