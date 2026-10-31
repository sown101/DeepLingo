import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/api/api_client.dart';
import '../../../core/cache/read_cache.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../shared/learner_scope.dart';
import '../data/speaking_analysis_repository.dart';
import '../domain/realtime_models.dart';

String _plural(int n, String word) => '$n $word${n == 1 ? '' : 's'}';

/// Counts and word names from the session: no speech, no score.
class SummaryCard extends StatelessWidget {
  const SummaryCard(this.summary, {super.key});
  final SessionSummary summary;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md),
      child: AppCard(
        key: const Key('session-summary'),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              s.t('Session summary'),
              style: AppTypography.bodyMedium.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            Text(
              s.t('You spoke {v1}.', {
                'v1': _plural(summary.spokenTurns, 'time'),
              }),
            ),
            Text(
              '${_plural(summary.corrections, 'correction')} · '
              '${_plural(summary.hints, 'hint')} · '
              '${_plural(summary.suggestions, 'idea request')}',
              style: AppTypography.caption.copyWith(color: theme.textSecondary),
            ),
            if (summary.wordsToReuse.isNotEmpty)
              Text(
                s.t('Words to try again: {v1}', {
                  'v1': summary.wordsToReuse.join(', '),
                }),
              ),
            if (summary.weakWords.isNotEmpty)
              Text(
                s.t('Words to practise saying: {v1}', {
                  'v1': summary.weakWords.join(', '),
                }),
              ),
            if (summary.errorTypes.isNotEmpty)
              Text(
                s.t('Grammar to review: {v1}', {
                  'v1': summary.errorTypes
                      .map((kind) => kind.replaceAll('_', ' '))
                      .join(', '),
                }),
              ),
            if (summary.grammarNotes.isNotEmpty) ...[
              for (final note in summary.grammarNotes)
                Padding(
                  padding: const EdgeInsets.only(top: AppSpacing.sm),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(note.note),
                      if (note.example != null)
                        Text(
                          note.example!,
                          style: AppTypography.bodySmall.copyWith(
                            color: theme.textSecondary,
                          ),
                        ),
                    ],
                  ),
                ),
              Text(
                s.t('Short notes, not yet reviewed by an editor.'),
                style: AppTypography.caption.copyWith(
                  color: theme.textSecondary,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Which saved words the learner really used, read once the server has analysed the session.
class SessionAnalysisSection extends StatefulWidget {
  const SessionAnalysisSection({
    required this.analysis,
    this.interval = const Duration(seconds: 1),
    super.key,
  });
  final AnalysisReference analysis;
  final Duration interval;

  @override
  State<SessionAnalysisSection> createState() => _SessionAnalysisSectionState();
}

class _SessionAnalysisSectionState extends State<SessionAnalysisSection>
    with LearnerScope<SessionAnalysisSection> {
  static const _patience = Duration(minutes: 15);
  late final DateTime _started = DateTime.now();
  SpeakingAnalysis? _view;
  bool _failed = false;
  Timer? _timer;
  ReviewStrings get s => ReviewStrings.of(context);

  AnalysisStatus get _status => _view?.status ?? widget.analysis.status;

  @override
  void initState() {
    super.initState();
    initLearnerScope();
    if (widget.analysis.status != AnalysisStatus.unavailable) _load();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    _timer?.cancel();
    if (mounted) setState(() => _view = null);
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    _timer?.cancel();
    final scope = scopeRevision;
    setState(() => _failed = false);
    final repository = SpeakingAnalysisRepository(context.read<ApiClient>());
    final cache = context.read<ReadCache?>();
    try {
      final view = await repository.load(widget.analysis.sessionId);
      if (!currentScope(scope)) return;
      setState(() => _view = view);
      if (view.status == AnalysisStatus.completed) {
        // Words the learner used may have moved: reload what depends on them.
        cache?.markAllStale();
      } else if (view.status.pending &&
          DateTime.now().difference(_started) < _patience) {
        _timer = Timer(widget.interval, _load);
      }
    } catch (_) {
      if (currentScope(scope)) setState(() => _failed = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = _status;
    final Widget body;
    if (_failed) {
      body = Column(
        key: const Key('analysis-failed'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s.t('Your speaking update could not be loaded.')),
          AppTextButton(label: s.t('Retry'), onPressed: _load),
        ],
      );
    } else if (status.pending) {
      body = Text(
        s.t('Reviewing how you used your selected words…'),
        key: const Key('analysis-pending'),
      );
    } else if (status == AnalysisStatus.completed) {
      final events = _view?.events ?? const <AnalysisEvent>[];
      body = events.isEmpty
          ? Text(s.t('No reliable word use was confirmed in this session.'))
          : Column(
              key: const Key('analysis-events'),
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final event in events)
                  Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: event.text,
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        TextSpan(
                          text:
                              ' · ${event.use == AnalysisUse.framed ? s.t('Used with support') : s.t('Used independently')}',
                        ),
                      ],
                    ),
                  ),
              ],
            );
    } else {
      body = Text(
        s.t(
          'Your speaking update could not be completed. You can continue practising.',
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            s.t('Speaking practice update'),
            style: AppTypography.bodyMedium.copyWith(
              fontWeight: FontWeight.w600,
            ),
          ),
          body,
        ],
      ),
    );
  }
}
