import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/plan_models.dart';
import '../domain/plan_repository.dart';
import 'study_plan_card.dart';

/// ADR-021 G4: next steps the companion added to today's plan when a
/// conversation ended. Hidden when no plan repository is provided.
class FollowUpList extends StatefulWidget {
  const FollowUpList({required this.items, super.key});
  final List<PlanItem> items;

  @override
  State<FollowUpList> createState() => _FollowUpListState();
}

class _FollowUpListState extends State<FollowUpList> {
  final _hidden = <String>{};
  bool _busy = false;

  Future<void> _start(StudyPlanRepository repository, PlanItem item) async {
    setState(() => _busy = true);
    try {
      await repository.accept(item.id);
    } catch (_) {
      // Recording the choice is secondary: the learner goes on either way.
    }
    if (!mounted) return;
    setState(() => _busy = false);
    context.push(planItemPath(item));
  }

  Future<void> _later(StudyPlanRepository repository, PlanItem item) async {
    setState(() => _busy = true);
    try {
      await repository.dismiss(item.id);
      if (mounted) setState(() => _hidden.add(item.id));
    } catch (_) {
      // Keep it on screen; the learner can try again.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final repository = context.read<StudyPlanRepository?>();
    final visible = widget.items
        .where((item) => !_hidden.contains(item.id))
        .toList();
    if (repository == null || visible.isEmpty) return const SizedBox.shrink();
    final theme = context.appTheme;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
      child: Column(
        key: const Key('companion-follow-ups'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Gợi ý tiếp theo', style: AppTypography.titleSmall),
          const SizedBox(height: AppSpacing.xs),
          for (final item in visible)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: Container(
                padding: const EdgeInsets.all(AppSpacing.md),
                decoration: BoxDecoration(
                  color: theme.surfaceSubtle,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      planKindLabel(item.kind),
                      style: AppTypography.titleSmall,
                    ),
                    Text(item.reason, style: AppTypography.bodySmall),
                    Wrap(
                      spacing: AppSpacing.sm,
                      children: [
                        AppPrimaryButton(
                          label: 'Start',
                          fullWidth: false,
                          onPressed: _busy
                              ? null
                              : () => _start(repository, item),
                        ),
                        AppTextButton(
                          label: 'Not today',
                          onPressed: _busy
                              ? null
                              : () => _later(repository, item),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}
