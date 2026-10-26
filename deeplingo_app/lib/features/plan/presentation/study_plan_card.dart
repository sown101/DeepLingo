import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../app/router.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../companion/domain/companion_models.dart';
import '../domain/plan_models.dart';
import '../domain/plan_repository.dart';

const _kindLabel = {
  PlanItemKind.review: 'Review',
  PlanItemKind.conversation: 'Talk with your companion',
  PlanItemKind.videoPractice: 'Practise a video',
  PlanItemKind.myWords: 'My words',
  PlanItemKind.addVideo: 'Add a video',
};

String planKindLabel(PlanItemKind kind) => _kindLabel[kind]!;

/// Where an accepted proposal leads: existing screens only.
String planItemPath(PlanItem item) => switch (item.kind) {
  PlanItemKind.review => AppRoutes.review,
  PlanItemKind.conversation => AppRoutes.companionPath(
    switch (item.companionEntry) {
      PlanCompanionEntry.video => CompanionEntry.video,
      PlanCompanionEntry.review => CompanionEntry.review,
      _ => CompanionEntry.home,
    },
    libraryItemId: item.libraryItemId,
  ),
  PlanItemKind.videoPractice => AppRoutes.libraryPracticePath(
    item.libraryItemId!,
  ),
  PlanItemKind.myWords => AppRoutes.myWords,
  PlanItemKind.addVideo => AppRoutes.library,
};

/// Today's plan (ADR-021 G1): a secondary Home panel; its failure never
/// blocks Home, and it is hidden when no plan repository is provided.
class StudyPlanCard extends StatefulWidget {
  const StudyPlanCard({super.key});

  @override
  State<StudyPlanCard> createState() => _StudyPlanCardState();
}

class _StudyPlanCardState extends State<StudyPlanCard> {
  StudyPlanRepository? _repository;
  StudyPlan? _plan;
  bool _failed = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _repository = context.read<StudyPlanRepository?>();
    _load();
  }

  Future<void> _load() async {
    final repository = _repository;
    if (repository == null) return;
    setState(() => _failed = false);
    try {
      final plan = await repository.today(localDay());
      if (mounted) setState(() => _plan = plan);
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  Future<void> _accept(PlanItem item) async {
    final repository = _repository;
    if (repository == null || _busy) return;
    setState(() => _busy = true);
    try {
      final updated = await repository.accept(item.id);
      if (mounted) setState(() => _plan = _plan?.replacing(updated));
    } catch (_) {
      // Recording the choice is secondary: the learner goes on either way.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    if (mounted) context.push(planItemPath(item));
  }

  Future<void> _dismiss(PlanItem item) async {
    final repository = _repository;
    if (repository == null || _busy) return;
    setState(() => _busy = true);
    try {
      final updated = await repository.dismiss(item.id);
      if (mounted) setState(() => _plan = _plan?.replacing(updated));
    } catch (_) {
      // Keep the proposal on screen; the learner can try again.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_repository == null) return const SizedBox.shrink();
    final theme = context.appTheme;
    final plan = _plan;
    final children = <Widget>[
      Text("Today's plan", style: AppTypography.titleMedium),
      const SizedBox(height: AppSpacing.sm),
    ];
    if (plan == null) {
      children.add(
        _failed
            ? Row(
                children: [
                  Expanded(
                    child: Text(
                      'Your plan is unavailable right now.',
                      style: AppTypography.bodySmall.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                  ),
                  AppTextButton(label: 'Try again', onPressed: _load),
                ],
              )
            : Text(
                'Preparing your plan…',
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
      );
    } else {
      final visible = plan.items
          .where((item) => item.status != PlanItemStatus.dismissed)
          .toList();
      children.add(
        Text(
          plan.intro,
          style: AppTypography.bodyMedium.copyWith(
            color: theme.primary,
            fontWeight: FontWeight.w600,
          ),
        ),
      );
      children.add(const SizedBox(height: AppSpacing.md));
      if (visible.isEmpty) {
        children.add(
          Text(
            'Nothing left for today. Come back tomorrow.',
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
          ),
        );
      }
      for (final item in visible) {
        children.add(
          _PlanItemTile(
            item: item,
            busy: _busy,
            onStart: () => _accept(item),
            onDismiss: () => _dismiss(item),
          ),
        );
        children.add(const SizedBox(height: AppSpacing.sm));
      }
    }
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: children,
      ),
    );
  }
}

class _PlanItemTile extends StatelessWidget {
  const _PlanItemTile({
    required this.item,
    required this.busy,
    required this.onStart,
    required this.onDismiss,
  });

  final PlanItem item;
  final bool busy;
  final VoidCallback onStart;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final accepted = item.status == PlanItemStatus.accepted;
    final title = item.videoTitle;
    return Container(
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: accepted ? theme.successContainer : theme.surfaceSubtle,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(_kindLabel[item.kind]!, style: AppTypography.titleSmall),
          const SizedBox(height: 2),
          Text(
            'About ${item.minutes} min${title == null ? '' : ' · $title'}',
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(item.reason, style: AppTypography.bodyMedium),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            children: [
              AppPrimaryButton(
                label: accepted ? 'Open again' : 'Start',
                fullWidth: false,
                onPressed: busy ? null : onStart,
              ),
              if (item.status == PlanItemStatus.open)
                AppTextButton(
                  label: 'Not today',
                  onPressed: busy ? null : onDismiss,
                ),
            ],
          ),
        ],
      ),
    );
  }
}
