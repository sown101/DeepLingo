import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:just_audio/just_audio.dart';

import '../../../app/router.dart';
import '../../../core/audio/speech_recorder.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/companion_cubit.dart';
import '../domain/companion_models.dart';
import '../domain/companion_repository.dart';
import '../../plan/presentation/follow_up_list.dart';
import '../../../design_system/components/app_voice_orb.dart';

/// Turn-based voice conversation with the agent, opened from a video, Review or Home.
///
/// [scaffold] false is for hosts that draw their own page (the Agent screen and
/// the dock). [autoStart] false waits for the learner to ask, as the dock does.
class CompanionScreen extends StatelessWidget {
  const CompanionScreen({
    required this.entry,
    this.libraryItemId,
    this.scaffold = true,
    this.autoStart = true,
    this.compact = false,
    this.onLeave,
    this.recorders,
    this.player,
    super.key,
  });

  final CompanionEntry entry;
  final String? libraryItemId;
  final bool scaffold;
  final bool autoStart;

  /// A small panel: no voice orb, so the controls fit a short space.
  final bool compact;
  final VoidCallback? onLeave;
  final SpeechRecorderFactory? recorders;
  final CompanionReplyPlayer? player;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) {
      final cubit = CompanionCubit(
        repository: context.read<CompanionRepository>(),
        recorders: recorders ?? RecordSpeechRecorder.new,
        player: player ?? JustAudioReplyPlayer(),
        entry: entry,
        libraryItemId: libraryItemId,
        waitForLearner: !autoStart,
      );
      if (autoStart) cubit.start();
      return cubit;
    },
    child: CompanionView(
      scaffold: scaffold,
      compact: compact,
      onLeave: onLeave,
    ),
  );
}

class CompanionView extends StatelessWidget {
  const CompanionView({
    this.scaffold = true,
    this.compact = false,
    this.onLeave,
    super.key,
  });

  final bool scaffold;
  final bool compact;
  final VoidCallback? onLeave;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    return BlocBuilder<CompanionCubit, CompanionState>(
      builder: (context, state) {
        final cubit = context.read<CompanionCubit>();
        final latest = state.latest;
        final header = Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.sm,
            AppSpacing.lg,
            0,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (latest != null) ...[
                Text(
                  s.t('Turn {turn} of {max_turns}', {
                    'turn': latest.turn,
                    'max_turns': latest.maxTurns,
                  }),
                  key: const Key('companion-turn-count'),
                  style: AppTypography.caption.copyWith(
                    color: theme.textTertiary,
                  ),
                ),
                Text(
                  s.t('Topic: {topic}', {'topic': latest.topic}),
                  style: AppTypography.bodyMedium,
                ),
              ],
              Text(
                s.t(
                  'Practice only: nothing here changes your scores or reviews.',
                ),
                style: AppTypography.caption.copyWith(
                  color: theme.textTertiary,
                ),
              ),
            ],
          ),
        );
        final ready = state.phase == CompanionPhase.ready
            ? Padding(
                padding: const EdgeInsets.all(AppSpacing.lg),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      s.t(
                        'Talk about your study part: what happens in it and your own experience.',
                      ),
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppPrimaryButton(
                      key: const Key('companion-begin'),
                      label: s.t('Start talking'),
                      icon: Icons.mic_rounded,
                      onPressed: cubit.start,
                    ),
                  ],
                ),
              )
            : null;
        final log = <Widget>[
          for (var index = 0; index < state.turns.length; index++)
            _TurnView(
              turn: state.turns[index],
              supportShown: state.supportShown.contains(index),
              onToggleSupport: () => cubit.toggleSupport(index),
              onReplay: () => cubit.replay(index),
            ),
          if (state.phase == CompanionPhase.starting)
            _Status(text: s.t('Starting the conversation…')),
          if (state.phase == CompanionPhase.thinking)
            _Status(text: s.t('Listening and thinking…')),
          if (state.message case final message?)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.md),
              child: Text(
                s.t(message),
                key: const Key('companion-message'),
                style: AppTypography.bodyMedium.copyWith(color: theme.error),
              ),
            ),
        ];
        final help = <Widget>[
          if (latest != null &&
              !latest.finished &&
              (state.phase == CompanionPhase.idle ||
                  state.phase == CompanionPhase.recording))
            _HintLadder(
              turn: latest,
              level: state.hintLevel,
              onNext: cubit.nextHint,
            ),
          if (latest != null && latest.finished && latest.followUps.isNotEmpty)
            FollowUpList(items: latest.followUps),
        ];
        final controls = <Widget>[
          if (state.phase != CompanionPhase.ready) ...[
            if (!compact)
              Center(
                child: AppVoiceOrb(
                  size: 64,
                  state: switch (state.phase) {
                    CompanionPhase.recording => AppVoiceOrbState.listening,
                    CompanionPhase.thinking ||
                    CompanionPhase.starting => AppVoiceOrbState.thinking,
                    _ => AppVoiceOrbState.idle,
                  },
                ),
              ),
            Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  switch (state.phase) {
                    CompanionPhase.idle => AppPrimaryButton(
                      label: s.t('Tap to speak'),
                      icon: Icons.mic_rounded,
                      fullWidth: true,
                      onPressed: cubit.startRecording,
                    ),
                    CompanionPhase.recording => AppPrimaryButton(
                      label: s.t('Tap to send ({v1}s)', {
                        'v1': state.secondsLeft,
                      }),
                      icon: Icons.send_rounded,
                      fullWidth: true,
                      onPressed: cubit.stopRecording,
                    ),
                    CompanionPhase.finished ||
                    CompanionPhase.failed => AppSecondaryButton(
                      label: s.t('Start a new conversation'),
                      fullWidth: true,
                      onPressed: cubit.start,
                    ),
                    _ => const SizedBox.shrink(),
                  },
                  AppTextButton(
                    key: const Key('companion-leave'),
                    label: s.t(scaffold ? 'Leave' : 'End conversation'),
                    onPressed: () => _leave(context, cubit),
                  ),
                ],
              ),
            ),
          ],
        ];
        // A small panel scrolls as one piece; a full page keeps the controls in view.
        final body = compact
            ? ListView(
                key: const Key('companion-log'),
                padding: const EdgeInsets.only(bottom: AppSpacing.sm),
                children: [
                  header,
                  ?ready,
                  Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: log,
                    ),
                  ),
                  ...help,
                  ...controls,
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  header,
                  ?ready,
                  Expanded(
                    child: ListView(
                      key: const Key('companion-log'),
                      padding: const EdgeInsets.all(AppSpacing.lg),
                      children: log,
                    ),
                  ),
                  ...help,
                  ...controls,
                ],
              );
        if (!scaffold) return body;
        return Scaffold(
          backgroundColor: theme.bg,
          appBar: AppBar(title: Text(s.t('Talk with your companion'))),
          body: SafeArea(child: body),
        );
      },
    );
  }

  void _leave(BuildContext context, CompanionCubit cubit) {
    if (onLeave != null) {
      onLeave!();
      return;
    }
    context.go(
      cubit.libraryItemId == null
          ? AppRoutes.home
          : AppRoutes.libraryVideoPath(cubit.libraryItemId!),
    );
  }
}

class _Status extends StatelessWidget {
  const _Status({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: AppSpacing.md),
    child: Row(
      children: [
        const SizedBox(
          width: 16,
          height: 16,
          child: CircularProgressIndicator(strokeWidth: 2),
        ),
        const SizedBox(width: AppSpacing.sm),
        Text(text, style: AppTypography.bodySmall),
      ],
    ),
  );
}

class _TurnView extends StatelessWidget {
  const _TurnView({
    required this.turn,
    required this.supportShown,
    required this.onToggleSupport,
    required this.onReplay,
  });

  final CompanionTurn turn;
  final bool supportShown;
  final VoidCallback onToggleSupport;
  final VoidCallback onReplay;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final correction = turn.correction;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (turn.learnerTranscript case final said?)
          _Bubble(
            alignment: Alignment.centerRight,
            color: theme.primary,
            child: Text(
              said,
              style: AppTypography.bodyMedium.copyWith(color: theme.onPrimary),
            ),
          ),
        if (correction != null)
          _Bubble(
            alignment: Alignment.centerRight,
            color: theme.surface,
            borderColor: theme.error,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  correction.quote,
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.error,
                    decoration: TextDecoration.lineThrough,
                  ),
                ),
                Text(
                  correction.suggestion,
                  style: AppTypography.bodyMedium.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                Text(correction.note, style: AppTypography.caption),
              ],
            ),
          ),
        for (final word in turn.lookedUp)
          _Bubble(
            alignment: Alignment.centerLeft,
            color: theme.primaryContainer,
            child: Semantics(
              label: word.headword,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    word.headword,
                    style: AppTypography.bodyMedium.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  for (final sense in word.senses.take(3))
                    Text(
                      sense.partOfSpeech == null
                          ? sense.text
                          : '(${sense.partOfSpeech}) ${sense.text}',
                      style: AppTypography.bodySmall,
                    ),
                  if (word.sourceName case final source?)
                    Text(
                      '${s.t('Source:')} $source'
                      '${word.sourceLicense == null ? '' : ', ${word.sourceLicense}'}',
                      style: AppTypography.caption.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                ],
              ),
            ),
          ),
        if (turn.usedItems.isNotEmpty)
          Align(
            alignment: Alignment.centerRight,
            child: Text(
              s.t('Nice! You used: {v1}', {
                'v1': turn.usedItems.map((item) => item.text).join(', '),
              }),
              style: AppTypography.caption.copyWith(color: theme.success),
            ),
          ),
        _Bubble(
          alignment: Alignment.centerLeft,
          color: theme.surface,
          borderColor: theme.border,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                turn.reply,
                style: AppTypography.titleMedium.copyWith(
                  color: theme.textPrimary,
                ),
              ),
              if (supportShown)
                Text(
                  turn.replySupport,
                  key: const Key('companion-support'),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              Wrap(
                spacing: AppSpacing.xs,
                children: [
                  if (turn.audio != null)
                    TextButton.icon(
                      onPressed: onReplay,
                      icon: const AppIcon(Icons.volume_up_rounded, size: 18),
                      label: Text(s.t('Play again')),
                    ),
                  TextButton(
                    onPressed: onToggleSupport,
                    child: Text(s.t('Vietnamese')),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({
    required this.alignment,
    required this.color,
    required this.child,
    this.borderColor,
  });

  final Alignment alignment;
  final Color color;
  final Color? borderColor;
  final Widget child;

  @override
  Widget build(BuildContext context) => Align(
    alignment: alignment,
    child: Container(
      margin: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      padding: const EdgeInsets.all(AppSpacing.md),
      constraints: const BoxConstraints(maxWidth: 420),
      decoration: BoxDecoration(
        color: color,
        borderRadius: AppRadius.borderLg,
        border: borderColor == null ? null : Border.all(color: borderColor!),
      ),
      child: child,
    ),
  );
}

/// The four-step ladder for the learner's next answer, opened one level at a time.
class _HintLadder extends StatelessWidget {
  const _HintLadder({
    required this.turn,
    required this.level,
    required this.onNext,
  });
  final CompanionTurn turn;
  final int level;
  final VoidCallback onNext;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final hints = turn.hints;
    if (hints.levels == 0) return const SizedBox.shrink();
    return Container(
      key: const Key('companion-hints'),
      margin: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: theme.surfaceSubtle,
        borderRadius: AppRadius.borderLg,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (level >= 1 && hints.question != null) Text(hints.question!),
          if (level >= 2)
            for (final item in hints.items)
              Text(
                item.meaning == null
                    ? item.text
                    : '${item.text} — ${item.meaning}',
                style: AppTypography.bodyMedium.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
          if (level >= 3 && hints.frame != null) ...[
            Text(
              hints.frame!,
              style: AppTypography.bodyMedium.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            if (hints.frameReason != null)
              Text(hints.frameReason!, style: AppTypography.caption),
          ],
          if (level >= 4 && hints.modelSentence != null) ...[
            Text(hints.modelSentence!),
            Text(
              s.t('Now say it in your own words.'),
              style: AppTypography.caption,
            ),
          ],
          if (level < 4)
            TextButton(
              onPressed: onNext,
              child: Text(
                level == 0 ? s.t('Need a hint?') : s.t('Another hint'),
              ),
            ),
        ],
      ),
    );
  }
}

/// Plays reply audio from memory; nothing is written to disk.
class JustAudioReplyPlayer implements CompanionReplyPlayer {
  AudioPlayer? _player;

  @override
  Future<void> play(CompanionAudio audio) async {
    final player = _player ??= AudioPlayer();
    await player.stop();
    await player.setAudioSource(_BytesSource(audio.bytes, audio.mimeType));
    unawaited(player.play());
  }

  @override
  Future<void> stop() async => _player?.stop();

  @override
  Future<void> dispose() async => _player?.dispose();
}

// In-memory source keeps the reply off disk; this just_audio API has been
// stable in practice but is still annotated experimental upstream.
// ignore: experimental_member_use
class _BytesSource extends StreamAudioSource {
  _BytesSource(this.bytes, this.contentType);
  final Uint8List bytes;
  final String contentType;

  @override
  // ignore: experimental_member_use
  Future<StreamAudioResponse> request([int? start, int? end]) async {
    final from = start ?? 0;
    final to = end ?? bytes.length;
    // ignore: experimental_member_use
    return StreamAudioResponse(
      sourceLength: bytes.length,
      contentLength: to - from,
      offset: from,
      stream: Stream.value(bytes.sublist(from, to)),
      contentType: contentType,
    );
  }
}
