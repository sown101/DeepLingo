import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/auth/session_manager.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_tab_bar.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../companion/domain/companion_models.dart';
import '../../../plan/domain/plan_models.dart';
import '../../../plan/domain/plan_repository.dart';
import '../../../progress/domain/learner_stats.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with RevalidateWhenVisible {
  StudyPlan? _plan;
  ActivityCalendar? _calendar;
  bool _loading = true;
  bool _failed = false;
  bool _busy = false;
  String? _dismissError;
  final _hidden = <String>{};
  int _generation = 0;
  int _sessionGeneration = 0;
  SessionManager? _session;
  String? _principal;

  @override
  void initState() {
    super.initState();
    _session = context.read<SessionManager?>();
    _principal = _session?.principalId;
    _session?.addListener(_onSessionChanged);
    _load();
  }

  bool _isCurrent(int generation) =>
      mounted &&
      generation == _generation &&
      _principal == _session?.principalId;

  bool _isSameSession(int generation) =>
      mounted &&
      generation == _sessionGeneration &&
      _principal == _session?.principalId;

  void _onSessionChanged() {
    final principal = _session?.principalId;
    if (principal == _principal) return;
    _generation++;
    _sessionGeneration++;
    setState(() {
      _principal = principal;
      _plan = null;
      _calendar = null;
      _hidden.clear();
      _busy = false;
      _failed = false;
      _dismissError = null;
      _loading = _session?.status == SessionStatus.authenticated;
    });
    if (_loading) _load();
  }

  Future<void> _load({bool background = false}) async {
    final generation = ++_generation;
    if (!background) {
      setState(() {
        _loading = true;
        _failed = false;
      });
    }
    final stats = context.read<LearnerStatsRepository?>();
    if (stats != null) {
      unawaited(_loadCalendar(stats, generation));
    }
    try {
      final plan = await context.read<StudyPlanRepository>().today(localDay());
      if (!_isCurrent(generation)) return;
      setState(() {
        if (_plan?.day != plan.day) _hidden.clear();
        _plan = plan;
        _loading = false;
        _failed = false;
      });
    } catch (_) {
      if (!_isCurrent(generation)) return;
      setState(() {
        _loading = false;
        _failed = true;
      });
    }
  }

  Future<void> _loadCalendar(
    LearnerStatsRepository stats,
    int generation,
  ) async {
    try {
      final calendar = await stats.loadActivityCalendar(days: 35);
      if (_isCurrent(generation)) setState(() => _calendar = calendar);
    } catch (_) {
      // The streak is secondary; suggestions are still available.
    }
  }

  @override
  void revalidate() => _load(background: true);

  Future<void> _recordAcceptance(
    StudyPlanRepository repository,
    String itemId,
  ) async {
    try {
      await repository.accept(itemId);
    } catch (_) {
      // Recording a choice must not keep the learner from their activity.
    }
  }

  Future<void> _start(PlanItem item) async {
    if (_busy) return;
    final generation = _sessionGeneration;
    setState(() => _busy = true);
    unawaited(_recordAcceptance(context.read<StudyPlanRepository>(), item.id));
    await context.push<void>(_itemPath(item));
    if (_isSameSession(generation)) {
      setState(() => _busy = false);
      await _load(background: true);
    }
  }

  Future<void> _dismiss(PlanItem item) async {
    if (_busy) return;
    final generation = _sessionGeneration;
    setState(() {
      _busy = true;
      _dismissError = null;
    });
    try {
      await context.read<StudyPlanRepository>().dismiss(item.id);
      if (_isSameSession(generation)) setState(() => _hidden.add(item.id));
    } catch (_) {
      if (_isSameSession(generation)) {
        setState(
          () => _dismissError =
              'This suggestion could not be dismissed. Please try again.',
        );
      }
    } finally {
      if (_isSameSession(generation)) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _session?.removeListener(_onSessionChanged);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final hour = DateTime.now().hour;
    final greeting = hour < 12
        ? 'Good morning'
        : hour < 18
        ? 'Good afternoon'
        : 'Good evening';
    final items = _plan?.items
        .where(
          (item) =>
              item.status == PlanItemStatus.open && !_hidden.contains(item.id),
        )
        .take(3)
        .toList();

    return Scaffold(
      backgroundColor: theme.bg,
      body: RefreshIndicator(
        onRefresh: _load,
        child: SafeArea(
          bottom: false,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 600),
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: tabBarScrollPadding(
                  context,
                  const EdgeInsets.fromLTRB(20, 16, 20, 24),
                ),
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Semantics(
                          header: true,
                          child: Text(
                            'Home',
                            style: AppTypography.displayMedium.copyWith(
                              color: theme.textPrimary,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Profile',
                        onPressed: () => context.go(AppRoutes.profile),
                        icon: const Icon(Icons.person_rounded),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    _plan?.intro ?? '$greeting — ready for a few minutes?',
                    key: _plan == null ? null : const Key('home-plan-intro'),
                    style: AppTypography.bodyLarge.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                  if (_calendar case final calendar?) ...[
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      '${calendar.currentStreakDays}-day streak',
                      style: AppTypography.caption.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                  ],
                  const SizedBox(height: AppSpacing.lg),
                  if (_loading && _plan == null)
                    const Text('Preparing your suggestions…'),
                  if (_failed) ...[
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('Your suggestions could not be loaded.'),
                          AppTextButton(
                            label: 'Retry suggestions',
                            onPressed: _load,
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                  ],
                  if (_dismissError case final message?) ...[
                    Text(
                      message,
                      style: AppTypography.bodySmall.copyWith(
                        color: theme.error,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                  ],
                  if (items != null && items.isEmpty)
                    Text(
                      'You are all set for today.',
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                  if (items != null)
                    for (final (index, item) in items.indexed) ...[
                      AppEntrance(
                        index: index,
                        child: _SuggestionCard(
                          key: ValueKey(item.id),
                          item: item,
                          busy: _busy,
                          onStart: () => _start(item),
                          onDismiss: () => _dismiss(item),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.md),
                    ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

String _itemPath(PlanItem item) => switch (item.kind) {
  PlanItemKind.review => AppRoutes.review,
  PlanItemKind.videoPractice => AppRoutes.libraryWatchPath(item.libraryItemId!),
  PlanItemKind.myWords => AppRoutes.myWords,
  PlanItemKind.addVideo => AppRoutes.library,
  PlanItemKind.conversation => AppRoutes.companionPath(
    switch (item.companionEntry) {
      PlanCompanionEntry.video => CompanionEntry.video,
      PlanCompanionEntry.review => CompanionEntry.review,
      _ => CompanionEntry.home,
    },
    libraryItemId: item.libraryItemId,
  ),
};

String _itemLabel(PlanItem item) => switch (item.kind) {
  PlanItemKind.review => 'Review',
  PlanItemKind.videoPractice => 'Watch a video',
  PlanItemKind.myWords => 'My words',
  PlanItemKind.addVideo => 'Add a video',
  PlanItemKind.conversation =>
    item.companionEntry == PlanCompanionEntry.home
        ? 'Talk about a topic'
        : 'Talk with your companion',
};

class _SuggestionCard extends StatelessWidget {
  const _SuggestionCard({
    required this.item,
    required this.busy,
    required this.onStart,
    required this.onDismiss,
    super.key,
  });

  final PlanItem item;
  final bool busy;
  final VoidCallback onStart;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return AppCard(
      borderRadius: BorderRadius.circular(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            _itemLabel(item),
            style: AppTypography.titleMedium.copyWith(
              color: theme.textPrimary,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            'About ${item.minutes} min${item.videoTitle == null ? '' : ' · ${item.videoTitle}'}',
            style: AppTypography.caption.copyWith(color: theme.textSecondary),
          ),
          const SizedBox(height: AppSpacing.sm),
          Text(
            item.reason,
            style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.md),
          Row(
            children: [
              Expanded(
                child: AppPrimaryButton(
                  label: 'Start',
                  onPressed: busy ? null : onStart,
                ),
              ),
              const SizedBox(width: AppSpacing.sm),
              Expanded(
                child: AppSecondaryButton(
                  label: 'Not today',
                  onPressed: busy ? null : onDismiss,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
