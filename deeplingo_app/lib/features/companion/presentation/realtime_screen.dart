import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:just_audio/just_audio.dart';

import '../../../app/router.dart';
import '../../../core/api/api_client.dart';
import '../../../core/audio/speech_recorder.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../plan/presentation/follow_up_list.dart';
import '../application/realtime_cubit.dart';
import '../data/realtime_channel.dart';
import '../domain/companion_models.dart';
import '../domain/realtime_models.dart';
import 'agent_preflight.dart';
import 'session_report.dart';

/// Talk with the agent: realtime voice. The server holds the learner's consent
/// and checks every reply; this screen renders what it sends.
class RealtimeScreen extends StatelessWidget {
  const RealtimeScreen({
    required this.entry,
    this.libraryItemId,
    this.scaffold = true,
    this.connect,
    this.recorders,
    this.player,
    super.key,
  });

  /// False when a host such as the Agent screen draws the page.
  final bool scaffold;
  final CompanionEntry entry;
  final String? libraryItemId;
  final RealtimeConnector? connect;
  final SpeechRecorderFactory? recorders;
  final PcmStreamPlayer? player;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => RealtimeCubit(
      uri: realtimeUri(context.read<ApiClient>().baseUrl),
      accessToken: context.read<SessionManager>().freshAccessToken,
      connect: connect ?? connectIoRealtime,
      recorders: recorders ?? RecordSpeechRecorder.new,
      player: player ?? JustAudioPcmStreamPlayer(),
      entry: entry,
      libraryItemId: libraryItemId,
    ),
    child: RealtimeView(scaffold: scaffold),
  );
}

class RealtimeView extends StatelessWidget {
  const RealtimeView({this.scaffold = true, super.key});

  final bool scaffold;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    return BlocBuilder<RealtimeCubit, RealtimeState>(
      builder: (context, state) {
        final cubit = context.read<RealtimeCubit>();
        final live = state.phase == RealtimePhase.live;
        final seconds = state.secondsLeft;
        final ended = state.ended;
        final clock = live && seconds != null
            ? Text(
                '${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}',
                key: const Key('realtime-clock'),
                semanticsLabel: s.t('Time left'),
                style: AppTypography.caption,
              )
            : null;
        final list = ListView(
          key: const Key('realtime-log'),
          padding: const EdgeInsets.all(AppSpacing.lg),
          children: [
            if (!scaffold && clock != null)
              Align(alignment: Alignment.centerRight, child: clock),
            if (state.topic != null)
              Text(
                s.t('Topic: {topic}', {'topic': state.topic!}),
                style: AppTypography.bodyMedium,
              ),
            Text(
              s.t(
                'Speak freely and the agent answers right away. Saved words you use correctly can update your word progress; nothing else here changes your scores. Use headphones so the agent does not hear itself.',
              ),
              style: AppTypography.caption.copyWith(color: theme.textSecondary),
            ),
            const SizedBox(height: AppSpacing.md),
            if (state.message != null)
              Text(
                s.t(state.message!),
                key: const Key('realtime-error'),
                style: AppTypography.bodySmall.copyWith(color: theme.error),
              ),
            const SizedBox(height: AppSpacing.md),
            // Keyed: the lines above come and go, and the learner's choices must stay.
            AgentPreflight(
              key: const Key('agent-preflight'),
              live: live,
              showTopic: cubit.entry == CompanionEntry.home,
              onTopic: (id) => cubit.topicId = id,
              builder: (context, granted) =>
                  _Controls(state: state, cubit: cubit, granted: granted),
            ),
            for (final card in state.cards) _HelpCard(card),
            for (final line in state.lines)
              Padding(
                padding: const EdgeInsets.only(top: AppSpacing.sm),
                child: Text.rich(
                  TextSpan(
                    children: [
                      TextSpan(
                        text: line.role == RealtimeRole.learner
                            ? '${s.t('You')}: '
                            : '${s.t('Companion')}: ',
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                      TextSpan(text: line.text.trim()),
                    ],
                  ),
                  style: AppTypography.bodyMedium.copyWith(
                    color: line.role == RealtimeRole.learner
                        ? theme.textPrimary
                        : theme.textSecondary,
                  ),
                ),
              ),
            if (ended != null) ...[
              const SizedBox(height: AppSpacing.lg),
              Text(s.t(realtimeEndMessage(ended.reason))),
              if (ended.summary case final summary?) SummaryCard(summary),
              FollowUpList(items: ended.followUps),
              if (ended.analysis case final analysis?)
                SessionAnalysisSection(analysis: analysis),
              AppTextButton(
                label: s.t('View all learning progress'),
                onPressed: () => context.push(AppRoutes.progress),
              ),
            ],
          ],
        );
        if (!scaffold) return list;
        return Scaffold(
          appBar: AppBar(
            title: Text(s.t('Talk with your agent')),
            actions: [
              if (clock != null)
                Center(
                  child: Padding(
                    padding: const EdgeInsets.only(right: AppSpacing.base),
                    child: clock,
                  ),
                ),
            ],
          ),
          body: list,
        );
      },
    );
  }
}

class _Controls extends StatelessWidget {
  const _Controls({
    required this.state,
    required this.cubit,
    required this.granted,
  });
  final RealtimeState state;
  final RealtimeCubit cubit;
  final bool granted;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    if (state.phase == RealtimePhase.live) {
      Widget button(String label, VoidCallback onPressed, {IconData? icon}) =>
          AppSecondaryButton(
            label: s.t(label),
            icon: icon,
            fullWidth: false,
            onPressed: onPressed,
          );
      return Wrap(
        spacing: AppSpacing.md,
        runSpacing: AppSpacing.md,
        children: [
          button(
            switch (state.helpStep) {
              0 => 'Hint',
              1 => 'More help',
              _ => 'Show a full example',
            },
            cubit.help,
            icon: Icons.lightbulb_outline_rounded,
          ),
          button('Ideas', cubit.suggest),
          button('Explain', cubit.explain),
          button('Sound natural', cubit.natural),
          AppPrimaryButton(
            label: s.t('End'),
            icon: Icons.stop_rounded,
            fullWidth: false,
            onPressed: cubit.end,
          ),
        ],
      );
    }
    if (!granted) return const SizedBox.shrink();
    final connecting = state.phase == RealtimePhase.connecting;
    return AppPrimaryButton(
      label: connecting
          ? s.t('Connecting…')
          : state.phase == RealtimePhase.idle
          ? s.t('Start')
          : s.t('Start again'),
      icon: Icons.mic_rounded,
      isLoading: connecting,
      onPressed: connecting ? null : cubit.start,
    );
  }
}

class _HelpCard extends StatelessWidget {
  const _HelpCard(this.card);
  final RealtimeCard card;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final (Color border, List<Widget> children) = switch (card) {
      RealtimeCorrection(:final correction) => (
        theme.error,
        [
          Text(s.t('Try saying it this way'), style: AppTypography.caption),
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
      RealtimeHint(:final hints) => (
        theme.primary,
        [
          Text(s.t('Hint'), style: AppTypography.caption),
          if (hints.question != null) Text(hints.question!),
          if (hints.items.isNotEmpty)
            Text(
              hints.items
                  .map(
                    (item) => item.meaning == null
                        ? item.text
                        : '${item.text} (${item.meaning})',
                  )
                  .join(', '),
              style: AppTypography.bodySmall,
            ),
          if (hints.frame != null)
            Text(
              hints.frame!,
              style: AppTypography.bodyMedium.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
          if (hints.frameReason != null)
            Text(hints.frameReason!, style: AppTypography.caption),
          if (hints.modelSentence != null)
            Text(
              s.t('Example: {model_sentence}', {
                'model_sentence': hints.modelSentence!,
              }),
            ),
        ],
      ),
      RealtimeIdeas(:final items, :final natural) => (
        theme.primary,
        [
          Text(
            natural
                ? s.t('More natural ways to say it')
                : s.t('Things you could say'),
            style: AppTypography.caption,
          ),
          for (final item in items) ...[
            Text(
              item.sentence,
              style: AppTypography.bodyMedium.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            Text(
              item.explanation,
              style: AppTypography.caption.copyWith(color: theme.textSecondary),
            ),
          ],
        ],
      ),
      RealtimeGrammar(:final explanation, :final example) => (
        theme.border,
        [
          Text(s.t('Why'), style: AppTypography.caption),
          Text(explanation),
          if (example != null)
            Text(
              example,
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
          Text(
            s.t('AI explanation, not yet checked.'),
            style: AppTypography.caption.copyWith(color: theme.textSecondary),
          ),
        ],
      ),
      RealtimeLookedUp(:final words) => (
        theme.border,
        [
          for (final word in words) ...[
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
        ],
      ),
      _ => (theme.border, const <Widget>[]),
    };
    return Container(
      margin: const EdgeInsets.only(top: AppSpacing.md),
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: theme.surface,
        borderRadius: AppRadius.borderLg,
        border: Border.all(color: border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: children,
      ),
    );
  }
}

/// Plays streamed PCM as short in-memory WAV segments on one just_audio
/// playlist, so speech starts before the companion's turn is complete.
/// Nothing is written to disk; playback failures leave the session running.
class JustAudioPcmStreamPlayer implements PcmStreamPlayer {
  static const segmentSeconds = 0.3;

  AudioPlayer? _player;
  final BytesBuilder _buffer = BytesBuilder(copy: false);
  int _bufferRate = 24000;
  Future<void> _queue = Future.value();

  @override
  void add(Uint8List pcm16, int sampleRate) {
    if (sampleRate != _bufferRate) {
      _emit();
      _bufferRate = sampleRate;
    }
    _buffer.add(pcm16);
    if (_buffer.length >= (_bufferRate * 2 * segmentSeconds).round()) _emit();
  }

  @override
  void endOfTurn() => _emit();

  void _emit() {
    if (_buffer.isEmpty) return;
    final wav = wavFromPcm16(_buffer.takeBytes(), sampleRate: _bufferRate);
    _enqueue(() async {
      final player = _player ??= AudioPlayer();
      // A finished playlist starts over so it does not grow for the whole session.
      final idle =
          !player.playing ||
          player.processingState == ProcessingState.completed;
      if (idle) await player.clearAudioSources();
      await player.addAudioSource(_WavSegment(wav));
      if (idle) {
        await player.seek(Duration.zero, index: 0);
        unawaited(player.play());
      }
    });
  }

  @override
  Future<void> flush() {
    _buffer.clear();
    return _enqueue(() async {
      final player = _player;
      if (player == null) return;
      await player.stop();
      await player.clearAudioSources();
    });
  }

  @override
  Future<void> dispose() {
    _buffer.clear();
    return _enqueue(() async => _player?.dispose());
  }

  Future<void> _enqueue(Future<void> Function() step) =>
      _queue = _queue.then((_) => step()).catchError((Object _) {
        // Playback is a convenience; the transcript keeps the session usable.
      });
}

// In-memory source; this just_audio API is annotated experimental upstream.
// ignore: experimental_member_use
class _WavSegment extends StreamAudioSource {
  _WavSegment(this.bytes);
  final Uint8List bytes;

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
      contentType: 'audio/wav',
    );
  }
}
