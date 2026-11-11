import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../../../design_system/components/app_banner.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../application/jam_cubit.dart';
import '../application/speaking_messages.dart';
import '../domain/speaking_models.dart';
import '../domain/speaking_repository.dart';
import 'speaking_feedback.dart';

class JamScreen extends StatelessWidget {
  const JamScreen({this.recorders, super.key});
  final SpeechRecorderFactory? recorders;

  @override
  Widget build(BuildContext context) => BlocProvider(
    create: (context) => JamCubit(
      repository: context.read<SpeakingRepository>(),
      recorders: recorders ?? RecordSpeechRecorder.new,
    )..loadTopics(),
    child: const JamView(),
  );
}

class JamView extends StatelessWidget {
  const JamView({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return BlocBuilder<JamCubit, JamState>(
      builder: (context, state) {
        final cubit = context.read<JamCubit>();
        final busy = state.phase == JamPhase.live ||
            state.phase == JamPhase.countdown ||
            state.phase == JamPhase.finishing;
        return PopScope(
          canPop: !busy,
          child: Scaffold(
            backgroundColor: theme.bg,
            appBar: AppBar(
              title: Text(
                state.session != null && state.phase != JamPhase.pick
                    ? state.session!.topicTitle
                    : 'Speak for one minute',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              actions: [
                if (state.phase == JamPhase.ready || state.phase == JamPhase.report)
                  TextButton(
                    onPressed: () => cubit.reset(toPick: true),
                    child: const Text('Topics'),
                  ),
              ],
            ),
            body: SafeArea(
              child: Stack(
                children: [
                  ListView(
                    padding: AppSpacing.screenPadding,
                    children: [
                      if (state.message != null) ...[
                        AppBanner(message: state.message!, severity: AppBannerSeverity.warning),
                        const SizedBox(height: AppSpacing.md),
                      ],
                      ...switch (state.phase) {
                        JamPhase.pick || JamPhase.starting => _pick(context, state, cubit),
                        JamPhase.ready || JamPhase.countdown => _prep(context, state, cubit),
                        JamPhase.live => _live(context, state, cubit),
                        JamPhase.finishing => [
                          const SizedBox(height: AppSpacing.huge),
                          const AppLoading(message: 'Analysing your talk…'),
                        ],
                        JamPhase.report => _report(context, state, cubit),
                      },
                    ],
                  ),
                  if (state.phase == JamPhase.live && state.popupHintIds.isNotEmpty)
                    Positioned(
                      left: AppSpacing.base,
                      right: AppSpacing.base,
                      bottom: AppSpacing.base,
                      child: _HintPopups(state: state),
                    ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  List<Widget> _pick(BuildContext context, JamState state, JamCubit cubit) {
    final theme = context.appTheme;
    final starting = state.phase == JamPhase.starting;
    return [
      AppCard(
        variant: AppCardVariant.elevated,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Just a minute', style: AppTypography.titleLarge.copyWith(color: theme.textPrimary)),
            const SizedBox(height: AppSpacing.sm),
            for (final step in const [
              '1. Pick a topic — or let us surprise you.',
              "2. Read the prompt and the words you've already learned.",
              '3. Talk for 60 seconds. Hints pop up when a learned word fits.',
              '4. Get feedback on fluency, grammar, vocabulary and pronunciation.',
            ])
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                child: Text(step, style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary)),
              ),
            const SizedBox(height: AppSpacing.md),
            AppPrimaryButton(
              label: starting ? 'Preparing your topic…' : 'Surprise me',
              icon: Icons.casino_rounded,
              isLoading: starting,
              onPressed: starting ? null : () => cubit.start(),
            ),
          ],
        ),
      ),
      const SizedBox(height: AppSpacing.lg),
      if (state.topicsFailed)
        AppBanner(
          message: 'Topics could not be loaded.',
          severity: AppBannerSeverity.error,
          actionLabel: 'Retry',
          onAction: cubit.loadTopics,
        ),
      for (final topic in state.topics)
        Padding(
          padding: const EdgeInsets.only(bottom: AppSpacing.sm),
          child: AppCard(
            key: ValueKey('topic-${topic.id}'),
            onTap: starting ? null : () => cubit.start(topicId: topic.id),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        topic.category.replaceAll('_', ' ').toUpperCase(),
                        style: AppTypography.caption.copyWith(color: theme.accent),
                      ),
                      const SizedBox(height: AppSpacing.xxs),
                      Text(topic.title, style: AppTypography.titleMedium.copyWith(color: theme.textPrimary)),
                    ],
                  ),
                ),
                AppIcon(Icons.chevron_right_rounded, color: theme.textTertiary),
              ],
            ),
          ),
        ),
    ];
  }

  List<Widget> _prep(BuildContext context, JamState state, JamCubit cubit) {
    final theme = context.appTheme;
    final session = state.session!;
    return [
      AppCard(
        variant: AppCardVariant.elevated,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(session.prompt, style: AppTypography.headlineSmall.copyWith(color: theme.textPrimary)),
            for (final idea in session.ideaStarters) ...[
              const SizedBox(height: AppSpacing.xs),
              Text('• $idea', style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary)),
            ],
          ],
        ),
      ),
      const SizedBox(height: AppSpacing.md),
      _HintTray(session: session, used: const {}),
      if (session.extraPhrases.isNotEmpty) ...[
        const SizedBox(height: AppSpacing.md),
        AppCard(
          variant: AppCardVariant.filled,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Useful new phrases', style: AppTypography.titleSmall.copyWith(color: theme.textPrimary)),
              for (final phrase in session.extraPhrases)
                Padding(
                  padding: const EdgeInsets.only(top: AppSpacing.xs),
                  child: Text(
                    '${phrase.text} — ${phrase.meaning}',
                    style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary),
                  ),
                ),
            ],
          ),
        ),
      ],
      const SizedBox(height: AppSpacing.xl),
      if (state.phase == JamPhase.countdown)
        Center(
          child: Text(
            state.countdown > 0 ? '${state.countdown}' : 'Go!',
            key: const ValueKey('jam-countdown'),
            style: AppTypography.displayLarge.copyWith(color: theme.primary, fontSize: 64),
          ),
        )
      else
        AppPrimaryButton(
          label: 'Start speaking (${session.durationSeconds}s)',
          icon: Icons.mic_rounded,
          onPressed: cubit.begin,
        ),
    ];
  }

  List<Widget> _live(BuildContext context, JamState state, JamCubit cubit) {
    final theme = context.appTheme;
    final session = state.session!;
    final transcript = state.liveTranscript;
    return [
      Row(
        children: [
          Text(
            '${state.secondsLeft}s',
            key: const ValueKey('jam-timer'),
            style: AppTypography.displayMedium.copyWith(
              color: state.secondsLeft <= 10 ? theme.error : theme.primary,
            ),
          ),
          const SizedBox(width: AppSpacing.base),
          Expanded(child: MicLevelBar(level: state.level)),
          const SizedBox(width: AppSpacing.base),
          AppSecondaryButton(label: 'Finish', fullWidth: false, onPressed: cubit.finish),
        ],
      ),
      const SizedBox(height: AppSpacing.sm),
      Text(session.prompt, style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary)),
      const SizedBox(height: AppSpacing.md),
      AppCard(
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 120),
          child: Semantics(
            liveRegion: true,
            child: Text(
              transcript.isEmpty
                  ? 'Start talking — your words appear here every few seconds.'
                  : transcript,
              style: AppTypography.bodyLarge.copyWith(
                color: transcript.isEmpty ? theme.textTertiary : theme.textPrimary,
              ),
            ),
          ),
        ),
      ),
      if (state.liveErrors >= 2) ...[
        const SizedBox(height: AppSpacing.sm),
        Text(
          'Live hints are lagging. Keep talking — your report will still be complete.',
          style: AppTypography.bodySmall.copyWith(color: theme.textTertiary),
        ),
      ],
      const SizedBox(height: AppSpacing.md),
      _HintTray(session: session, used: state.usedHintIds),
      const SizedBox(height: 120),
    ];
  }

  List<Widget> _report(BuildContext context, JamState state, JamCubit cubit) {
    final theme = context.appTheme;
    final report = state.report!;
    return [
      Wrap(
        spacing: AppSpacing.sm,
        runSpacing: AppSpacing.sm,
        children: [
          _Metric(label: 'Speaking time', value: '${(report.speechMs / 1000).round()}s'),
          _Metric(label: 'Words / minute', value: report.wordsPerMinute?.toString() ?? '—'),
          _Metric(label: 'Learned words used', value: '${report.usedHintIds.length}/${report.hintCount}'),
          _Metric(label: 'Fillers', value: '${report.fillerCount}'),
          _Metric(label: 'Long pauses', value: '${report.longPauseCount}'),
        ],
      ),
      const SizedBox(height: AppSpacing.md),
      if (report.feedbackReady)
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Coach feedback', style: AppTypography.titleMedium.copyWith(color: theme.textPrimary)),
              if (report.summary != null) ...[
                const SizedBox(height: AppSpacing.xs),
                Text(report.summary!, style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary)),
              ],
              for (final strength in report.strengths)
                Padding(
                  padding: const EdgeInsets.only(top: AppSpacing.xs),
                  child: Text('✓ $strength', style: AppTypography.bodySmall.copyWith(color: theme.success)),
                ),
            ],
          ),
        )
      else
        const AppBanner(
          message: 'Detailed feedback is unavailable right now, but your talk and metrics are below.',
          severity: AppBannerSeverity.warning,
        ),
      if (report.corrections.isNotEmpty) ...[
        const SizedBox(height: AppSpacing.md),
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Polish these', style: AppTypography.titleMedium.copyWith(color: theme.textPrimary)),
              for (final item in report.corrections)
                Padding(
                  padding: const EdgeInsets.only(top: AppSpacing.sm),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text.rich(
                        TextSpan(children: [
                          TextSpan(text: '“${item.quote}” → ', style: TextStyle(color: theme.error)),
                          TextSpan(
                            text: item.better,
                            style: TextStyle(color: theme.success, fontWeight: FontWeight.w600),
                          ),
                        ]),
                        style: AppTypography.bodyMedium,
                      ),
                      Text(item.explanation, style: AppTypography.bodySmall.copyWith(color: theme.textSecondary)),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ],
      if (report.missedOpportunities.isNotEmpty) ...[
        const SizedBox(height: AppSpacing.md),
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Next time, try using', style: AppTypography.titleMedium.copyWith(color: theme.textPrimary)),
              for (final item in report.missedOpportunities)
                Padding(
                  padding: const EdgeInsets.only(top: AppSpacing.sm),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(item.text, style: AppTypography.titleSmall.copyWith(color: theme.accent)),
                      Text(item.example, style: AppTypography.bodySmall.copyWith(color: theme.textSecondary)),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ],
      if (report.pronunciation != null) ...[
        const SizedBox(height: AppSpacing.md),
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  ScoreRing(score: report.pronunciation!.pronunciation, label: 'Pronunciation'),
                  const SizedBox(width: AppSpacing.base),
                  Expanded(
                    child: Text(
                      report.weakWords.isEmpty
                          ? '${bandTitle(report.pronunciationBand!)} No problem words detected.'
                          : '${bandTitle(report.pronunciationBand!)} Practise: ${report.weakWords.join(', ')}',
                      style: AppTypography.bodyMedium.copyWith(color: theme.textPrimary),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.md),
              ScoreBars(scores: report.pronunciation!),
            ],
          ),
        ),
      ],
      const SizedBox(height: AppSpacing.md),
      AppCard(
        variant: AppCardVariant.filled,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('What you said', style: AppTypography.titleSmall.copyWith(color: theme.textPrimary)),
            const SizedBox(height: AppSpacing.xs),
            Text(report.transcript, style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary)),
          ],
        ),
      ),
      const SizedBox(height: AppSpacing.sm),
      Text(
        "Speaking practice is feedback only — it doesn't change your mastery or review schedule.",
        style: AppTypography.caption.copyWith(color: theme.textTertiary),
      ),
      const SizedBox(height: AppSpacing.lg),
      AppPrimaryButton(label: 'Try this topic again', onPressed: () => cubit.reset(toPick: false)),
      const SizedBox(height: AppSpacing.sm),
      AppSecondaryButton(label: 'New topic', onPressed: () => cubit.reset(toPick: true)),
    ];
  }
}

class _HintTray extends StatelessWidget {
  const _HintTray({required this.session, required this.used});
  final JamSession session;
  final Set<String> used;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    if (session.hints.isEmpty) {
      return Text(
        "Learn words from your videos and they'll show up here as hints.",
        style: AppTypography.bodySmall.copyWith(color: theme.textTertiary),
      );
    }
    return AppCard(
      variant: AppCardVariant.filled,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            "Words you've learned · ${used.length}/${session.hints.length} used",
            style: AppTypography.titleSmall.copyWith(color: theme.textPrimary),
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.sm,
            children: [
              for (final hint in session.hints)
                Container(
                  key: ValueKey('hint-${hint.id}'),
                  padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md, vertical: AppSpacing.sm),
                  decoration: BoxDecoration(
                    color: used.contains(hint.id) ? theme.successContainer : theme.accentContainer,
                    borderRadius: AppRadius.borderMd,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        '${used.contains(hint.id) ? '✓ ' : ''}${hint.text}',
                        style: AppTypography.labelLarge.copyWith(
                          color: used.contains(hint.id) ? theme.success : theme.accent,
                        ),
                      ),
                      if (hint.meaning != null)
                        Text(hint.meaning!, style: AppTypography.caption.copyWith(color: theme.textSecondary)),
                    ],
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _HintPopups extends StatelessWidget {
  const _HintPopups({required this.state});
  final JamState state;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final hints = {for (final hint in state.session!.hints) hint.id: hint};
    return Semantics(
      liveRegion: true,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (final id in state.popupHintIds)
            if (hints[id] case final hint?)
              Container(
                key: ValueKey('popup-$id'),
                width: double.infinity,
                margin: const EdgeInsets.only(top: AppSpacing.sm),
                padding: AppSpacing.insetMd,
                decoration: BoxDecoration(
                  color: theme.surfaceElevated,
                  borderRadius: AppRadius.borderLg,
                  border: Border.all(color: theme.accent, width: 2),
                  boxShadow: const [BoxShadow(color: Color(0x33000000), blurRadius: 16, offset: Offset(0, 6))],
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Try using', style: AppTypography.caption.copyWith(color: theme.textSecondary)),
                    Text(hint.text, style: AppTypography.headlineSmall.copyWith(color: theme.accent)),
                    if (hint.tip != null)
                      Text(hint.tip!, style: AppTypography.bodySmall.copyWith(color: theme.textPrimary)),
                  ],
                ),
              ),
        ],
      ),
    );
  }
}

class _Metric extends StatelessWidget {
  const _Metric({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Container(
      width: 150,
      padding: AppSpacing.insetMd,
      decoration: BoxDecoration(
        color: theme.surface,
        borderRadius: AppRadius.borderMd,
        border: Border.all(color: theme.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(value, style: AppTypography.headlineSmall.copyWith(color: theme.textPrimary)),
          Text(label, style: AppTypography.caption.copyWith(color: theme.textSecondary)),
        ],
      ),
    );
  }
}
