import 'dart:async';

import 'package:flutter/material.dart';

import '../../../core/ids/uuid.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_chip.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/dictation.dart';
import '../domain/video_models.dart';

/// The watch screen's player as dictation needs it.
abstract interface class DictationPlayer {
  Future<void> playClip(int startMs, int endMs, {void Function()? onEnd});
  Future<void> stopClip();
  Future<void> setRate(double rate);
}

enum _Phase { setup, listening, answering, checked, done }

/// Sentence-by-sentence dictation under the video (legacy mobile UX): the player plays one
/// sentence and pauses; the learner arranges shuffled words (easy) or types the sentence
/// with a word-length hint (hard). Local practice only: nothing is submitted or counted as
/// learning Evidence, so mastery and review never change.
class DictationPanel extends StatefulWidget {
  const DictationPanel({
    required this.segments,
    required this.unspaced,
    required this.startIndex,
    required this.player,
    this.onChecked,
    super.key,
  });

  final List<TranscriptSegmentView> segments;
  final bool unspaced;
  final int startIndex;
  final DictationPlayer player;

  /// Reports each checked answer to the practice log (best effort, never a score).
  final void Function(DictationCheck check)? onChecked;

  @override
  State<DictationPanel> createState() => _DictationPanelState();
}

class _DictationPanelState extends State<DictationPanel> {
  static const _speeds = [0.5, 0.75, 1.0, 1.25];

  _Phase _phase = _Phase.setup;
  DictationLevel _level = DictationLevel.easy;
  double _speed = 1;
  int _repeats = 1;
  late int _index = widget.startIndex.clamp(0, widget.segments.length - 1);
  final List<int> _picked = [];
  final _typed = TextEditingController();
  bool _hint = false;
  List<DiffItem> _diff = const [];
  final Map<int, (bool, int, int)> _results = {};
  int _generation = 0;
  Timer? _repeatTimer;

  TranscriptSegmentView get _segment => widget.segments[_index];
  List<String> get _tokens =>
      dictationTokens(_segment.text, unspaced: widget.unspaced);

  @override
  void dispose() {
    _generation++;
    _repeatTimer?.cancel();
    _typed.dispose();
    unawaited(widget.player.stopClip());
    super.dispose();
  }

  void _playSentence(TranscriptSegmentView target, int times) {
    final run = ++_generation;
    void play(int left) {
      unawaited(
        widget.player.playClip(
          target.startMs,
          target.endMs,
          onEnd: () {
            if (!mounted || run != _generation) return;
            if (left > 1) {
              _repeatTimer = Timer(const Duration(milliseconds: 400), () {
                if (mounted && run == _generation) play(left - 1);
              });
            } else if (_phase == _Phase.listening) {
              setState(() => _phase = _Phase.answering);
            }
          },
        ),
      );
    }

    play(times);
  }

  void _goTo(int next) {
    _repeatTimer?.cancel();
    setState(() {
      _index = next;
      _picked.clear();
      _typed.clear();
      _hint = false;
      _diff = const [];
      _phase = _Phase.listening;
    });
    _playSentence(widget.segments[next], _repeats);
  }

  void _start() {
    unawaited(widget.player.setRate(_speed));
    _results.clear();
    _goTo(_index);
  }

  void _check() {
    final tokens = _tokens;
    final answered = _level == DictationLevel.easy
        ? [for (final i in _picked) tokens[i]]
        : dictationTokens(_typed.text, unspaced: widget.unspaced);
    final items = diffAnswer(tokens, answered);
    widget.onChecked?.call(
      DictationCheck(
        id: newUuid(),
        segmentId: _segment.id,
        level: _level,
        answer: _level == DictationLevel.easy
            ? answered.join(widget.unspaced ? '' : ' ')
            : _typed.text,
        hintShown: _hint,
      ),
    );
    setState(() {
      _diff = items;
      _results[_index] = (isPerfect(items), correctCount(items), tokens.length);
      _phase = _Phase.checked;
    });
  }

  void _next() {
    if (_index + 1 >= widget.segments.length) {
      unawaited(widget.player.stopClip());
      setState(() => _phase = _Phase.done);
      return;
    }
    _goTo(_index + 1);
  }

  @override
  Widget build(BuildContext context) {
    if (widget.segments.isEmpty) {
      return const Center(child: Text('This video has no sentences to write.'));
    }
    return ListView(
      // A new step starts at the top, whatever the last one scrolled to.
      key: ValueKey(_phase),
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.lg,
        AppSpacing.sm,
        AppSpacing.lg,
        AppSpacing.xl,
      ),
      children: switch (_phase) {
        _Phase.setup => _setup(context),
        _Phase.done => _summary(context),
        _ => _practice(context),
      },
    );
  }

  List<Widget> _setup(BuildContext context) {
    final theme = context.appTheme;
    Widget label(String text) => Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md, bottom: AppSpacing.xs),
      child: Text(
        text,
        style: AppTypography.titleSmall.copyWith(color: theme.textPrimary),
      ),
    );
    return [
      Text(
        'The video plays one sentence and stops. Write what you heard, then '
        'check it. This is free practice: it does not change your scores.',
        style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
      ),
      label('Level'),
      Wrap(
        spacing: AppSpacing.sm,
        runSpacing: AppSpacing.sm,
        children: [
          AppChip(
            label: 'Easy · arrange the words',
            isSelected: _level == DictationLevel.easy,
            onTap: () => setState(() => _level = DictationLevel.easy),
          ),
          AppChip(
            label: 'Hard · type it',
            isSelected: _level == DictationLevel.hard,
            onTap: () => setState(() => _level = DictationLevel.hard),
          ),
        ],
      ),
      label('Speed'),
      Wrap(
        spacing: AppSpacing.sm,
        children: [
          for (final speed in _speeds)
            AppChip(
              label: '$speed×',
              isSelected: _speed == speed,
              onTap: () => setState(() => _speed = speed),
            ),
        ],
      ),
      label('Hear each sentence'),
      Wrap(
        spacing: AppSpacing.sm,
        children: [
          for (final times in const [1, 2, 3])
            AppChip(
              label: times == 1 ? 'once' : '$times times',
              isSelected: _repeats == times,
              onTap: () => setState(() => _repeats = times),
            ),
        ],
      ),
      const SizedBox(height: AppSpacing.md),
      Text(
        'Starting from sentence ${_index + 1} of ${widget.segments.length}.',
        style: AppTypography.caption.copyWith(color: theme.textTertiary),
      ),
      const SizedBox(height: AppSpacing.md),
      AppPrimaryButton(
        key: const Key('dictation-start'),
        label: 'Start dictation',
        icon: Icons.play_arrow_rounded,
        onPressed: _start,
      ),
    ];
  }

  List<Widget> _summary(BuildContext context) {
    final theme = context.appTheme;
    final done = _results.values;
    final perfect = done.where((item) => item.$1).length;
    final words = done.fold<int>(0, (sum, item) => sum + item.$2);
    final total = done.fold<int>(0, (sum, item) => sum + item.$3);
    return [
      Text(
        'Well done!',
        style: AppTypography.titleLarge.copyWith(color: theme.textPrimary),
      ),
      const SizedBox(height: AppSpacing.sm),
      Text(
        '$perfect of ${done.length} sentences perfect · '
        '${total == 0 ? 0 : (100 * words / total).round()}% of words right',
        style: AppTypography.bodyLarge.copyWith(color: theme.textPrimary),
      ),
      const SizedBox(height: AppSpacing.lg),
      AppPrimaryButton(
        label: 'Practise again',
        onPressed: () => setState(() {
          _index = 0;
          _phase = _Phase.setup;
        }),
      ),
    ];
  }

  List<Widget> _practice(BuildContext context) {
    final theme = context.appTheme;
    final tokens = _tokens;
    final checked = _phase == _Phase.checked;
    final listening = _phase == _Phase.listening;
    return [
      Row(
        children: [
          Expanded(
            child: Text(
              'Sentence ${_index + 1} of ${widget.segments.length}',
              style: AppTypography.caption.copyWith(color: theme.textSecondary),
            ),
          ),
          IconButton(
            tooltip: 'Previous sentence',
            onPressed: _index > 0 ? () => _goTo(_index - 1) : null,
            icon: const AppIcon(Icons.chevron_left_rounded),
          ),
          IconButton(
            tooltip: 'Skip sentence',
            onPressed: _index < widget.segments.length - 1
                ? () => _goTo(_index + 1)
                : null,
            icon: const AppIcon(Icons.chevron_right_rounded),
          ),
        ],
      ),
      Row(
        children: [
          Expanded(
            child: AppSecondaryButton(
              label: listening ? 'Listening…' : 'Listen again',
              icon: Icons.volume_up_rounded,
              onPressed: listening ? null : () => _playSentence(_segment, 1),
            ),
          ),
          if (_level == DictationLevel.hard && !checked) ...[
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: AppSecondaryButton(
                label: _hint ? 'Hide hint' : 'Show hint',
                icon: Icons.lightbulb_outline_rounded,
                onPressed: () => setState(() => _hint = !_hint),
              ),
            ),
          ],
        ],
      ),
      const SizedBox(height: AppSpacing.md),
      if (!checked) ...[
        if (_level == DictationLevel.easy)
          ..._arrange(context, tokens)
        else ...[
          if (_hint)
            Container(
              key: const Key('dictation-hint'),
              padding: const EdgeInsets.all(AppSpacing.md),
              margin: const EdgeInsets.only(bottom: AppSpacing.md),
              decoration: BoxDecoration(
                color: theme.accentContainer,
                borderRadius: AppRadius.borderMd,
              ),
              child: Wrap(
                spacing: widget.unspaced ? AppSpacing.xs : AppSpacing.lg,
                runSpacing: AppSpacing.xs,
                children: [
                  for (final group in lengthHint(
                    tokens,
                    unspaced: widget.unspaced,
                  ))
                    Text(
                      group,
                      style: AppTypography.bodyLarge.copyWith(
                        color: theme.textPrimary,
                        fontFamily: 'monospace',
                      ),
                    ),
                ],
              ),
            ),
          TextField(
            key: const Key('dictation-typed'),
            controller: _typed,
            minLines: 1,
            maxLines: 3,
            autocorrect: false,
            enableSuggestions: false,
            textInputAction: TextInputAction.done,
            onChanged: (_) => setState(() {}),
            onSubmitted: (_) => _typed.text.trim().isEmpty ? null : _check(),
            decoration: const InputDecoration(
              hintText: 'Type what you hear',
              border: OutlineInputBorder(),
            ),
          ),
        ],
        const SizedBox(height: AppSpacing.md),
        AppPrimaryButton(
          key: const Key('dictation-check'),
          label: 'Check',
          onPressed:
              (_level == DictationLevel.easy
                  ? _picked.isNotEmpty
                  : _typed.text.trim().isNotEmpty)
              ? _check
              : null,
        ),
      ] else
        ..._feedback(context, tokens),
    ];
  }

  List<Widget> _arrange(BuildContext context, List<String> tokens) {
    final theme = context.appTheme;
    final order = shuffledOrder(tokens.length, _index + 1);
    return [
      Container(
        key: const Key('dictation-answer'),
        constraints: const BoxConstraints(minHeight: 52),
        padding: const EdgeInsets.all(AppSpacing.sm),
        decoration: BoxDecoration(
          border: Border.all(color: theme.border, width: 2),
          borderRadius: AppRadius.borderMd,
        ),
        child: _picked.isEmpty
            ? Text(
                'Tap the words in order',
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textTertiary,
                ),
              )
            : Wrap(
                spacing: AppSpacing.sm,
                runSpacing: AppSpacing.sm,
                children: [
                  for (var position = 0; position < _picked.length; position++)
                    AppChip(
                      label: tokens[_picked[position]],
                      isSelected: true,
                      onTap: () => setState(() => _picked.removeAt(position)),
                    ),
                ],
              ),
      ),
      const SizedBox(height: AppSpacing.md),
      Wrap(
        key: const Key('dictation-pool'),
        spacing: AppSpacing.sm,
        runSpacing: AppSpacing.sm,
        children: [
          for (final tokenIndex in order)
            if (!_picked.contains(tokenIndex))
              AppChip(
                label: tokens[tokenIndex],
                onTap: () => setState(() => _picked.add(tokenIndex)),
              ),
        ],
      ),
    ];
  }

  List<Widget> _feedback(BuildContext context, List<String> tokens) {
    final theme = context.appTheme;
    final perfect = isPerfect(_diff);
    Color color(DiffKind kind) => switch (kind) {
      DiffKind.correct => theme.success,
      DiffKind.extra => theme.textTertiary,
      _ => theme.error,
    };
    return [
      Text(
        perfect
            ? 'Perfect!'
            : '${correctCount(_diff)} of ${tokens.length} '
                  '${widget.unspaced ? 'characters' : 'words'} right',
        key: const Key('dictation-result'),
        style: AppTypography.titleMedium.copyWith(
          color: perfect ? theme.success : theme.error,
        ),
      ),
      const SizedBox(height: AppSpacing.sm),
      Wrap(
        spacing: widget.unspaced ? 0 : AppSpacing.xs,
        runSpacing: AppSpacing.xs,
        children: [
          for (final item in _diff)
            Text(
              item.kind == DiffKind.wrong
                  ? '${item.expected} (${item.answered})'
                  : (item.kind == DiffKind.extra
                        ? item.answered!
                        : item.expected!),
              style: AppTypography.bodyLarge.copyWith(
                color: color(item.kind),
                decoration: switch (item.kind) {
                  DiffKind.extra => TextDecoration.lineThrough,
                  DiffKind.correct => null,
                  _ => TextDecoration.underline,
                },
              ),
            ),
        ],
      ),
      const SizedBox(height: AppSpacing.md),
      Text(
        _segment.text,
        style: AppTypography.bodyLarge.copyWith(color: theme.textPrimary),
      ),
      if (_segment.translation != null)
        Text(
          _segment.translation!,
          style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary),
        ),
      const SizedBox(height: AppSpacing.lg),
      AppPrimaryButton(
        key: const Key('dictation-next'),
        label: _index + 1 >= widget.segments.length
            ? 'Finish'
            : 'Next sentence',
        icon: Icons.arrow_forward_rounded,
        onPressed: _next,
      ),
    ];
  }
}
