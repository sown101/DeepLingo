import 'dart:async';

import 'package:flutter/material.dart';

import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/auth/session_manager.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../core/l10n/review_strings.dart';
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
import '../../../library/domain/library_repository.dart';
import '../home_videos.dart';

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
    final s = ReviewStrings.of(context);
    final hour = DateTime.now().hour;
    final greeting = hour < 12
        ? s.t('Good morning')
        : hour < 18
        ? s.t('Good afternoon')
        : s.t('Good evening');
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
                            s.t('Home'),
                            style: AppTypography.displayMedium.copyWith(
                              color: theme.textPrimary,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: s.t('Profile'),
                        onPressed: () => context.go(AppRoutes.profile),
                        icon: const Icon(Icons.person_rounded),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    _plan?.intro ??
                        s.t('{greeting} — ready for a few minutes?', {
                          'greeting': greeting,
                        }),
                    key: _plan == null ? null : const Key('home-plan-intro'),
                    style: AppTypography.bodyLarge.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                  if (_calendar case final calendar?) ...[
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      s.t('{n}-day streak', {'n': calendar.currentStreakDays}),
                      style: AppTypography.caption.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                  ],
                  const SizedBox(height: AppSpacing.lg),
                  if (_loading && _plan == null)
                    Text(s.t('Preparing your suggestions…')),
                  if (_failed) ...[
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(s.t('Your suggestions could not be loaded.')),
                          AppTextButton(
                            label: s.t('Retry suggestions'),
                            onPressed: _load,
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                  ],
                  if (_dismissError case final message?) ...[
                    Text(
                      s.t(message),
                      style: AppTypography.bodySmall.copyWith(
                        color: theme.error,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                  ],
                  if (items != null && items.isEmpty)
                    Text(
                      s.t('You are all set for today.'),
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
                  if (context.read<LibraryRepository?>() case final repository?)
                    HomeVideos(
                      key: ValueKey(_principal),
                      repository: repository,
                      refreshRevision: _generation,
                    ),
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
  PlanItemKind.conversation => AppRoutes.agentPath(
    switch (item.companionEntry) {
      PlanCompanionEntry.video => CompanionEntry.video,
      PlanCompanionEntry.review => CompanionEntry.review,
      _ => CompanionEntry.home,
    },
    libraryItemId: item.libraryItemId,
  ),
};

String _itemLabel(PlanItem item, ReviewStrings s) => switch (item.kind) {
  PlanItemKind.review => s.t('Review'),
  PlanItemKind.videoPractice => s.t('Watch a video'),
  PlanItemKind.myWords => s.t('My words'),
  PlanItemKind.addVideo => s.t('Add a video'),
  PlanItemKind.conversation =>
    item.companionEntry == PlanCompanionEntry.home
        ? s.t('Talk about a topic')
        : s.t('Talk with your companion'),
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
    final s = ReviewStrings.of(context);
    final start = ElevatedButton(
      onPressed: busy ? null : onStart,
      child: Text(s.t('Start')),
    );
    final dismiss = OutlinedButton(
      onPressed: busy ? null : onDismiss,
      child: Text(s.t('Not today')),
    );
    final largeText = MediaQuery.textScalerOf(context).scale(15) > 15 * 1.3;
    return AppCard(
      borderRadius: BorderRadius.circular(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            _itemLabel(item, s),
            style: AppTypography.titleMedium.copyWith(
              color: theme.textPrimary,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            item.videoTitle == null
                ? s.t('About {n} min', {'n': item.minutes})
                : s.t('About {n} min · {title}', {
                    'n': item.minutes,
                    'title': item.videoTitle!,
                  }),
            style: AppTypography.caption.copyWith(color: theme.textSecondary),
          ),
          const SizedBox(height: AppSpacing.sm),
          Text(
            item.reason,
            style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.md),
          if (largeText)
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                start,
                const SizedBox(height: AppSpacing.sm),
                dismiss,
              ],
            )
          else
            Row(
              children: [
                Expanded(child: start),
                const SizedBox(width: AppSpacing.sm),
                Expanded(child: dismiss),
              ],
            ),
        ],
      ),
    );
  }
}
