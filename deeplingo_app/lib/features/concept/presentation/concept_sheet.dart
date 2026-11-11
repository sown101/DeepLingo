import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../video/domain/video_models.dart';
import '../../video/presentation/occurrence_text.dart';
import '../../words/domain/words.dart' show SaveFromOccurrence, SaveWordRequest;
import '../../words/presentation/word_actions.dart';
import '../application/concept_cubit.dart';
import '../domain/concept_detail.dart';
import '../domain/concept_repository.dart';

class ConceptSheet extends StatelessWidget {
  const ConceptSheet({
    required this.libraryItemId,
    required this.learningObjectId,
    required this.wasPlayingOnOpen,
    this.onKnownCheck,
    super.key,
  });

  final String libraryItemId;
  final String learningObjectId;
  final bool wasPlayingOnOpen;

  /// Opens the "I know this" check for this occurrence.
  final VoidCallback? onKnownCheck;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => ConceptCubit(
      repository: context.read<ConceptRepository>(),
      libraryItemId: libraryItemId,
      learningObjectId: learningObjectId,
    )..load(),
    child: _ConceptSheetBody(
      wasPlayingOnOpen: wasPlayingOnOpen,
      save: SaveFromOccurrence(
        libraryItemId: libraryItemId,
        learningObjectId: learningObjectId,
      ),
      onKnownCheck: onKnownCheck,
    ),
  );
}

class _ConceptSheetBody extends StatelessWidget {
  const _ConceptSheetBody({
    required this.wasPlayingOnOpen,
    required this.save,
    this.onKnownCheck,
  });
  final bool wasPlayingOnOpen;
  final SaveWordRequest save;
  final VoidCallback? onKnownCheck;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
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
          child: Column(
            key: const Key('concept-sheet'),
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  width: 36,
                  height: 4,
                  decoration: BoxDecoration(
                    color: theme.border,
                    borderRadius: AppRadius.borderFull,
                  ),
                ),
              ),
              const SizedBox(height: AppSpacing.base),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'In this video',
                      style: AppTypography.titleMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Close explanation',
                    icon: const AppIcon(Icons.close_rounded),
                    onPressed: () => Navigator.of(context).pop(),
                  ),
                ],
              ),
              Flexible(
                child: SingleChildScrollView(
                  child: BlocBuilder<ConceptCubit, ConceptState>(
                    builder: (context, state) => switch (state.status) {
                      ConceptStatus.loading => const Padding(
                        padding: EdgeInsets.symmetric(vertical: AppSpacing.xxl),
                        child: AppLoading(message: 'Loading explanation…'),
                      ),
                      ConceptStatus.loaded => Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          _LoadedConcept(
                            detail: state.detail!,
                            wasPlayingOnOpen: wasPlayingOnOpen,
                          ),
                          const SizedBox(height: AppSpacing.lg),
                          WordActions(
                            request: save,
                            onKnownCheck: onKnownCheck,
                          ),
                        ],
                      ),
                      ConceptStatus.error => _ConceptError(error: state.error),
                    },
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _LoadedConcept extends StatelessWidget {
  const _LoadedConcept({required this.detail, required this.wasPlayingOnOpen});
  final ConceptDetail detail;
  final bool wasPlayingOnOpen;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Column(
      key: const Key('concept-loaded'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          detail.occurrenceText,
          style: AppTypography.headlineSmall.copyWith(color: theme.textPrimary),
        ),
        if (detail.expression != detail.occurrenceText) ...[
          const SizedBox(height: AppSpacing.xs),
          Text(
            detail.expression,
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
          ),
        ],
        const SizedBox(height: AppSpacing.lg),
        Text(
          'MEANING',
          style: AppTypography.labelSmall.copyWith(color: theme.textTertiary),
        ),
        const SizedBox(height: AppSpacing.xs),
        Text(
          detail.contextualMeaning,
          style: AppTypography.titleMedium.copyWith(color: theme.textPrimary),
        ),
        const SizedBox(height: AppSpacing.xs),
        Text(
          detail.meaningProvenance == MeaningProvenance.dictionary
              ? 'From the dictionary'
              : 'AI explanation, not checked against a dictionary',
          key: const Key('concept-meaning-provenance'),
          style: AppTypography.caption.copyWith(
            color: detail.meaningProvenance == MeaningProvenance.dictionary
                ? theme.success
                : theme.textTertiary,
          ),
        ),
        if (detail.dictionarySense case final sense?) ...[
          const SizedBox(height: AppSpacing.lg),
          _DictionarySenseBlock(sense: sense),
        ],
        const SizedBox(height: AppSpacing.lg),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(AppSpacing.base),
          decoration: BoxDecoration(
            color: theme.surfaceSubtle,
            borderRadius: AppRadius.borderLg,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'IN CONTEXT',
                style: AppTypography.labelSmall.copyWith(
                  color: theme.textTertiary,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              OccurrenceText(
                text: detail.sourceSegmentText,
                occurrences: [
                  TranscriptOccurrence(
                    learningObjectId: detail.learningObjectId,
                    startCodepoint: detail.startCodepoint,
                    endCodepoint: detail.endCodepoint,
                  ),
                ],
                style: AppTypography.bodyMedium.copyWith(
                  color: theme.textPrimary,
                ),
                accent: theme.primary,
              ),
            ],
          ),
        ),
        if (detail.explanation case final explanation?) ...[
          const SizedBox(height: AppSpacing.lg),
          Text(
            'WHY IT MEANS THIS HERE',
            style: AppTypography.labelSmall.copyWith(color: theme.textTertiary),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            explanation,
            style: AppTypography.bodyMedium.copyWith(
              color: theme.textSecondary,
            ),
          ),
        ],
        if (wasPlayingOnOpen) ...[
          const SizedBox(height: AppSpacing.lg),
          Text(
            'Playback stays paused when you close this sheet.',
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
          ),
        ],
      ],
    );
  }
}

/// The dictionary sense the meaning was translated from, with the source and
/// licence credit CC BY-SA requires.
class _DictionarySenseBlock extends StatelessWidget {
  const _DictionarySenseBlock({required this.sense});
  final DictionarySense sense;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final label = [
      sense.headword,
      if (sense.reading case final reading?) '[$reading]',
      if (sense.partOfSpeech case final pos?) '($pos)',
    ].join(' ');
    return Column(
      key: const Key('concept-dictionary-sense'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'DICTIONARY',
          style: AppTypography.labelSmall.copyWith(color: theme.textTertiary),
        ),
        const SizedBox(height: AppSpacing.xs),
        Text(
          label,
          style: AppTypography.bodyMedium.copyWith(
            color: theme.textPrimary,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
        Text(
          sense.definition,
          style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary),
        ),
        const SizedBox(height: AppSpacing.xs),
        SelectableText(
          'Source: ${sense.sourceName} (${sense.sourceUrl}), '
          '${sense.licenseName} (${sense.licenseUrl})',
          key: const Key('concept-dictionary-credit'),
          style: AppTypography.caption.copyWith(color: theme.textTertiary),
        ),
      ],
    );
  }
}

class _ConceptError extends StatelessWidget {
  const _ConceptError({required this.error});
  final AppFailure? error;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Padding(
      key: const Key('concept-error'),
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xl),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Icon(
            Icons.info_outline_rounded,
            color: theme.textSecondary,
            size: 32,
          ),
          const SizedBox(height: AppSpacing.md),
          Text(
            _safeMessage(error),
            textAlign: TextAlign.center,
            style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.lg),
          AppSecondaryButton(
            label: 'Try again',
            onPressed: () => context.read<ConceptCubit>().load(),
          ),
        ],
      ),
    );
  }
}

String _safeMessage(AppFailure? error) {
  final detail = error?.detail;
  if (detail is Map && detail['detail'] is Map) {
    final code = (detail['detail'] as Map)['code'];
    if (code == 'concept_context_unavailable') {
      return 'This explanation is not ready yet.';
    }
    if (code == 'support_language_unavailable') {
      return 'Set a support language before viewing this explanation.';
    }
    if (code == 'concept_occurrence_not_found') {
      return 'This highlighted occurrence is no longer available.';
    }
  }
  return error?.message ?? 'Explanation temporarily unavailable. Please retry.';
}
