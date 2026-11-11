import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/watch_workspace_cubit.dart';
import '../domain/workspace.dart';
import '../domain/video_parts.dart';

/// The study part of this video: choose it, see whether its words are ready, play it or change it.
class WatchRegionBar extends StatelessWidget {
  const WatchRegionBar({
    required this.onFinish,
    required this.onStartPart,
    super.key,
  });

  final void Function(StudyRegion region) onStartPart;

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
        final parts = state.parts?.parts ?? const <VideoPart>[];
        final selected = parts.indexWhere(
          (part) =>
              part.range.startSegmentId == region?.startSegmentId &&
              part.range.endSegmentId == region?.endSegmentId,
        );
        final busy = state.regionSaving || state.picking;
        Future<void> choose(int index) async {
          if (busy || index == selected) return;
          if (!await cubit.selectPart(parts[index], seekOnSuccess: false) ||
              !context.mounted) {
            return;
          }
          if (cubit.state.region case final chosen?) onStartPart(chosen);
        }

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
                      text:
                          (selected < 0 ? null : parts[selected].title) ??
                          s.t('Study part'),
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
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: 4,
                children: [
                  if (parts.length > 1) ...[
                    IconButton(
                      tooltip: s.t('Previous part'),
                      icon: const AppIcon(Icons.chevron_left),
                      onPressed: busy || selected <= 0
                          ? null
                          : () => choose(selected - 1),
                    ),
                    IconButton(
                      tooltip: s.t('Next part'),
                      icon: const AppIcon(Icons.chevron_right),
                      onPressed:
                          busy || selected < 0 || selected == parts.length - 1
                          ? null
                          : () => choose(selected + 1),
                    ),
                  ],
                  if (parts.isEmpty)
                    AppTextButton(
                      key: const Key('region-change'),
                      label: s.t('Change part'),
                      onPressed: cubit.startPicking,
                    ),
                  FilledButton(
                    key: const Key('region-finish'),
                    style: FilledButton.styleFrom(
                      minimumSize: const Size(48, 48),
                    ),
                    onPressed: state.finishing ? null : onFinish,
                    child: Text(
                      state.finishing ? s.t('Summarizing…') : s.t('Finish'),
                    ),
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
            AppSpacing.md,
            AppSpacing.xs,
            AppSpacing.md,
            0,
          ),
          child: Column(
            key: const Key('region-bar'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (parts.length > 1) ...[
                SizedBox(
                  width: double.infinity,
                  child: Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    spacing: 8,
                    children: [
                      Text(s.t('Study part'), style: AppTypography.bodySmall),
                      if (selected >= 0)
                        Text(
                          s.t('Part {n} of {total}', {
                            'n': selected + 1,
                            'total': parts.length,
                          }),
                          style: AppTypography.bodySmall,
                        ),
                    ],
                  ),
                ),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (final (index, part) in parts.indexed)
                        Padding(
                          padding: const EdgeInsets.only(right: 4),
                          child: Semantics(
                            selected: selected == index,
                            child: OutlinedButton(
                              key: ValueKey('watch-part-${index + 1}'),
                              onPressed: busy || selected == index
                                  ? null
                                  : () => choose(index),
                              style: OutlinedButton.styleFrom(
                                minimumSize: const Size(48, 48),
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                ),
                                disabledBackgroundColor: selected == index
                                    ? theme.primaryContainer
                                    : null,
                              ),
                              child: Tooltip(
                                message: s.t('Part {n}: {title} ({time})', {
                                  'n': index + 1,
                                  'title': part.title ?? s.t('Study part'),
                                  'time': formatClock(part.range.startMs),
                                }),
                                child: Text('${index + 1}'),
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ],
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
