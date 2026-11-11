import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:just_audio/just_audio.dart';

import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_progress_bar.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/speaking_models.dart';

Color scoreColor(BuildContext context, double score) {
  final theme = context.appTheme;
  if (score >= 80) return theme.success;
  if (score >= 60) return theme.warning;
  return theme.error;
}

class ScoreRing extends StatelessWidget {
  const ScoreRing({required this.score, required this.label, super.key});
  final double score;
  final String label;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final rounded = score.round();
    return Semantics(
      label: '$label $rounded out of 100',
      child: SizedBox(
        width: 76,
        height: 76,
        child: Stack(
          fit: StackFit.expand,
          children: [
            CircularProgressIndicator(
              value: score / 100,
              strokeWidth: 7,
              backgroundColor: theme.surfaceSubtle,
              valueColor: AlwaysStoppedAnimation(scoreColor(context, score)),
            ),
            Center(
              child: Text(
                '$rounded',
                style: AppTypography.headlineSmall.copyWith(color: theme.textPrimary),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class ScoreBars extends StatelessWidget {
  const ScoreBars({required this.scores, super.key});
  final SpeakingScores scores;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final rows = <(String, double?)>[
      ('Accuracy', scores.accuracy),
      ('Fluency', scores.fluency),
      ('Completeness', scores.completeness),
      ('Intonation', scores.prosody),
    ];
    return Column(
      children: [
        for (final (name, value) in rows)
          if (value != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: Row(
                children: [
                  SizedBox(
                    width: 108,
                    child: Text(
                      name,
                      style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
                    ),
                  ),
                  Expanded(
                    child: AppProgressBar(
                      progress: value / 100,
                      color: scoreColor(context, value),
                      semanticsLabel: '$name ${value.round()}',
                    ),
                  ),
                  SizedBox(
                    width: 36,
                    child: Text(
                      '${value.round()}',
                      textAlign: TextAlign.end,
                      style: AppTypography.bodySmall.copyWith(color: theme.textPrimary),
                    ),
                  ),
                ],
              ),
            ),
      ],
    );
  }
}

class WordChips extends StatefulWidget {
  const WordChips({required this.words, super.key});
  final List<SpeakingWord> words;

  @override
  State<WordChips> createState() => _WordChipsState();
}

class _WordChipsState extends State<WordChips> {
  int? _selected;

  static String _label(WordErrorType type) => switch (type) {
    WordErrorType.none => 'Good',
    WordErrorType.mispronunciation => 'Mispronounced',
    WordErrorType.omission => 'Missed',
    WordErrorType.insertion => 'Extra word',
    WordErrorType.unexpectedBreak => 'Unexpected pause',
    WordErrorType.missingBreak => 'Missing pause',
    WordErrorType.monotone => 'Flat intonation',
    WordErrorType.other => 'Check this word',
  };

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final selected = _selected == null ? null : widget.words[_selected!];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: AppSpacing.xs + 2,
          runSpacing: AppSpacing.xs + 2,
          children: [
            for (var index = 0; index < widget.words.length; index++)
              _chip(context, widget.words[index], index),
          ],
        ),
        const SizedBox(height: AppSpacing.sm),
        Text(
          selected == null
              ? 'Tap a word for details. Red words need the most work.'
              : '${selected.word} · ${_label(selected.errorType)} · ${selected.accuracy.round()}/100'
                  '${selected.phonemes.isEmpty ? '' : '  /${selected.phonemes.map((p) => p.phoneme).join(' ')}/'}',
          style: AppTypography.bodySmall.copyWith(
            color: selected == null ? theme.textTertiary : theme.textPrimary,
          ),
        ),
      ],
    );
  }

  Widget _chip(BuildContext context, SpeakingWord word, int index) {
    final theme = context.appTheme;
    final (background, foreground) = switch (word.errorType) {
      WordErrorType.omission => (theme.surface, theme.error),
      WordErrorType.insertion => (theme.surface, theme.textTertiary),
      _ when word.accuracy >= 80 && word.errorType == WordErrorType.none =>
        (theme.successContainer, theme.success),
      _ when word.accuracy >= 60 => (theme.warningContainer, theme.warning),
      _ => (theme.errorContainer, theme.error),
    };
    final isSelected = _selected == index;
    return Semantics(
      button: true,
      selected: isSelected,
      label: '${word.word}, ${_label(word.errorType)}',
      child: InkWell(
        key: ValueKey('word-$index'),
        borderRadius: AppRadius.borderFull,
        onTap: () => setState(() => _selected = isSelected ? null : index),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md, vertical: AppSpacing.xs + 2),
          decoration: BoxDecoration(
            color: background,
            borderRadius: AppRadius.borderFull,
            border: Border.all(
              color: isSelected ? theme.primary : foreground.withAlpha(90),
              width: isSelected ? 2 : 1,
            ),
          ),
          child: Text(
            word.word,
            style: AppTypography.labelMedium.copyWith(
              color: foreground,
              decoration: word.errorType == WordErrorType.omission
                  ? TextDecoration.lineThrough
                  : null,
            ),
          ),
        ),
      ),
    );
  }
}

class MicLevelBar extends StatelessWidget {
  const MicLevelBar({required this.level, super.key});
  final double level;

  @override
  Widget build(BuildContext context) => AppProgressBar(
    progress: level.clamp(0, 1),
    color: context.appTheme.success,
    semanticsLabel: 'Microphone level',
  );
}

/// Plays the learner's own latest attempt from memory (never written to disk).
class RecordingPlaybackButton extends StatefulWidget {
  const RecordingPlaybackButton({required this.wavBytes, super.key});
  final Uint8List wavBytes;

  @override
  State<RecordingPlaybackButton> createState() => _RecordingPlaybackButtonState();
}

class _RecordingPlaybackButtonState extends State<RecordingPlaybackButton> {
  AudioPlayer? _player;
  bool _playing = false;
  StreamSubscription<PlayerState>? _states;

  Future<void> _toggle() async {
    try {
      final player = _player ??= AudioPlayer();
      if (_playing) {
        await player.stop();
        return;
      }
      _states ??= player.playerStateStream.listen((value) {
        final playing = value.playing && value.processingState != ProcessingState.completed;
        if (mounted && playing != _playing) setState(() => _playing = playing);
      });
      await player.setAudioSource(_WavBytesSource(widget.wavBytes));
      await player.play();
    } catch (_) {
      if (mounted) setState(() => _playing = false);
    }
  }

  @override
  void didUpdateWidget(covariant RecordingPlaybackButton oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.wavBytes, widget.wavBytes)) unawaited(_player?.stop());
  }

  @override
  void dispose() {
    unawaited(_states?.cancel());
    unawaited(_player?.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextButton.icon(
    onPressed: _toggle,
    icon: AppIcon(_playing ? Icons.stop_rounded : Icons.hearing_rounded),
    label: Text(_playing ? 'Stop playback' : 'Hear my recording'),
  );
}

// In-memory source keeps the attempt off disk; this just_audio API has been
// stable in practice but is still annotated experimental upstream.
// ignore: experimental_member_use
class _WavBytesSource extends StreamAudioSource {
  _WavBytesSource(this.bytes);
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
