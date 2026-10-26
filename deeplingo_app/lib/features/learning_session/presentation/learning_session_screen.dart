import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/app_failure.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_dialog.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../shared/activity/application/dictation_playback_controller.dart';
import '../../shared/activity/data/youtube_dictation_playback_controller.dart';
import '../../shared/activity/domain/activity_execution.dart';
import '../../shared/activity/domain/activity_feedback.dart';
import '../../shared/activity/presentation/activity_feedback_sheet.dart';
import '../../shared/activity/presentation/composite_activity_renderer.dart';
import '../../shared/activity/presentation/renderers/cloze_activity_renderer.dart';
import '../../shared/activity/presentation/renderers/dictation_activity_renderer.dart';
import '../../shared/activity/presentation/renderers/mcq_activity_renderer.dart';
import '../../shared/activity/presentation/renderers/sentence_build_activity_renderer.dart';
import '../../shared/activity/presentation/renderers/translation_activity_renderer.dart';
import '../../learning_session/application/learning_session_bloc.dart';
import '../../learning_session/application/learning_session_state.dart';
import '../../learning_session/domain/learning_session_models.dart';
import '../../learning_session/domain/learning_session_repository.dart';
import '../../../core/auth/session_manager.dart';

/// ADR-020 "I know this": the same server-graded runner on its own bloc, so the check
/// never mixes with the video's practice session. Only the server decides "known".
class KnownCheckScreen extends StatelessWidget {
  const KnownCheckScreen({
    required this.libraryItemId,
    required this.learningObjectId,
    this.playbackFactory = const ProductionDictationPlaybackControllerFactory(),
    super.key,
  });

  final String libraryItemId;
  final String learningObjectId;
  final DictationPlaybackControllerFactory playbackFactory;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => LearningSessionBloc(
      repository: context.read<LearningSessionRepository>(),
      session: _sessionOf(context),
      knownCheckLearningObjectId: learningObjectId,
    ),
    child: LearningSessionScreen(
      libraryItemId: libraryItemId,
      playbackFactory: playbackFactory,
    ),
  );
}

/// ADR-020 section 7: practise a saved word from its example sentence. Same runner on its
/// own bloc; the app sends the word id only and never claims the word is known.
class ExamplePracticeScreen extends StatelessWidget {
  const ExamplePracticeScreen({
    required this.conceptId,
    this.playbackFactory = const ProductionDictationPlaybackControllerFactory(),
    super.key,
  });

  final String conceptId;
  final DictationPlaybackControllerFactory playbackFactory;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => LearningSessionBloc(
      repository: context.read<LearningSessionRepository>(),
      session: _sessionOf(context),
      examplePracticeConceptId: conceptId,
    ),
    child: LearningSessionScreen(
      libraryItemId: '',
      playbackFactory: playbackFactory,
    ),
  );
}

SessionManager? _sessionOf(BuildContext context) {
  try {
    return context.read<SessionManager>();
  } catch (_) {
    return null; // tests and previews without an auth session
  }
}

class LearningSessionScreen extends StatefulWidget {
  const LearningSessionScreen({
    required this.libraryItemId,
    this.playbackFactory = const ProductionDictationPlaybackControllerFactory(),
    super.key,
  });

  final String libraryItemId;
  final DictationPlaybackControllerFactory playbackFactory;

  @override
  State<LearningSessionScreen> createState() => _LearningSessionScreenState();
}

class _LearningSessionScreenState extends State<LearningSessionScreen>
    with WidgetsBindingObserver {
  final _textController = TextEditingController();
  final _focusNode = FocusNode();
  int? _selectedOption;
  String? _preparedActivityId;
  DictationPlaybackController? _playback;
  bool _allowPop = false;
  bool _startRequested = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || _startRequested) return;
      _startRequested = true;
      context.read<LearningSessionBloc>().add(
        LearningSessionStarted(widget.libraryItemId),
      );
    });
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
    _playback?.removeListener(_playbackChanged);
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
  Widget build(BuildContext context) =>
      BlocConsumer<LearningSessionBloc, LearningSessionState>(
        listenWhen: (previous, current) =>
            previous.activity?.sessionActivityId !=
            current.activity?.sessionActivityId,
        listener: (context, state) => _prepareActivity(state.activity),
        builder: (context, state) {
          if (state.libraryItemId == widget.libraryItemId &&
              state.activity != null &&
              state.activity!.sessionActivityId != _preparedActivityId) {
            WidgetsBinding.instance.addPostFrameCallback(
              (_) => _prepareActivity(state.activity),
            );
          }
          final child = _buildForState(context, state);
          return PopScope<Object?>(
            canPop: _allowPop || !_requiresLeaveConfirmation(state),
            onPopInvokedWithResult: (didPop, _) {
              if (!didPop && !_allowPop) _confirmLeave();
            },
            child: child,
          );
        },
      );

  Widget _buildForState(BuildContext context, LearningSessionState state) {
    if (state.libraryItemId != null &&
        state.libraryItemId != widget.libraryItemId) {
      return _buildLoading(context, 'Opening practice…');
    }
    return switch (state.stage) {
      LearningSessionStage.idle || LearningSessionStage.starting =>
        _buildLoading(context, 'Starting your practice session…'),
      LearningSessionStage.loadingNext => _buildLoading(
        context,
        'Loading your next activity…',
      ),
      LearningSessionStage.completed => _buildCompletion(context, state),
      LearningSessionStage.error => _buildFailure(context, state),
      LearningSessionStage.unsupportedActivity => _buildUnsupportedActivity(
        context,
        state,
      ),
      _ => _buildActivity(context, state),
    };
  }

  Widget _buildLoading(BuildContext context, String message) => Scaffold(
    backgroundColor: context.appTheme.bg,
    appBar: AppBar(
      title: Text(_title),
      leading: IconButton(
        icon: const Icon(Icons.close_rounded),
        tooltip: 'Leave practice',
        onPressed: _requestLeave,
      ),
    ),
    body: Center(
      child: Padding(
        padding: AppSpacing.screenPadding,
        child: AppLoading(message: message),
      ),
    ),
  );

  Widget _buildActivity(BuildContext context, LearningSessionState state) {
    final activity = state.activity;
    if (activity == null) return _buildLoading(context, 'Loading activity…');
    final feedback = state.feedback;
    final isFeedback = state.stage == LearningSessionStage.showingFeedback;
    final isBusy =
        state.stage == LearningSessionStage.submittingAttempt ||
        state.stage == LearningSessionStage.assessing;
    final playback = _playback?.snapshot;
    final renderer = CompositeActivityRenderer(
      mcqRenderer: McqActivityRenderer(
        selectedIndex: _selectedOption,
        isSubmitted: isFeedback || isBusy,
        onSelect: (value) => setState(() => _selectedOption = value),
      ),
      clozeRenderer: ClozeActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: isFeedback || isBusy,
        onChanged: (_) => setState(() {}),
        onSubmitted: (_) => _submit(state),
      ),
      dictationRenderer: DictationActivityRenderer(
        playbackState: playback?.status ?? DictationPlaybackStatus.initializing,
        playbackProgress: playback?.progress ?? 0,
        playbackError: playback?.errorMessage,
        textController: _textController,
        focusNode: _focusNode,
        isSubmitted: isFeedback || isBusy,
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
        playerHost: _playback?.buildHost(),
      ),
      translationRenderer: TranslationActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: isFeedback || isBusy,
        onChanged: (_) => setState(() {}),
      ),
      sentenceBuildRenderer: SentenceBuildActivityRenderer(
        controller: _textController,
        focusNode: _focusNode,
        isSubmitted: isFeedback || isBusy,
        onChanged: (_) => setState(() {}),
      ),
    );
    final shell = Scaffold(
      backgroundColor: context.appTheme.bg,
      appBar: AppBar(
        title: Text(_title),
        leading: IconButton(
          icon: const Icon(Icons.close_rounded),
          tooltip: 'Leave practice',
          onPressed: _requestLeave,
        ),
      ),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: SingleChildScrollView(
                padding: AppSpacing.screenPadding,
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 600),
                    child: renderer.build(context, activity),
                  ),
                ),
              ),
            ),
            if (isFeedback)
              ActivityFeedbackSheet(
                isCorrect: feedback?.correct ?? false,
                outcome: feedback?.outcome,
                explanation: feedback?.feedbackText,
                onContinue: () => context.read<LearningSessionBloc>().add(
                  const LearningSessionContinued(),
                ),
              )
            else
              _ActionFooter(
                label: state.stage == LearningSessionStage.assessing
                    ? 'Checking your answer…'
                    : state.stage == LearningSessionStage.submittingAttempt
                    ? 'Saving your answer…'
                    : 'Check',
                isLoading: isBusy,
                isEnabled: state.canSubmit && _hasAnswer(activity),
                onPressed: () => _submit(state),
              ),
          ],
        ),
      ),
    );
    return shell;
  }

  Widget _buildUnsupportedActivity(
    BuildContext context,
    LearningSessionState state,
  ) {
    final activity = state.activity;
    if (activity == null) return _buildFailure(context, state);
    return Scaffold(
      backgroundColor: context.appTheme.bg,
      appBar: AppBar(title: Text(_title)),
      body: SafeArea(
        child: Padding(
          padding: AppSpacing.screenPadding,
          child: Column(
            children: [
              Expanded(
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 600),
                    child: const CompositeActivityRenderer().build(
                      context,
                      activity,
                    ),
                  ),
                ),
              ),
              _FailureFooter(
                failure: state.failure ?? const ActivityUnavailable(),
                onBack: _returnToVideo,
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildFailure(BuildContext context, LearningSessionState state) {
    final failure = state.failure ?? const UnknownFailure();
    final isAmbiguous = state.attemptOutcomeUnknown;
    final canRetry = state.retryAction != null;
    final title = switch (failure) {
      _
          when learningSessionErrorCode(failure) == 'learning_not_ready' ||
              learningSessionErrorCode(failure) ==
                  'learning_language_not_ready' =>
        'Practice is not ready yet',
      _ when learningSessionErrorCode(failure) == 'practice_unavailable' =>
        'No practice items available',
      _
          when _wordPracticeMessages.containsKey(
            learningSessionErrorCode(failure),
          ) =>
        'This word cannot be practised yet',
      _ when state.attemptOutcomeUnknown => 'Practice paused safely',
      ActivityUnavailable() => 'Activity temporarily unavailable',
      _ => 'Practice paused',
    };
    final message = isAmbiguous
        ? 'We could not confirm whether your answer was saved. Your original submission is retained. Retry submission to reconcile it safely; do not replace the answer.'
        : switch (learningSessionErrorCode(failure)) {
            'learning_not_ready' || 'learning_language_not_ready' => 'Learning material is still being prepared. Return to the video and check again soon.',
            'practice_unavailable' =>
              'No practice items are available for this video yet.',
            final String code when _wordPracticeMessages.containsKey(code) =>
              _wordPracticeMessages[code]!,
            _ => failure.message,
          };
    return Scaffold(
      backgroundColor: context.appTheme.bg,
      appBar: AppBar(title: Text(_title)),
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: AppSpacing.screenPadding,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: _FailureCard(
                title: title,
                message: message,
                retryLabel: switch (state.retryAction) {
                  LearningSessionRetryAction.start => 'Retry Practice',
                  LearningSessionRetryAction.loadNext => 'Retry loading',
                  LearningSessionRetryAction.assess => 'Retry assessment',
                  LearningSessionRetryAction.reconcile => 'Retry submission',
                  null => null,
                },
                onRetry: canRetry
                    ? () => context.read<LearningSessionBloc>().add(
                        const LearningSessionRetryRequested(),
                      )
                    : null,
                onBack: _returnToVideo,
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildCompletion(BuildContext context, LearningSessionState state) {
    final known = state.known == true;
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: Text(_title)),
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: AppSpacing.screenPadding,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: AppCard(
                padding: const EdgeInsets.all(AppSpacing.xxl),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      _knownCheck && !known
                          ? Icons.replay_rounded
                          : Icons.check_circle_outline_rounded,
                      size: 52,
                      color: _knownCheck && !known
                          ? theme.warning
                          : theme.success,
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    Text(
                      !_knownCheck
                          ? 'Practice complete'
                          : known
                          ? 'Marked as known'
                          : 'Keep practising this word',
                      key: const Key('session-complete-title'),
                      style: AppTypography.displayMedium.copyWith(
                        color: theme.textPrimary,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    Text(
                      !_knownCheck
                          ? 'Your progress has been saved.'
                          : known
                          ? 'You got every answer right, so this word will '
                                'not come up in new practice. It stays in your '
                                'reviews, spaced far apart.'
                          : 'Not every answer was right, so this word stays '
                                'in your practice. Your answers were saved.',
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.textSecondary,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: AppSpacing.xl),
                    AppPrimaryButton(
                      label: _examplePractice
                          ? 'Back to my words'
                          : 'Back to video',
                      onPressed: _returnToVideo,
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

  bool _requiresLeaveConfirmation(LearningSessionState state) =>
      !_allowPop &&
      state.sessionId != null &&
      state.stage != LearningSessionStage.completed &&
      state.stage != LearningSessionStage.idle;

  Future<void> _confirmLeave() async {
    final leave = await AppConfirmationDialog.show(
      context: context,
      title: 'Leave practice?',
      content: 'Your session will stay available to resume.',
      confirmLabel: 'Leave',
      cancelLabel: 'Stay',
    );
    if (leave == true && mounted) {
      setState(() => _allowPop = true);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) context.pop();
      });
    }
  }

  bool get _knownCheck =>
      context.read<LearningSessionBloc>().knownCheckLearningObjectId != null;

  bool get _examplePractice =>
      context.read<LearningSessionBloc>().examplePracticeConceptId != null;

  String get _title => _examplePractice
      ? 'Practise a word'
      : _knownCheck
      ? 'Quick check'
      : 'Practice';

  void _returnToVideo() {
    _playback?.pause();
    if (context.canPop()) Navigator.of(context).maybePop();
  }

  void _requestLeave() {
    if (_requiresLeaveConfirmation(context.read<LearningSessionBloc>().state)) {
      _confirmLeave();
    } else {
      _returnToVideo();
    }
  }

  bool _hasAnswer(ActivityExecution activity) => switch (activity) {
    McqActivity() => _selectedOption != null,
    ClozeActivity() ||
    DictationActivity() ||
    TranslationActivity() ||
    SentenceBuildActivity() => _textController.text.trim().isNotEmpty,
    UnknownActivity() => false,
  };

  void _submit(LearningSessionState state) {
    final activity = state.activity;
    if (activity == null || !state.canSubmit || !_hasAnswer(activity)) return;
    final answer = switch (activity) {
      McqActivity() => McqActivityAnswer(_selectedOption!),
      ClozeActivity() ||
      DictationActivity() ||
      TranslationActivity() ||
      SentenceBuildActivity() => TextActivityAnswer(
        _textController.text.trim(),
      ),
      UnknownActivity() => null,
    };
    if (answer != null) {
      FocusScope.of(context).unfocus();
      context.read<LearningSessionBloc>().add(
        LearningSessionAttemptSubmitted(answer),
      );
    }
  }
}

class _ActionFooter extends StatelessWidget {
  const _ActionFooter({
    required this.label,
    required this.isLoading,
    required this.isEnabled,
    required this.onPressed,
  });

  final String label;
  final bool isLoading;
  final bool isEnabled;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => Container(
    padding: AppSpacing.screenPadding,
    decoration: BoxDecoration(
      color: context.appTheme.surface,
      border: Border(top: BorderSide(color: context.appTheme.border)),
    ),
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 600),
        child: AppPrimaryButton(
          label: label,
          isLoading: isLoading,
          onPressed: isEnabled ? onPressed : null,
        ),
      ),
    ),
  );
}

class _FailureFooter extends StatelessWidget {
  const _FailureFooter({required this.failure, required this.onBack});

  final AppFailure failure;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) => _FailureCard(
    title: 'Activity unavailable',
    message: failure.message,
    onBack: onBack,
  );
}

class _FailureCard extends StatelessWidget {
  const _FailureCard({
    required this.title,
    required this.message,
    required this.onBack,
    this.retryLabel,
    this.onRetry,
  });

  final String title;
  final String message;
  final String? retryLabel;
  final VoidCallback? onRetry;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.xl),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.cloud_off_rounded, size: 44, color: theme.error),
          const SizedBox(height: AppSpacing.md),
          Text(
            title,
            style: AppTypography.titleLarge.copyWith(color: theme.textPrimary),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: AppSpacing.sm),
          Text(
            message,
            style: AppTypography.bodyMedium.copyWith(
              color: theme.textSecondary,
            ),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: AppSpacing.lg),
          if (onRetry != null && retryLabel != null) ...[
            AppPrimaryButton(label: retryLabel!, onPressed: onRetry),
            const SizedBox(height: AppSpacing.sm),
          ],
          AppSecondaryButton(label: 'Back to video', onPressed: onBack),
        ],
      ),
    );
  }
}

/// Why a saved word cannot be practised from its example (server error codes, ADR-020).
const _wordPracticeMessages = <String, String>{
  'practice_needs_more_words': 'Save a few more words to practise this one.',
  'word_known': 'You already know this word.',
  'example_unavailable':
      'This word has no example to practise yet. Open its examples first.',
  'word_not_found': 'This word is no longer in your words.',
};
