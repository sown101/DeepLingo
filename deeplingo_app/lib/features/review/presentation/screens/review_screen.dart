import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../../companion/domain/companion_models.dart';
import '../../application/dictation_playback_controller.dart';
import '../../application/review_bloc.dart';
import '../../application/review_ui_state.dart';
import '../../data/youtube_dictation_playback_controller.dart';
import '../../domain/activity_execution.dart';
import '../../domain/review_models.dart';
import '../renderers/cloze_activity_renderer.dart';
import '../renderers/composite_activity_renderer.dart';
import '../renderers/dictation_activity_renderer.dart';
import '../renderers/mcq_activity_renderer.dart';
import '../renderers/sentence_build_activity_renderer.dart';
import '../renderers/translation_activity_renderer.dart';
import '../review_activity_shell.dart';
import '../../../../design_system/components/app_tab_bar.dart';
import '../../domain/review_forecast.dart';

class ReviewScreen extends StatefulWidget {
  const ReviewScreen({
    this.playbackFactory = const ProductionDictationPlaybackControllerFactory(),
    super.key,
  });

  final DictationPlaybackControllerFactory playbackFactory;

  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen>
    with WidgetsBindingObserver {
  final _textController = TextEditingController();
  final _focusNode = FocusNode();
  int? _selectedOption;
  String? _preparedActivityId;
  DictationPlaybackController? _playback;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed &&
        _playback?.snapshot.status == DictationPlaybackStatus.playing) {
      _playback?.pause();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _playback?.dispose();
    _textController.dispose();
    _focusNode.dispose();
    super.dispose();
  }

  void _prepareActivity(ActivityExecution? activity) {
    if (activity == null || activity.sessionActivityId == _preparedActivityId) {
      return;
    }
    _playback?.removeListener(_playbackChanged);
    _playback?.dispose();
    _playback = null;
    _preparedActivityId = activity.sessionActivityId;
    _selectedOption = null;
    _textController.clear();
    if (activity is DictationActivity) {
      _playback = widget.playbackFactory.create(activity.audio)
        ..addListener(_playbackChanged);
    }
    if (mounted) setState(() {});
  }

  void _playbackChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) => BlocConsumer<ReviewBloc, ReviewUiState>(
    listenWhen: (previous, current) =>
        previous.activity?.sessionActivityId !=
        current.activity?.sessionActivityId,
    listener: (context, state) => _prepareActivity(state.activity),
    builder: (context, state) {
      final activity = state.activity;
      if (activity != null &&
          activity.sessionActivityId != _preparedActivityId) {
        WidgetsBinding.instance.addPostFrameCallback(
          (_) => _prepareActivity(activity),
        );
      }
      return switch (state.stage) {
        ReviewUiStage.idle => _buildLanding(context),
        ReviewUiStage.loadingSession ||
        ReviewUiStage.loadingNext => _buildLoading(context),
        ReviewUiStage.completed => _buildCompletion(context, state),
        ReviewUiStage.error => _buildError(context, state),
        _ => _buildActivity(context, state),
      };
    },
  );

  Widget _buildLanding(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(
        title: const Text('Review'),
        actions: [
          IconButton(
            tooltip: 'Talk through your review words',
            icon: const Icon(Icons.forum_rounded),
            onPressed: () =>
                context.push(AppRoutes.companionPath(CompanionEntry.review)),
          ),
        ],
      ),
      body: SafeArea(
        bottom: false,
        child: Center(
          child: SingleChildScrollView(
            padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 600),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AppEntrance(
                    child: Container(
                      padding: const EdgeInsets.all(AppSpacing.xl),
                      decoration: BoxDecoration(
                        color: theme.primary,
                        borderRadius: BorderRadius.circular(28),
                      ),
                      child: Column(
                        children: [
                          const SizedBox(height: AppSpacing.md),
                          const _ReviewDeck(),
                          const SizedBox(height: AppSpacing.xl),
                          Text(
                            'Ready to Review',
                            style: AppTypography.displayMedium.copyWith(
                              color: theme.onPrimary,
                            ),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: AppSpacing.xs),
                          Text(
                            'Practice the items selected for you by DeepLingo.',
                            style: AppTypography.bodyMedium.copyWith(
                              color: theme.onPrimary.withAlpha(200),
                            ),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: AppSpacing.xl),
                          SizedBox(
                            width: double.infinity,
                            height: 52,
                            child: FilledButton.icon(
                              style: FilledButton.styleFrom(
                                backgroundColor: theme.bg,
                                foregroundColor: theme.primary,
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(16),
                                ),
                                textStyle: AppTypography.labelLarge.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              icon: const Icon(Icons.play_arrow_rounded),
                              label: const Text('Start Review Session'),
                              onPressed: () => context.read<ReviewBloc>().add(
                                const ReviewStarted(),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const _ForecastSection(),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildLoading(BuildContext context) => Scaffold(
    backgroundColor: context.appTheme.bg,
    appBar: AppBar(title: const Text('Review')),
    body: const AppLoading(message: 'Loading review…'),
  );

  Widget _buildActivity(BuildContext context, ReviewUiState state) {
    final activity = state.activity;
    if (activity == null) return _buildLoading(context);
    final feedback = state.feedback;
    final submitting =
        state.stage == ReviewUiStage.submittingAttempt ||
        state.stage == ReviewUiStage.assessing;
    final playback = _playback?.snapshot;
    final renderer = CompositeActivityRenderer(
      mcqRenderer: McqActivityRenderer(
        selectedIndex: _selectedOption,
        isSubmitted: state.stage == ReviewUiStage.showingFeedback,
        onSelect: (value) => setState(() => _selectedOption = value),
      ),
      clozeRenderer: ClozeActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: state.stage == ReviewUiStage.showingFeedback,
        onChanged: (_) => setState(() {}),
        onSubmitted: (_) => _submit(state),
      ),
      dictationRenderer: DictationActivityRenderer(
        playbackState: playback?.status ?? DictationPlaybackStatus.initializing,
        playbackProgress: playback?.progress ?? 0,
        playbackError: playback?.errorMessage,
        textController: _textController,
        focusNode: _focusNode,
        isSubmitted: state.stage == ReviewUiStage.showingFeedback,
        onTextChanged: (_) => setState(() {}),
        onSubmitted: (_) => _submit(state),
        onPlayPause: () {
          final controller = _playback;
          if (controller == null) return;
          if (controller.snapshot.status == DictationPlaybackStatus.playing) {
            controller.pause();
          } else {
            controller.play();
          }
        },
        onReplay: () => _playback?.replay(),
      ),
      translationRenderer: TranslationActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: submitting || state.stage == ReviewUiStage.showingFeedback,
        onChanged: (_) => setState(() {}),
      ),
      sentenceBuildRenderer: SentenceBuildActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: submitting || state.stage == ReviewUiStage.showingFeedback,
        onChanged: (_) => setState(() {}),
      ),
    );
    final shell = ReviewActivityShell(
      activity: activity,
      renderer: renderer,
      progress: state.progress.fraction,
      currentStep: state.progress.currentPosition,
      totalSteps: state.progress.total,
      onClose: () {
        _playback?.pause();
        context.go(AppRoutes.home);
      },
      onSubmit: () => _submit(state),
      isSubmitting: submitting,
      isActionEnabled: state.canSubmit && _hasAnswer(activity),
      actionLabel: state.stage == ReviewUiStage.assessing
          ? 'Checking your answer'
          : 'Check',
      showFeedback: state.stage == ReviewUiStage.showingFeedback,
      isCorrect: feedback?.correct ?? false,
      feedbackOutcome: feedback?.outcome,
      feedbackExplanation: feedback?.feedbackText,
      onNext: () =>
          context.read<ReviewBloc>().add(const ReviewContinueRequested()),
    );
    if (_playback == null) return shell;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        shell,
        Positioned(
          left: -160,
          bottom: 0,
          width: 160,
          height: 90,
          child: IgnorePointer(
            child: Opacity(opacity: 0.01, child: _playback!.buildHost()),
          ),
        ),
      ],
    );
  }

  bool _hasAnswer(ActivityExecution activity) => switch (activity) {
    McqActivity() => _selectedOption != null,
    ClozeActivity() ||
    DictationActivity() ||
    TranslationActivity() ||
    SentenceBuildActivity() => _textController.text.trim().isNotEmpty,
    UnknownActivity() => false,
  };

  void _submit(ReviewUiState state) {
    final activity = state.activity;
    if (activity == null || !state.canSubmit || !_hasAnswer(activity)) return;
    final answer = switch (activity) {
      McqActivity() => McqAnswer(_selectedOption!),
      ClozeActivity() ||
      DictationActivity() ||
      TranslationActivity() ||
      SentenceBuildActivity() => TextAnswer(_textController.text.trim()),
      UnknownActivity() => null,
    };
    if (answer != null) {
      FocusScope.of(context).unfocus();
      context.read<ReviewBloc>().add(ReviewSubmissionRequested(answer));
    }
  }

  Widget _buildCompletion(BuildContext context, ReviewUiState state) {
    final theme = context.appTheme;
    final nothingDue = state.completion == ReviewCompletion.nothingDue;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('Review')),
      body: SafeArea(
        bottom: false,
        child: Center(
          child: Padding(
            padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: AppCard(
                padding: const EdgeInsets.all(AppSpacing.xxl),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      nothingDue
                          ? Icons.check_circle_outline_rounded
                          : Icons.celebration_rounded,
                      size: 52,
                      color: theme.success,
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    Text(
                      nothingDue ? "You're all caught up" : 'Review complete',
                      style: AppTypography.displayMedium.copyWith(
                        color: theme.textPrimary,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    Text(
                      nothingDue
                          ? 'There are no review items due right now.'
                          : 'Your progress has been saved.',
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: AppSpacing.xl),
                    AppPrimaryButton(
                      label: 'Back to Home',
                      onPressed: () {
                        context.read<ReviewBloc>().add(
                          const ReviewResetRequested(),
                        );
                        context.go(AppRoutes.home);
                      },
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildError(BuildContext context, ReviewUiState state) {
    final theme = context.appTheme;
    final reconciliation = state.retryAction == ReviewRetryAction.reloadSession;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('Review')),
      body: SafeArea(
        bottom: false,
        child: Center(
          child: Padding(
            padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: AppCard(
                padding: const EdgeInsets.all(AppSpacing.xl),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(Icons.cloud_off_rounded, size: 44, color: theme.error),
                    const SizedBox(height: AppSpacing.md),
                    Text(
                      'Review paused',
                      style: AppTypography.titleLarge.copyWith(
                        color: theme.textPrimary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      reconciliation
                          ? 'We need to reload the server session before continuing. Your answer will not be submitted again automatically.'
                          : (state.failure?.message ?? 'Unable to continue.'),
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    AppPrimaryButton(
                      label: reconciliation ? 'Reload Session' : 'Retry',
                      onPressed: () => context.read<ReviewBloc>().add(
                        const ReviewRetryRequested(),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Three fanned cards that spread once when the start card appears.
class _ReviewDeck extends StatelessWidget {
  const _ReviewDeck();

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    Widget card(Color color, {Widget? child}) => Container(
      width: 120,
      height: 150,
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(18),
        boxShadow: const [
          BoxShadow(
            color: Color(0x33000000),
            blurRadius: 20,
            offset: Offset(0, 10),
          ),
        ],
      ),
      child: child,
    );
    return ExcludeSemantics(
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: reduceMotion ? 1 : 0, end: 1),
        duration: const Duration(milliseconds: 700),
        curve: Curves.easeOutBack,
        builder: (context, t, _) => SizedBox(
          width: 200,
          height: 170,
          child: Stack(
            alignment: Alignment.center,
            children: [
              Transform.translate(
                offset: Offset(-22 * t, 4 * t),
                child: Transform.rotate(
                  angle: -0.18 * t,
                  child: card(theme.accent),
                ),
              ),
              Transform.translate(
                offset: Offset(22 * t, 2 * t),
                child: Transform.rotate(
                  angle: 0.15 * t,
                  child: card(theme.primaryContainer),
                ),
              ),
              Transform.translate(
                offset: Offset(0, -6 * t),
                child: card(
                  theme.bg,
                  child: Icon(
                    Icons.style_rounded,
                    size: 44,
                    color: theme.primary,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Read-only schedule overview below the start card. Hidden when the
/// forecast is unavailable; it never drives the review session.
class _ForecastSection extends StatefulWidget {
  const _ForecastSection();

  @override
  State<_ForecastSection> createState() => _ForecastSectionState();
}

class _ForecastSectionState extends State<_ForecastSection> {
  ReviewForecast? _forecast;

  @override
  void initState() {
    super.initState();
    context.read<ReviewForecastRepository?>()?.loadForecast().then((value) {
      if (mounted) setState(() => _forecast = value);
    }, onError: (Object _) {});
  }

  static const _modeLabels = <ForecastReviewMode, (String, String, IconData)>{
    ForecastReviewMode.conceptToMeaning: (
      'Meaning',
      'Recall what it means',
      Icons.translate_rounded,
    ),
    ForecastReviewMode.meaningToConcept: (
      'Recall',
      'Recall the word',
      Icons.lightbulb_outline_rounded,
    ),
    ForecastReviewMode.audioToText: (
      'Listening',
      'Hear and recognise',
      Icons.volume_up_rounded,
    ),
    ForecastReviewMode.textToMeaning: (
      'Reading',
      'Read in context',
      Icons.menu_book_rounded,
    ),
    ForecastReviewMode.productionPrompt: (
      'Production',
      'Use it yourself',
      Icons.edit_rounded,
    ),
    ForecastReviewMode.shadowingPrompt: (
      'Shadowing',
      'Say it after audio',
      Icons.graphic_eq_rounded,
    ),
  };

  static const _weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  @override
  Widget build(BuildContext context) {
    final forecast = _forecast;
    if (forecast == null) return const SizedBox.shrink();
    final theme = context.appTheme;
    final peak = forecast.days.fold<int>(
      1,
      (max, d) => d.due > max ? d.due : max,
    );
    return AppEntrance(
      index: 1,
      child: Padding(
        padding: const EdgeInsets.only(top: AppSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (forecast.dueNowByMode.isNotEmpty) ...[
              Text(
                'Ways you’ll review',
                style: AppTypography.titleSmall.copyWith(
                  color: theme.textPrimary,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              Wrap(
                spacing: AppSpacing.sm,
                runSpacing: AppSpacing.sm,
                children: [
                  for (final item in forecast.dueNowByMode)
                    SizedBox(
                      width: 168,
                      child: AppCard(
                        padding: const EdgeInsets.all(12),
                        borderRadius: BorderRadius.circular(16),
                        child: Row(
                          children: [
                            Container(
                              width: 32,
                              height: 32,
                              decoration: BoxDecoration(
                                color: theme.primary,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Icon(
                                _modeLabels[item.mode]!.$3,
                                size: 18,
                                color: Colors.white,
                              ),
                            ),
                            const SizedBox(width: AppSpacing.sm),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    _modeLabels[item.mode]!.$1,
                                    style: AppTypography.labelLarge.copyWith(
                                      color: theme.textPrimary,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  Text(
                                    '${item.due} ${item.due == 1 ? 'card' : 'cards'}',
                                    style: AppTypography.caption.copyWith(
                                      color: theme.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: AppSpacing.lg),
            ],
            AppCard(
              borderRadius: BorderRadius.circular(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Coming up this week',
                    style: AppTypography.titleSmall.copyWith(
                      color: theme.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  SizedBox(
                    height: 120,
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        for (final (index, day) in forecast.days.indexed)
                          Expanded(
                            child: Semantics(
                              label:
                                  '${index == 0 ? 'Today' : _weekdays[day.date.weekday - 1]}: ${day.due} due',
                              child: ExcludeSemantics(
                                child: Column(
                                  mainAxisAlignment: MainAxisAlignment.end,
                                  children: [
                                    Text(
                                      '${day.due}',
                                      style: AppTypography.caption.copyWith(
                                        color: theme.textSecondary,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                    const SizedBox(height: 4),
                                    TweenAnimationBuilder<double>(
                                      tween: Tween(
                                        begin: 0,
                                        end: day.due / peak,
                                      ),
                                      duration: Duration(
                                        milliseconds: 600 + index * 60,
                                      ),
                                      curve: Curves.easeOutCubic,
                                      builder: (context, value, _) => Container(
                                        width: 24,
                                        height: 4 + 72 * value,
                                        decoration: BoxDecoration(
                                          color: index == 0
                                              ? theme.accent
                                              : theme.primaryContainer,
                                          borderRadius: BorderRadius.circular(
                                            7,
                                          ),
                                        ),
                                      ),
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      index == 0
                                          ? 'Today'
                                          : _weekdays[day.date.weekday - 1],
                                      style: AppTypography.caption.copyWith(
                                        color: theme.textSecondary,
                                        fontSize: 11,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
