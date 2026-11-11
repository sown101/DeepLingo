import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/watch_workspace_cubit.dart';
import '../domain/workspace.dart';

/// The study part of this video: choose it, see whether its words are ready, play it or change it.
class WatchRegionBar extends StatelessWidget {
  const WatchRegionBar({
    required this.onPlayPart,
    required this.onFinish,
    super.key,
  });

  final void Function(StudyRegion region) onPlayPart;

  /// The learner is done: the screen pauses the video and asks for the summary.
  final VoidCallback onFinish;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final cubit = context.read<WatchWorkspaceCubit>();
    return BlocBuilder<WatchWorkspaceCubit, WatchWorkspaceState>(
      builder: (context, state) {
        final region = state.region;
        final Widget content;
        if (state.picking) {
          content = Row(
            children: [
              Expanded(
                child: Text(
                  state.regionSaving
                      ? s.t('Saving your part…')
                      : state.pickedFirstId != null
                      ? s.t('Now choose the last sentence of the part.')
                      : s.t('Choose the first sentence of the part.'),
                  key: const Key('region-picking-hint'),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ),
              AppTextButton(
                key: const Key('region-cancel'),
                label: s.t('Cancel'),
                onPressed: state.regionSaving ? null : cubit.cancelPicking,
              ),
            ],
          );
        } else if (region != null) {
          content = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text.rich(
                key: const Key('region-summary'),
                TextSpan(
                  children: [
                    TextSpan(
                      text: s.t('Study part'),
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    TextSpan(
                      text:
                          ' ${formatClock(region.startMs)}–${formatClock(region.endMs)} · '
                          '${s.t(region.segmentCount == 1 ? '{n} sentence' : '{n} sentences', {'n': region.segmentCount})}',
                    ),
                    ..._preparation(context, region.preparation, state),
                  ],
                ),
                style: AppTypography.bodySmall,
              ),
              Wrap(
                children: [
                  AppTextButton(
                    key: const Key('region-play'),
                    label: s.t('Play part'),
                    onPressed: () => onPlayPart(region),
                  ),
                  AppTextButton(
                    key: const Key('region-change'),
                    label: s.t('Change part'),
                    onPressed: cubit.startPicking,
                  ),
                  AppTextButton(
                    key: const Key('region-finish'),
                    label: state.finishing
                        ? s.t('Summarizing…')
                        : s.t('Finish'),
                    onPressed: state.finishing ? null : onFinish,
                  ),
                  if (_canRetry(region.preparation))
                    AppTextButton(
                      key: const Key('region-retry'),
                      label: s.t('Try again'),
                      onPressed: state.regionSaving
                          ? null
                          : cubit.retryPreparation,
                    ),
                ],
              ),
            ],
          );
        } else {
          content = Row(
            children: [
              Expanded(
                child: Text(
                  s.t('Choose a few sentences to study.'),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ),
              AppTextButton(
                key: const Key('region-choose'),
                label: s.t('Choose part'),
                onPressed: cubit.startPicking,
              ),
            ],
          );
        }
        return Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.xs,
            AppSpacing.lg,
            0,
          ),
          child: Column(
            key: const Key('region-bar'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (state.parts case final parts?)
                DropdownButtonFormField<String>(
                  key: ValueKey(
                    'study-parts/${region?.startSegmentId}/${region?.endSegmentId}',
                  ),
                  isExpanded: true,
                  initialValue: parts.parts
                      .where(
                        (p) =>
                            p.range.startSegmentId == region?.startSegmentId &&
                            p.range.endSegmentId == region?.endSegmentId,
                      )
                      .firstOrNull
                      ?.range
                      .startSegmentId,
                  decoration: InputDecoration(labelText: s.t('Study part')),
                  items: [
                    for (final (index, part) in parts.parts.indexed)
                      DropdownMenuItem(
                        value: part.range.startSegmentId,
                        child: Text(
                          part.title ?? '${s.t('Study part')} ${index + 1}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: state.regionSaving || state.picking
                      ? null
                      : (id) {
                          final part = parts.parts
                              .where((p) => p.range.startSegmentId == id)
                              .firstOrNull;
                          if (part != null) cubit.selectPart(part);
                        },
                ),
              content,
              if (state.finishError case final error?)
                Text(
                  s.t(error),
                  key: const Key('finish-error'),
                  style: AppTypography.bodySmall.copyWith(color: theme.error),
                ),
              if (state.regionError case final error?)
                Text(
                  s.t(error),
                  key: const Key('region-error'),
                  style: AppTypography.bodySmall.copyWith(color: theme.error),
                ),
            ],
          ),
        );
      },
    );
  }

  /// Asking again re-admits a retryable failure, and a part the server could not take just now.
  static bool _canRetry(RegionPreparation? preparation) =>
      preparation != null &&
      ((preparation.status == RegionPreparationState.failed &&
              preparation.retryable) ||
          preparation.status == RegionPreparationState.unavailable ||
          preparation.status == RegionPreparationState.busy);

  /// Readiness of the part's words. Watching, Dictation and Shadowing never wait for it.
  List<InlineSpan> _preparation(
    BuildContext context,
    RegionPreparation? preparation,
    WatchWorkspaceState state,
  ) {
    if (preparation == null) return const [];
    final s = ReviewStrings.of(context);
    String note(String key) => ' ${s.t(key)}';
    return switch (preparation.status) {
      RegionPreparationState.pending || RegionPreparationState.processing => [
        TextSpan(text: note('· Preparing words for this part…')),
      ],
      RegionPreparationState.ready => [TextSpan(text: note('· Words ready'))],
      RegionPreparationState.noContent => [
        TextSpan(text: note('· No new words to learn here')),
      ],
      RegionPreparationState.budgetExhausted => [
        TextSpan(
          text:
              '${note('· You have prepared many parts today. You can still watch and practise')}'
              '${preparation.resetAt == null ? '' : '; ${_after(preparation.resetAt!)}'}.',
        ),
      ],
      RegionPreparationState.failed => [
        TextSpan(text: note('· We could not prepare words for this part.')),
      ],
      RegionPreparationState.unavailable => [
        TextSpan(text: note('· Word preparation is unavailable right now.')),
      ],
      RegionPreparationState.busy => [
        TextSpan(
          text: note(
            '· Many parts are being prepared right now. You can still watch and practise.',
          ),
        ),
      ],
      _ => const [],
    };
  }

  String _after(DateTime resetAt) {
    final local = resetAt.toLocal();
    final time =
        '${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
    return 'more parts after $time';
  }
}
