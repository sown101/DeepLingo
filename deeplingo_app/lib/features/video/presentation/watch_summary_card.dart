import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/session_summary.dart';
import '../domain/workspace.dart';

/// What this session practised, as the server counted it, and where to go next. Shown in a
/// sheet, so a long summary never pushes the video and the transcript off the screen.
class WatchSummarySheet extends StatelessWidget {
  const WatchSummarySheet({
    required this.summary,
    required this.onNext,
    required this.onClose,
    super.key,
  });

  final SessionSummary summary;
  final void Function(SummaryPart part) onNext;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final lines = summary.lines;
    final next = summary.nextPart;
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.lg,
          0,
          AppSpacing.lg,
          AppSpacing.lg,
        ),
        child: Column(
          key: const Key('session-summary'),
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              s.t('You practised {v1}–{v2}', {
                'v1': formatClock(summary.part.startMs),
                'v2': formatClock(summary.part.endMs),
              }),
              style: AppTypography.titleMedium.copyWith(
                color: theme.textPrimary,
              ),
            ),
            const SizedBox(height: AppSpacing.sm),
            if (lines.isEmpty)
              Text(s.t('Nothing practised in this session yet.'))
            else
              for (final line in lines) Text('• $line'),
            const SizedBox(height: AppSpacing.sm),
            Text(
              s.t(
                'Practice only: this does not change your scores or reviews.',
              ),
              style: AppTypography.caption.copyWith(color: theme.textSecondary),
            ),
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                if (next != null)
                  AppTextButton(
                    key: const Key('summary-next'),
                    label: s.t('Next: {v1}–{v2}', {
                      'v1': formatClock(next.startMs),
                      'v2': formatClock(next.endMs),
                    }),
                    onPressed: () => onNext(next),
                  )
                else
                  Text(
                    s.t('You reached the end of the video.'),
                    key: const Key('summary-end'),
                  ),
                AppTextButton(
                  key: const Key('summary-close'),
                  label: s.t('Close'),
                  onPressed: onClose,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
