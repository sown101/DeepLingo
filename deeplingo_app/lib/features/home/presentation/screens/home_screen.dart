import 'dart:async';

import 'package:flutter/material.dart';

import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/auth/session_manager.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/components/app_icon.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_mascot.dart';
import '../../../../design_system/components/app_tab_bar.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../plan/domain/plan_models.dart';
import '../../../plan/domain/plan_repository.dart';
import '../../../progress/domain/learner_stats.dart';
import '../../../progress/presentation/activity_charts.dart';
import '../../../words/domain/words.dart';
import '../home_evidence.dart';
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
  List<int>? _dueCounts;
  bool _calendarFailed = false;
  bool _wordsFailed = false;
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
      _dueCounts = null;
      _calendarFailed = false;
      _wordsFailed = false;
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
      final words = context.read<WordsRepository?>();
      final plan = await context.read<StudyPlanRepository>().today(localDay());
      if (!_isCurrent(generation)) return;
      setState(() {
        if (_plan?.day != plan.day) _hidden.clear();
        if (_plan?.languageCode != plan.languageCode) _dueCounts = null;
        _plan = plan;
        _loading = false;
        _failed = false;
      });
      if (words != null) {
        unawaited(_loadWords(words, plan.languageCode, generation));
      }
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
      final calendar = await stats.loadActivityCalendar(
        days: activityCalendarDays,
      );
      if (_isCurrent(generation)) {
        setState(() {
          _calendar = calendar;
          _calendarFailed = false;
        });
      }
    } catch (_) {
      if (_isCurrent(generation)) setState(() => _calendarFailed = true);
    }
  }

  Future<void> _loadWords(
    WordsRepository words,
    String languageCode,
    int generation,
  ) async {
    try {
      final result = await words.list(languageCode: languageCode);
      if (_isCurrent(generation)) {
        setState(() {
          _dueCounts = dueWordCounts(result, DateTime.now());
          _wordsFailed = false;
        });
      }
    } catch (_) {
      if (_isCurrent(generation)) setState(() => _wordsFailed = true);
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
    await context.push<void>(AppRoutes.libraryWatchPath(item.libraryItemId!));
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
    final stats = context.read<LearnerStatsRepository?>();
    final words = context.read<WordsRepository?>();
    final language = _plan?.languageCode;
    final hour = DateTime.now().hour;
    final greeting = hour < 12
        ? s.t('Good morning')
        : hour < 18
        ? s.t('Good afternoon')
        : s.t('Good evening');
    final video = _plan?.items
        .where(
          (item) =>
              item.kind == PlanItemKind.videoPractice &&
              item.status == PlanItemStatus.open &&
              !_hidden.contains(item.id),
        )
        .firstOrNull;

    return Scaffold(
      backgroundColor: theme.bg,
      body: RefreshIndicator(
        onRefresh: _load,
        child: SafeArea(
          bottom: false,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 800),
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: tabBarScrollPadding(
                  context,
                  const EdgeInsets.fromLTRB(12, 12, 12, 24),
                ),
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Semantics(
                          header: true,
                          label: s.t('Home'),
                          child: Text(
                            greeting,
                            key: const Key('home-heading'),
                            style: AppTypography.displayMedium.copyWith(
                              color: theme.textPrimary,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: s.t('Profile'),
                        style: IconButton.styleFrom(
                          backgroundColor: theme.primaryContainer,
                        ),
                        onPressed: () => context.go(AppRoutes.profile),
                        icon: const AppIcon(Icons.person_rounded),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    MaterialLocalizations.of(context)
                        .formatFullDate(DateTime.now()),
                    style: AppTypography.caption.copyWith(
                      color: theme.textSecondary,
                    ),
                  ),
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
                  if (video != null) ...[
                    _ResumeVideo(
                      item: video,
                      busy: _busy,
                      onResume: () => _start(video),
                      onDismiss: () => _dismiss(video),
                    ),
                    const SizedBox(height: AppSpacing.md),
                  ],
                  if (stats != null || (words != null && language != null)) ...[
                    HomeEvidence(
                      calendar: _calendar,
                      showActivity: stats != null,
                      calendarFailed: _calendarFailed,
                      dueCounts: _dueCounts,
                      showWords: words != null && language != null,
                      wordsFailed: _wordsFailed,
                      retryActivity: () {
                        if (stats != null) _loadCalendar(stats, _generation);
                      },
                      retryWords: () {
                        if (words != null && language != null) {
                          _loadWords(words, language, _generation);
                        }
                      },
                      openProgress: () => context.go(AppRoutes.progress),
                      openReview: () => context.push(AppRoutes.review),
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

class _ResumeVideo extends StatelessWidget {
  const _ResumeVideo({
    required this.item,
    required this.busy,
    required this.onResume,
    required this.onDismiss,
  });

  final PlanItem item;
  final bool busy;
  final VoidCallback onResume;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return AppCard(
      key: const Key('home-resume-card'),
      variant: AppCardVariant.elevated,
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              const AppMascot(size: 48),
              const SizedBox(width: AppSpacing.sm),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(s.t('Resume watching'), style: AppTypography.caption),
                    Text(
                      item.videoTitle ?? s.t('Watch a video'),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: AppTypography.titleMedium,
                    ),
                  ],
                ),
              ),
              IconButton(
                tooltip: s.t('Not today'),
                onPressed: busy ? null : onDismiss,
                icon: const AppIcon(Icons.close_rounded),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.sm),
          FilledButton(
            onPressed: busy ? null : onResume,
            style: FilledButton.styleFrom(
              minimumSize: const Size(0, 52),
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            ),
            child: Text(s.t('Resume this video'), textAlign: TextAlign.center),
          ),
        ],
      ),
    );
  }
}
