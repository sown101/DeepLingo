import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:just_audio/just_audio.dart';

import '../../../app/router.dart';
import '../../../core/audio/speech_recorder.dart';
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

/// Voice companion conversation (ADR-018), opened from a video, Review or Home.
class CompanionScreen extends StatelessWidget {
  const CompanionScreen({
    required this.entry,
    this.libraryItemId,
    this.recorders,
    this.player,
    super.key,
  });

  final CompanionEntry entry;
  final String? libraryItemId;
  final SpeechRecorderFactory? recorders;
  final CompanionReplyPlayer? player;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => CompanionCubit(
      repository: context.read<CompanionRepository>(),
      recorders: recorders ?? RecordSpeechRecorder.new,
      player: player ?? JustAudioReplyPlayer(),
      entry: entry,
      libraryItemId: libraryItemId,
    )..start(),
    child: const CompanionView(),
  );
}

class CompanionView extends StatelessWidget {
  const CompanionView({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return BlocBuilder<CompanionCubit, CompanionState>(
      builder: (context, state) {
        final cubit = context.read<CompanionCubit>();
        final latest = state.latest;
        return Scaffold(
          backgroundColor: theme.bg,
          appBar: AppBar(
            title: const Text('Talk with your companion'),
            actions: [
              IconButton(
                key: const Key('companion-realtime'),
                tooltip: 'Reflex practice (trial)',
                icon: const Icon(Icons.bolt_rounded),
                onPressed: () => context.push(
                  AppRoutes.companionPath(
                    cubit.entry,
                    libraryItemId: cubit.libraryItemId,
                    realtime: true,
                  ),
                ),
              ),
              IconButton(
                tooltip: 'What your companion remembers',
                icon: const Icon(Icons.psychology_alt_rounded),
                onPressed: () => context.push(AppRoutes.companionMemory),
              ),
              if (latest != null)
                Center(
                  child: Padding(
                    padding: const EdgeInsets.only(right: AppSpacing.base),
                    child: Text(
                      'Turn ${latest.turn}/${latest.maxTurns}',
                      style: AppTypography.caption.copyWith(
                        color: theme.textTertiary,
                      ),
                    ),
                  ),
                ),
            ],
          ),
          body: SafeArea(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                    AppSpacing.lg,
                    AppSpacing.sm,
                    AppSpacing.lg,
                    0,
                  ),
                  child: Text(
                    latest == null
                        ? 'Practice only: nothing here changes your scores or reviews.'
                        : '${latest.topic}\nPractice only: nothing here changes your scores or reviews.',
                    style: AppTypography.caption.copyWith(
                      color: theme.textTertiary,
                    ),
                  ),
                ),
                if (state.asksForConsent)
                  _ConsentCard(
                    saving: state.consent == ConsentPhase.saving,
                    onDecide: cubit.decideMemory,
                  ),
                if (state.turns.firstOrNull?.memoryUsed case final used?
                    when used.isNotEmpty)
                  ExpansionTile(
                    key: const Key('companion-remembers'),
                    title: Text(
                      'Bạn đồng hành đang nhớ ${used.length} điều về bạn',
                      style: AppTypography.bodySmall,
                    ),
                    children: [
                      for (final note in used)
                        ListTile(dense: true, title: Text(note.text)),
                      TextButton(
                        onPressed: () =>
                            context.push(AppRoutes.companionMemory),
                        child: const Text('Xem hoặc sửa ghi nhớ'),
                      ),
                    ],
                  ),
                Expanded(
                  child: ListView(
                    key: const Key('companion-log'),
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    children: [
                      for (var index = 0; index < state.turns.length; index++)
                        _TurnView(
                          turn: state.turns[index],
                          supportShown: state.supportShown.contains(index),
                          onToggleSupport: () => cubit.toggleSupport(index),
                          onReplay: () => cubit.replay(index),
                        ),
                      if (state.phase == CompanionPhase.starting)
                        const _Status(text: 'Starting the conversation…'),
                      if (state.phase == CompanionPhase.thinking)
                        const _Status(text: 'Listening and thinking…'),
                      if (state.message case final message?)
                        Padding(
                          padding: const EdgeInsets.only(top: AppSpacing.md),
                          child: Text(
                            message,
                            key: const Key('companion-message'),
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.error,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                if (latest != null &&
                    !latest.finished &&
                    (state.phase == CompanionPhase.idle ||
                        state.phase == CompanionPhase.recording))
                  _HintLadder(
                    turn: latest,
                    level: state.hintLevel,
                    onNext: cubit.nextHint,
                  ),
                if (latest != null &&
                    latest.finished &&
                    latest.followUps.isNotEmpty)
                  FollowUpList(items: latest.followUps),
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
                  child: switch (state.phase) {
                    CompanionPhase.idle => AppPrimaryButton(
                      label: 'Tap to speak',
                      icon: Icons.mic_rounded,
                      fullWidth: true,
                      onPressed: cubit.startRecording,
                    ),
                    CompanionPhase.recording => AppPrimaryButton(
                      label: 'Tap to send (${state.secondsLeft}s)',
                      icon: Icons.send_rounded,
                      fullWidth: true,
                      onPressed: cubit.stopRecording,
                    ),
                    CompanionPhase.finished ||
                    CompanionPhase.failed => AppSecondaryButton(
                      label: 'Start a new conversation',
                      fullWidth: true,
                      onPressed: cubit.start,
                    ),
                    _ => const SizedBox.shrink(),
                  },
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _ConsentCard extends StatelessWidget {
  const _ConsentCard({required this.saving, required this.onDecide});
  final bool saving;
  final ValueChanged<bool> onDecide;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Container(
      key: const Key('companion-consent'),
      margin: const EdgeInsets.fromLTRB(
        AppSpacing.lg,
        AppSpacing.sm,
        AppSpacing.lg,
        0,
      ),
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: theme.surfaceSubtle,
        borderRadius: AppRadius.borderLg,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Cho phép bạn đồng hành ghi nhớ?',
            style: AppTypography.titleSmall.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            'Bạn đồng hành có thể ghi lại vài ghi chú ngắn sau mỗi cuộc trò '
            'chuyện: chủ đề bạn thích, lỗi bạn hay gặp, từ bạn đã dùng và cách '
            'bạn muốn được giúp. Không lưu ghi âm hay toàn bộ cuộc trò chuyện. '
            'Ghi chú tự xoá sau 180 ngày; bạn xem, xoá hoặc tắt bất cứ lúc nào.',
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
          ),
          Row(
            children: [
              TextButton(
                onPressed: saving ? null : () => onDecide(true),
                child: const Text('Cho phép'),
              ),
              TextButton(
                onPressed: saving ? null : () => onDecide(false),
                child: const Text('Không, cảm ơn'),
              ),
            ],
          ),
        ],
      ),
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
              label: 'Dictionary: ${word.headword}',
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
                      'Source: $source'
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
              'Nice! You used: ${turn.usedItems.map((item) => item.text).join(', ')}',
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
                      icon: const Icon(Icons.volume_up_rounded, size: 18),
                      label: const Text('Play again'),
                    ),
                  TextButton(
                    onPressed: onToggleSupport,
                    child: Text(
                      supportShown ? 'Hide Vietnamese' : 'Vietnamese',
                    ),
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
            Text('Now say it in your own words.', style: AppTypography.caption),
          ],
          if (level < 4)
            TextButton(
              onPressed: onNext,
              child: Text(level == 0 ? 'Need a hint?' : 'Another hint'),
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
