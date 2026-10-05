import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../../../design_system/components/app_banner.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_empty_state.dart';
import '../../../design_system/components/app_error_state.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../video/domain/video_repository.dart';
import '../application/segment_player.dart';
import '../application/shadowing_cubit.dart';
import '../application/speaking_messages.dart';
import '../data/youtube_segment_player.dart';
import '../domain/speaking_repository.dart';
import 'speaking_feedback.dart';

class ShadowingScreen extends StatelessWidget {
  const ShadowingScreen({
    required this.libraryItemId,
    this.recorders,
    this.players,
    super.key,
  });

  final String libraryItemId;
  final SpeechRecorderFactory? recorders;
  final SegmentPlayerFactory? players;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => ShadowingCubit(
      videos: context.read<VideoRepository>(),
      speaking: context.read<SpeakingRepository>(),
      recorders: recorders ?? RecordSpeechRecorder.new,
      libraryItemId: libraryItemId,
    )..load(),
    child: ShadowingView(players: players ?? YouTubeSegmentPlayer.new),
  );
}

class ShadowingView extends StatefulWidget {
  const ShadowingView({required this.players, super.key});
  final SegmentPlayerFactory players;

  @override
  State<ShadowingView> createState() => _ShadowingViewState();
}

class _ShadowingViewState extends State<ShadowingView> {
  SegmentPlayer? _player;
  StreamSubscription<bool>? _playingSubscription;
  bool _playing = false;
  bool _showTranslation = false;

  void _ensurePlayer(String externalVideoId) {
    if (_player != null) return;
    final player = widget.players(externalVideoId);
    _player = player;
    _playingSubscription = player.playing.listen((value) {
      if (mounted && value != _playing) setState(() => _playing = value);
    });
  }

  @override
  void dispose() {
    unawaited(_playingSubscription?.cancel());
    unawaited(_player?.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return BlocBuilder<ShadowingCubit, ShadowingState>(
      builder: (context, state) {
        final cubit = context.read<ShadowingCubit>();
        if (state.video != null) _ensurePlayer(state.video!.externalVideoId);
        return Scaffold(
          backgroundColor: theme.bg,
          appBar: AppBar(
            title: Text(
              state.video == null ? 'Shadowing' : 'Shadowing · ${state.video!.title}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),
          body: SafeArea(
            child: switch (state) {
              ShadowingState(loading: true) =>
                const AppLoading(message: 'Loading sentences…'),
              ShadowingState(failure: final failure?) =>
                AppErrorState(failure: failure, onRetry: cubit.load),
              ShadowingState(segments: []) => const AppEmptyState(
                title: 'No sentences to shadow',
                message: 'This transcript has no usable sentences.',
                icon: Icons.subtitles_off_rounded,
              ),
              _ => _content(context, state, cubit),
            },
          ),
        );
      },
    );
  }

  Widget _content(BuildContext context, ShadowingState state, ShadowingCubit cubit) {
    final theme = context.appTheme;
    final segment = state.segment!;
    final result = state.result;
    final idle = state.phase == ShadowingPhase.idle;
    return LayoutBuilder(
      builder: (context, constraints) => Column(
        children: [
          SizedBox(
            height: math.min(constraints.maxWidth * 9 / 16, constraints.maxHeight * .32),
            child: Center(
              child: AspectRatio(
                aspectRatio: 16 / 9,
                child: _player?.buildHost() ?? const SizedBox.shrink(),
              ),
            ),
          ),
          Expanded(
            child: ListView(
              padding: AppSpacing.screenPadding,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Sentence ${state.index + 1} of ${state.segments.length}',
                        style: AppTypography.caption.copyWith(color: theme.textSecondary),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Previous sentence',
                      onPressed: idle && state.index > 0 ? () => cubit.select(state.index - 1) : null,
                      icon: const Icon(Icons.chevron_left_rounded),
                    ),
                    IconButton(
                      tooltip: 'Next sentence',
                      onPressed: idle && state.index < state.segments.length - 1
                          ? () => cubit.select(state.index + 1)
                          : null,
                      icon: const Icon(Icons.chevron_right_rounded),
                    ),
                  ],
                ),
                AppCard(
                  variant: AppCardVariant.elevated,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        segment.text,
                        style: AppTypography.headlineSmall.copyWith(color: theme.textPrimary),
                      ),
                      if (segment.translation != null) ...[
                        const SizedBox(height: AppSpacing.sm),
                        InkWell(
                          borderRadius: AppRadius.borderSm,
                          onTap: () => setState(() => _showTranslation = !_showTranslation),
                          child: Text(
                            _showTranslation ? segment.translation! : 'Show translation',
                            style: AppTypography.bodyMedium.copyWith(
                              color: _showTranslation ? theme.textSecondary : theme.primary,
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: AppSpacing.base),
                Row(
                  children: [
                    Expanded(
                      child: AppSecondaryButton(
                        label: _playing ? 'Playing…' : 'Listen',
                        icon: Icons.volume_up_rounded,
                        onPressed: idle ? () => _player?.play(segment.startMs, segment.endMs) : null,
                      ),
                    ),
                    const SizedBox(width: AppSpacing.md),
                    Expanded(
                      child: state.phase == ShadowingPhase.recording
                          ? AppPrimaryButton(
                              key: const ValueKey('stop-recording'),
                              label: 'Stop · ${(state.elapsed.inMilliseconds / 1000).toStringAsFixed(1)}s',
                              icon: Icons.stop_rounded,
                              onPressed: cubit.stopRecording,
                            )
                          : AppPrimaryButton(
                              key: const ValueKey('start-recording'),
                              label: result == null ? 'Record' : 'Record again',
                              icon: Icons.mic_rounded,
                              isLoading: state.phase == ShadowingPhase.assessing,
                              onPressed: idle
                                  ? () {
                                      unawaited(_player?.pause());
                                      unawaited(cubit.startRecording());
                                    }
                                  : null,
                            ),
                    ),
                  ],
                ),
                if (state.phase == ShadowingPhase.recording) ...[
                  const SizedBox(height: AppSpacing.md),
                  MicLevelBar(level: state.level),
                ],
                if (state.message != null) ...[
                  const SizedBox(height: AppSpacing.md),
                  AppBanner(message: state.message!, severity: AppBannerSeverity.warning),
                ],
                if (result != null) ...[
                  const SizedBox(height: AppSpacing.lg),
                  AppCard(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            ScoreRing(score: result.scores.pronunciation, label: 'Pronunciation'),
                            const SizedBox(width: AppSpacing.base),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    bandTitle(result.band),
                                    style: AppTypography.titleLarge.copyWith(color: theme.textPrimary),
                                  ),
                                  Text(
                                    bandHint(result.band),
                                    style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.base),
                        ScoreBars(scores: result.scores),
                        const SizedBox(height: AppSpacing.sm),
                        WordChips(key: ValueKey(result.segmentId), words: result.words),
                        if (state.lastRecording != null)
                          RecordingPlaybackButton(wavBytes: state.lastRecording!),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.base),
                  if (state.index < state.segments.length - 1)
                    AppPrimaryButton(
                      label: 'Next sentence',
                      icon: Icons.arrow_forward_rounded,
                      onPressed: idle ? () => cubit.select(state.index + 1) : null,
                    ),
                ],
                const SizedBox(height: AppSpacing.xl),
                Text(
                  'Tip: listen first, then copy the rhythm and intonation — not just the words.',
                  style: AppTypography.bodySmall.copyWith(color: theme.textTertiary),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
