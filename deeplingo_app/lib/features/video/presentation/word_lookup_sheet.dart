import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:just_audio/just_audio.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/errors/app_failure.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../words/data/api_notebooks_repository.dart';
import '../../words/domain/words.dart';
import '../../words/presentation/word_actions.dart';
import '../domain/word_lookup.dart';

/// Meaning of a tapped word. Read-only; says when the tap was only part of a word or
/// phrase and credits the dictionary text it shows.
class WordLookupSheet extends StatefulWidget {
  const WordLookupSheet({
    required this.selected,
    required this.load,
    this.saveRequest,
    this.segmentText,
    this.notebookLanguage,
    super.key,
  });

  /// The tapped text, shown while the lookup runs.
  final String selected;
  final String? segmentText;
  final String? notebookLanguage;
  final Future<WordLookup> Function() load;

  /// How to save the looked-up sense to My words; null hides the button.
  final SaveWordRequest Function(WordLookup lookup)? saveRequest;

  @override
  State<WordLookupSheet> createState() => _WordLookupSheetState();
}

class _WordLookupSheetState extends State<WordLookupSheet> {
  late Future<WordLookup> _future = widget.load();
  AudioPlayer? _player;
  bool _loadingAudio = false;
  bool _audioFailed = false;

  Future<void> _playAudio(
    ApiNotebooksRepository repository,
    String text,
  ) async {
    if (_loadingAudio) return;
    final session = context.read<SessionManager?>();
    final principal = session?.principalId;
    setState(() {
      _loadingAudio = true;
      _audioFailed = false;
    });
    try {
      final player = _player ??= AudioPlayer();
      await player.stop();
      final bytes = await repository.wordAudio(widget.notebookLanguage!, text);
      if (!mounted || principal != session?.principalId) return;
      await player.setAudioSource(_WordAudio(bytes));
      if (!mounted || principal != session?.principalId) return;
      await player.play();
    } catch (_) {
      if (mounted) setState(() => _audioFailed = true);
    } finally {
      if (mounted) setState(() => _loadingAudio = false);
    }
  }

  @override
  void dispose() {
    unawaited(_player?.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final repository = context.read<ApiNotebooksRepository?>();
    return SafeArea(
      top: false,
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: math.max(240, MediaQuery.sizeOf(context).height * .82),
        ),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.md,
            AppSpacing.lg,
            AppSpacing.xl,
          ),
          child: FutureBuilder<WordLookup>(
            future: _future,
            builder: (context, snapshot) {
              final data = snapshot.data;
              final headword = data?.headword;
              return SingleChildScrollView(
                child: Column(
                  key: const Key('word-lookup-sheet'),
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                data?.unitText ?? widget.selected,
                                style: AppTypography.headlineLarge.copyWith(
                                  color: theme.textPrimary,
                                ),
                              ),
                              if (data?.reading case final reading?)
                                Text(
                                  reading,
                                  style: AppTypography.bodyMedium.copyWith(
                                    color: theme.primary,
                                  ),
                                ),
                            ],
                          ),
                        ),
                        if (repository != null &&
                            widget.notebookLanguage != null &&
                            headword != null &&
                            headword.runes.length <= 60)
                          IconButton(
                            tooltip: s.t('Listen'),
                            onPressed: _loadingAudio
                                ? null
                                : () => _playAudio(repository, headword),
                            icon: const AppIcon.named(WebIconName.sound),
                          ),
                      ],
                    ),
                    if (_audioFailed)
                      Text(
                        s.t('Audio is not available for this word.'),
                        style: TextStyle(color: theme.error),
                      ),
                    const SizedBox(height: AppSpacing.md),
                    if (snapshot.connectionState != ConnectionState.done)
                      AppLoading(
                        message: s.t('Looking up “{selected}”…', {
                          'selected': widget.selected,
                        }),
                      )
                    else if (snapshot.hasError)
                      _ErrorBody(
                        message: _message(snapshot.error),
                        onRetry: () => setState(() => _future = widget.load()),
                      )
                    else if (data != null)
                      _LookupBody(
                        data: data,
                        saveRequest: widget.saveRequest,
                        segmentText: widget.segmentText,
                        notebookLanguage: widget.notebookLanguage,
                      ),
                  ],
                ),
              );
            },
          ),
        ),
      ),
    );
  }

  static String _message(Object? error) {
    if (error is AppFailure && error.statusCode == 429) {
      return 'Too many lookups. Please wait a moment.';
    }
    return 'This word could not be looked up. Please try again.';
  }
}

class _LookupBody extends StatelessWidget {
  const _LookupBody({
    required this.data,
    this.saveRequest,
    this.segmentText,
    this.notebookLanguage,
  });
  final String? segmentText;
  final String? notebookLanguage;
  final SaveWordRequest Function(WordLookup lookup)? saveRequest;
  final WordLookup data;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final runes = segmentText?.runes.toList();
    final selected = data.selectionIsPart
        ? String.fromCharCodes(
            data.unitText.runes.toList().sublist(
              data.selectionStart - data.unitStart,
              data.selectionEnd - data.unitStart,
            ),
          )
        : null;
    final label = AppTypography.caption.copyWith(color: theme.textTertiary);
    final body = AppTypography.bodyLarge.copyWith(color: theme.textPrimary);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (data.contextBefore != null || data.contextAfter != null)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.md),
            child: Text.rich(
              TextSpan(
                children: [
                  if (data.contextBefore case final before?)
                    TextSpan(text: '$before '),
                  if (runes != null)
                    TextSpan(
                      text: String.fromCharCodes(runes.take(data.unitStart)),
                    ),
                  TextSpan(
                    text: data.unitText,
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                  if (runes != null)
                    TextSpan(
                      text: String.fromCharCodes(runes.skip(data.unitEnd)),
                    ),
                  if (data.contextAfter case final after?)
                    TextSpan(text: ' $after'),
                ],
              ),
              semanticsLabel: s.t('In context'),
            ),
          ),
        if (selected != null)
          Container(
            key: const Key('word-lookup-part'),
            padding: const EdgeInsets.all(AppSpacing.md),
            margin: const EdgeInsets.only(bottom: AppSpacing.md),
            decoration: BoxDecoration(
              color: theme.surfaceSubtle,
              borderRadius: AppRadius.borderMd,
            ),
            child: Text(
              '“$selected” is part of the ${data.isPhrase ? 'phrase' : 'word'} '
              '“${data.unitText}”'
              '${data.headword != null && data.headword != data.unitText ? ' (${data.headword})' : ''}.',
              style: AppTypography.bodyMedium.copyWith(
                color: theme.textPrimary,
              ),
            ),
          ),
        if (data.meaning case final meaning?) ...[
          Text(s.t('Meaning here'), style: label),
          const SizedBox(height: AppSpacing.xs),
          Text(meaning, key: const Key('word-lookup-meaning'), style: body),
          const SizedBox(height: AppSpacing.xs),
          Text(
            data.fromDictionary
                ? 'From the dictionary'
                : 'AI explanation, not checked against a dictionary',
            style: AppTypography.caption.copyWith(
              color: data.fromDictionary ? theme.primary : theme.textTertiary,
            ),
          ),
          const SizedBox(height: AppSpacing.md),
        ],
        if (data.pattern.isNotEmpty) ...[
          AppCard(
            key: const Key('lookup-grammar-pattern'),
            variant: AppCardVariant.elevated,
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(s.t('Grammar pattern in this sentence'), style: label),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final part in data.pattern)
                      DecoratedBox(
                        decoration: BoxDecoration(
                          color: theme.primaryContainer,
                          borderRadius: AppRadius.borderSm,
                        ),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 4,
                          ),
                          child: Text(part, style: body),
                        ),
                      ),
                  ],
                ),
                if (data.patternExplanation case final explanation?)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(explanation),
                  ),
              ],
            ),
          ),
          const SizedBox(height: AppSpacing.md),
        ],
        if (data.note case final note?) ...[
          Text(s.t('How it is used'), style: label),
          const SizedBox(height: AppSpacing.xs),
          Text(
            note,
            style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.md),
        ],
        if (data.examples.isNotEmpty) ...[
          Text(s.t('Examples'), style: label),
          for (final example in data.examples)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(example.text, style: body),
                  Text(example.translation),
                ],
              ),
            ),
          const SizedBox(height: AppSpacing.md),
        ],
        if (data.dictionaryGloss case final gloss?)
          if (data.source case final source?) ...[
            Text('Dictionary', style: label),
            const SizedBox(height: AppSpacing.xs),
            Text(
              [
                data.headword ?? data.unitText,
                if (data.reading != null) '[${data.reading}]',
                if (data.partOfSpeech != null) '(${data.partOfSpeech})',
                if (data.level != null) data.level!,
              ].join(' '),
              style: AppTypography.bodyMedium.copyWith(
                color: theme.textPrimary,
                fontWeight: FontWeight.w600,
              ),
            ),
            Text(
              gloss,
              style: AppTypography.bodyMedium.copyWith(
                color: theme.textSecondary,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            Text(
              'Source: ${source.name} (${source.entryUrl}), '
              '${source.licenseName} (${source.licenseUrl})',
              key: const Key('word-lookup-credit'),
              style: AppTypography.caption.copyWith(color: theme.textTertiary),
            ),
          ],
        if (data.provenance == 'unavailable')
          Text(
            'No meaning is available for this right now.',
            style: AppTypography.bodyMedium.copyWith(
              color: theme.textSecondary,
            ),
          ),
        if (saveRequest != null && data.headword != null) ...[
          const SizedBox(height: AppSpacing.lg),
          WordActions(
            request: saveRequest!(data),
            notebookLanguage: notebookLanguage,
            notebookPicker: true,
          ),
        ],
      ],
    );
  }
}

class _ErrorBody extends StatelessWidget {
  const _ErrorBody({required this.message, required this.onRetry});
  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        message,
        style: AppTypography.bodyMedium.copyWith(color: context.appTheme.error),
      ),
      const SizedBox(height: AppSpacing.md),
      AppSecondaryButton(label: 'Retry', onPressed: onRetry),
    ],
  );
}

// ignore: experimental_member_use
class _WordAudio extends StreamAudioSource {
  _WordAudio(this.bytes);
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
      contentType: 'audio/mpeg',
    );
  }
}
