import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/region_questions_cubit.dart';
import '../domain/region_questions.dart';
import '../domain/video_models.dart';
import '../domain/video_repository.dart';

/// A few comprehension questions about the study part. The server checks each answer and shows
/// where it is in the video. Practice only: answers never change scores or reviews.
class RegionQuestionsPanel extends StatelessWidget {
  const RegionQuestionsPanel({
    required this.libraryItemId,
    required this.segments,
    required this.onPlaySentence,
    this.repository,
    super.key,
  });

  final String libraryItemId;

  /// The sentences the part holds, to find the one an answer points to.
  final List<TranscriptSegmentView> segments;
  final void Function(TranscriptSegmentView segment) onPlaySentence;
  final VideoRepository? repository;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => RegionQuestionsCubit(
      repository: repository ?? context.read<VideoRepository>(),
      libraryItemId: libraryItemId,
    )..load(),
    child: _View(segments: segments, onPlaySentence: onPlaySentence),
  );
}

class _View extends StatelessWidget {
  const _View({required this.segments, required this.onPlaySentence});
  final List<TranscriptSegmentView> segments;
  final void Function(TranscriptSegmentView segment) onPlaySentence;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    return BlocBuilder<RegionQuestionsCubit, RegionQuestionsState>(
      builder: (context, state) {
        if (state.load == QuestionsLoad.loading) {
          return Center(
            child: Text(
              s.t('Loading questions…'),
              key: const Key('questions-loading'),
            ),
          );
        }
        if (state.load == QuestionsLoad.failed) {
          return Padding(
            padding: AppSpacing.screenPadding,
            child: Column(
              key: const Key('questions-failed'),
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(s.t('We could not load the questions.')),
                AppTextButton(
                  key: const Key('questions-retry'),
                  label: s.t('Try again'),
                  onPressed: context.read<RegionQuestionsCubit>().load,
                ),
              ],
            ),
          );
        }
        final view = state.view!;
        final note = switch (view.status) {
          QuestionsState.noRegion => 'Choose a study part in the transcript to get a few questions about it.',
          QuestionsState.notPrepared => 'Questions come once this part is prepared. You can still watch and practise.',
          QuestionsState.preparing =>
            'Questions for this part are being prepared…',
          QuestionsState.none => 'There are no questions for this part. Try Dictation or Shadowing instead.',
          QuestionsState.unavailable =>
            'Questions are not available for this part right now.',
          QuestionsState.ready => null,
        };
        return ListView(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.sm,
            AppSpacing.lg,
            AppSpacing.xl,
          ),
          children: [
            if (note != null)
              Text(
                s.t(note),
                key: const Key('questions-note'),
                style: AppTypography.bodyMedium.copyWith(
                  color: theme.textSecondary,
                ),
              )
            else ...[
              Text(
                s.t(
                  'Check what you understood. This is free practice: it does not change your scores or reviews. Each answer is noted for your companion for 90 days.',
                ),
                style: AppTypography.caption.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              for (var i = 0; i < view.questions.length; i++)
                _QuestionCard(
                  number: i + 1,
                  question: view.questions[i],
                  progress:
                      state.progress[view.questions[i].id] ??
                      const QuestionProgress(),
                  segments: segments,
                  onPlaySentence: onPlaySentence,
                ),
            ],
          ],
        );
      },
    );
  }
}

class _QuestionCard extends StatelessWidget {
  const _QuestionCard({
    required this.number,
    required this.question,
    required this.progress,
    required this.segments,
    required this.onPlaySentence,
  });
  final int number;
  final RegionQuestion question;
  final QuestionProgress progress;
  final List<TranscriptSegmentView> segments;
  final void Function(TranscriptSegmentView segment) onPlaySentence;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final answer = progress.answer;
    final evidence = answer == null
        ? null
        : segments.where((s) => s.id == answer.evidenceSegmentId).firstOrNull;
    Color? border(int index) {
      if (answer == null) {
        return progress.selected == index ? theme.primary : null;
      }
      if (index == answer.correctIndex) return theme.success;
      return index == answer.selectedOption ? theme.error : null;
    }

    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md),
      child: AppCard(
        key: ValueKey('question-${question.id}'),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              '$number. ${question.question}',
              style: AppTypography.titleSmall.copyWith(
                color: theme.textPrimary,
              ),
            ),
            const SizedBox(height: AppSpacing.sm),
            for (var i = 0; i < question.options.length; i++)
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                child: OutlinedButton(
                  key: ValueKey('question-${question.id}-option-$i'),
                  style: OutlinedButton.styleFrom(
                    alignment: Alignment.centerLeft,
                    shape: RoundedRectangleBorder(
                      borderRadius: AppRadius.borderMd,
                    ),
                    side: BorderSide(
                      color: border(i) ?? theme.border,
                      width: border(i) == null ? 1 : 2,
                    ),
                  ),
                  onPressed: answer != null || progress.sending
                      ? null
                      : () => context.read<RegionQuestionsCubit>().choose(
                          question.id,
                          i,
                        ),
                  child: Text(
                    question.options[i],
                    style: AppTypography.bodyMedium.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                ),
              ),
            if (progress.failed)
              Text(
                s.t('We could not check your answer. Choose again to retry.'),
                key: const Key('question-failed'),
                style: AppTypography.bodySmall.copyWith(color: theme.error),
              ),
            if (answer != null) ...[
              Text(
                answer.correct
                    ? s.t('Right.')
                    : s.t('Not quite. The answer is “{answer}”.', {
                        'answer': question.options[answer.correctIndex],
                      }),
                key: const Key('question-result'),
                style: AppTypography.bodyMedium.copyWith(
                  color: answer.correct ? theme.success : theme.error,
                  fontWeight: FontWeight.w600,
                ),
              ),
              Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: '${s.t('In the video:')} ',
                      style: AppTypography.caption.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    TextSpan(text: '“${answer.evidenceQuote}”'),
                  ],
                ),
              ),
              Text(
                answer.explanation,
                style: AppTypography.caption.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              if (evidence != null)
                AppTextButton(
                  key: const Key('question-play'),
                  label: s.t('Play this sentence'),
                  onPressed: () => onPlaySentence(evidence),
                ),
            ],
          ],
        ),
      ),
    );
  }
}
