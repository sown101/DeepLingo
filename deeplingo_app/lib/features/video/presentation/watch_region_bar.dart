import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:scrollable_positioned_list/scrollable_positioned_list.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/watch_workspace_cubit.dart';
import '../domain/workspace.dart';
import '../domain/video_parts.dart';

// The approved phone strip uses a shorter part label than the web tooltip.
const _partLabel = 'Part {n}';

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
          final finish = FilledButton(
            key: const Key('region-finish'),
            style: FilledButton.styleFrom(
              minimumSize: const Size(48, 48),
              padding: const EdgeInsets.symmetric(horizontal: 12),
            ),
            onPressed: state.finishing ? null : onFinish,
            child: Text(state.finishing ? s.t('Summarizing…') : s.t('Done')),
          );
          final time =
              '${formatClock(region.startMs)}–${formatClock(region.endMs)}';
          final label = selected < 0
              ? s.t('Study part')
              : s.t(_partLabel, {'n': selected + 1});
          final preparation = _preparation(context, region.preparation);
          content = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  if (parts.length > 1) ...[
                    Expanded(
                      child: _partStrip(
                        context,
                        parts,
                        selected,
                        busy ? null : choose,
                      ),
                    ),
                    const SizedBox(width: 8),
                  ],
                  Expanded(
                    flex: 2,
                    child: Tooltip(
                      message: selected < 0
                          ? label
                          : parts[selected].title ?? label,
                      child: Text(
                        '$label · $time',
                        key: const Key('region-summary'),
                        style: AppTypography.bodySmall,
                      ),
                    ),
                  ),
                  if (parts.isEmpty)
                    IconButton(
                      key: const Key('region-change'),
                      tooltip: s.t('Change part'),
                      icon: const AppIcon.named(WebIconName.scissors),
                      onPressed: cubit.startPicking,
                    ),
                  finish,
                ],
              ),
              if (preparation.isNotEmpty || _canRetry(region.preparation))
                Row(
                  children: [
                    Expanded(
                      child: Text.rich(
                        TextSpan(children: preparation),
                        style: AppTypography.caption.copyWith(
                          color: theme.textSecondary,
                        ),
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
              if (parts.isNotEmpty) ...[
                Expanded(
                  child: _partStrip(
                    context,
                    parts,
                    selected,
                    busy ? null : choose,
                  ),
                ),
                const SizedBox(width: 8),
              ],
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
                onPressed: busy ? null : cubit.startPicking,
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

  Widget _partStrip(
    BuildContext context,
    List<VideoPart> parts,
    int selected,
    ValueChanged<int>? choose,
  ) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    Widget mark(int index) {
      final part = parts[index];
      final label = s.t('Part {n}: {title} ({time})', {
        'n': index + 1,
        'title': part.title ?? s.t('Study part'),
        'time': formatClock(part.range.startMs),
      });
      final onTap = choose == null || selected == index
          ? null
          : () => choose(index);
      return Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: Semantics(
          label: label,
          selected: selected == index,
          button: true,
          onTap: onTap,
          excludeSemantics: true,
          child: InkWell(
            key: ValueKey('watch-part-${index + 1}'),
            onTap: onTap,
            child: Center(
              child: Container(
                height: 4,
                margin: const EdgeInsets.symmetric(horizontal: 2),
                decoration: BoxDecoration(
                  color: index == selected
                      ? theme.primary
                      : index < selected
                      ? theme.primaryContainer
                      : theme.border,
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
            ),
          ),
        ),
      );
    }

    return SizedBox(
      height: 48,
      child: parts.length <= 5
          ? Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var index = 0; index < parts.length; index++)
                  Expanded(child: mark(index)),
              ],
            )
          : ScrollablePositionedList.builder(
              scrollDirection: Axis.horizontal,
              initialScrollIndex: selected > 2 ? selected - 2 : 0,
              itemCount: parts.length,
              itemBuilder: (_, index) =>
                  SizedBox(width: 26, child: mark(index)),
            ),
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
