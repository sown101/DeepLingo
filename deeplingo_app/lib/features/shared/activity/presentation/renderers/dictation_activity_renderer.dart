import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_icon.dart';
import '../../../../../design_system/components/app_buttons.dart';
import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/components/app_text_field.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../application/dictation_playback_controller.dart';
import '../../domain/activity_execution.dart';

/// Renderer for Dictation (Audio-to-Text) activities.
///
/// Renders a bounded source-window dictation without owning media authority.
class DictationActivityRenderer implements ActivityRenderer {
  const DictationActivityRenderer({
    this.playbackState = DictationPlaybackStatus.ready,
    this.playbackProgress = 0.0,
    this.playbackError,
    this.textController,
    this.focusNode,
    this.isSubmitted = false,
    this.onPlayPause,
    this.onReplay,
    this.onSubmitted,
    this.onTextChanged,
    this.playerHost,
  });

  final DictationPlaybackStatus playbackState;
  final double playbackProgress; // 0.0 to 1.0 within source media window
  final String? playbackError;
  final TextEditingController? textController;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final VoidCallback? onPlayPause;
  final VoidCallback? onReplay;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onTextChanged;

  /// The bounded player itself. YouTube needs a visible player of at least 200 px, and an
  /// off-screen or near-transparent WebView may never start, so it is shown in the card.
  final Widget? playerHost;

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    if (activity is! DictationActivity) return const SizedBox.shrink();
    return DictationActivityWidget(
      activity: activity,
      playbackState: playbackState,
      playbackProgress: playbackProgress,
      playbackError: playbackError,
      textController: textController,
      focusNode: focusNode,
      isSubmitted: isSubmitted,
      onPlayPause: onPlayPause,
      onReplay: onReplay,
      onSubmitted: onSubmitted,
      onTextChanged: onTextChanged,
      playerHost: playerHost,
    );
  }
}

class DictationActivityWidget extends StatelessWidget {
  const DictationActivityWidget({
    required this.activity,
    this.playbackState = DictationPlaybackStatus.ready,
    this.playbackProgress = 0.0,
    this.playbackError,
    this.textController,
    this.focusNode,
    this.isSubmitted = false,
    this.onPlayPause,
    this.onReplay,
    this.onSubmitted,
    this.onTextChanged,
    this.playerHost,
    super.key,
  });

  final DictationActivity activity;
  final DictationPlaybackStatus playbackState;
  final double playbackProgress;
  final String? playbackError;
  final TextEditingController? textController;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final VoidCallback? onPlayPause;
  final VoidCallback? onReplay;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onTextChanged;
  final Widget? playerHost;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final isPlaying = playbackState == DictationPlaybackStatus.playing;
    final controlsEnabled =
        playbackState != DictationPlaybackStatus.initializing &&
        playbackState != DictationPlaybackStatus.error;

    // Window duration calculation for presentation
    final durationSeconds =
        ((activity.audio.endMs - activity.audio.startMs) / 1000)
            .toStringAsFixed(1);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Activity Instruction
        Text(
          activity.prompt,
          style: AppTypography.activityPrompt.copyWith(
            color: theme.textPrimary,
          ),
        ),
        const SizedBox(height: AppSpacing.lg),

        // Decoupled Audio Playback Window Card
        AppCard(
          padding: const EdgeInsets.all(AppSpacing.lg),
          backgroundColor: theme.surfaceSubtle,
          child: Column(
            children: [
              if (playerHost case final host?) ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(AppRadius.md),
                  child: SizedBox(
                    key: const Key('dictation-player-host'),
                    height: 200,
                    width: double.infinity,
                    child: IgnorePointer(child: host),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
              ],
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  // Play/Pause Action
                  Semantics(
                    button: true,
                    label: isPlaying
                        ? 'Pause audio segment'
                        : 'Play audio segment',
                    child: Tooltip(
                      message: isPlaying
                          ? 'Pause audio segment'
                          : 'Play audio segment',
                      child: Material(
                        color: theme.primary,
                        shape: const CircleBorder(),
                        child: InkWell(
                          customBorder: const CircleBorder(),
                          onTap: controlsEnabled ? onPlayPause : null,
                          child: Padding(
                            padding: const EdgeInsets.all(AppSpacing.md),
                            child: AppIcon(
                              isPlaying
                                  ? Icons.pause_rounded
                                  : Icons.play_arrow_rounded,
                              color: theme.onPrimary,
                              size: 32,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.lg),
                  // Replay Action
                  AppIconButton(
                    icon: Icons.replay_rounded,
                    tooltip: 'Replay audio segment',
                    onPressed: controlsEnabled ? onReplay : null,
                    size: 26,
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.md),

              // Playback Timeline Window Visualization
              Container(
                height: 4,
                width: double.infinity,
                decoration: BoxDecoration(
                  color: theme.border,
                  borderRadius: AppRadius.borderFull,
                ),
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    return Align(
                      alignment: Alignment.centerLeft,
                      child: Container(
                        width:
                            constraints.maxWidth *
                            playbackProgress.clamp(0.0, 1.0),
                        decoration: BoxDecoration(
                          color: theme.primary,
                          borderRadius: AppRadius.borderFull,
                        ),
                      ),
                    );
                  },
                ),
              ),
              const SizedBox(height: AppSpacing.xs),

              // Audio source window metadata label
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    'Segment: ${durationSeconds}s',
                    style: AppTypography.caption.copyWith(
                      color: theme.textSecondary,
                    ),
                  ),
                  Text(
                    'Audio source: ${activity.audio.provider}',
                    style: AppTypography.caption.copyWith(
                      color: theme.textTertiary,
                    ),
                  ),
                ],
              ),
              if (playbackError != null) ...[
                const SizedBox(height: AppSpacing.sm),
                Text(
                  playbackError!,
                  style: AppTypography.bodySmall.copyWith(color: theme.error),
                  textAlign: TextAlign.center,
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.xl),

        // Learner Transcript Input Field
        AppTextField(
          controller: textController,
          focusNode: focusNode,
          label: 'What did you hear?',
          hintText: 'Type the sentence you heard...',
          enabled: !isSubmitted,
          autofocus: true,
          textInputAction: TextInputAction.done,
          onChanged: onTextChanged,
          onSubmitted: onSubmitted,
        ),
      ],
    );
  }
}
