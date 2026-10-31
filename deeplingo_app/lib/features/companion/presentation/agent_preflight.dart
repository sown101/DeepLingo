import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../privacy/data/account_settings_repository.dart';
import '../../shared/learner_scope.dart';
import '../../words/data/api_notebooks_repository.dart';
import '../../words/domain/notebooks.dart';

/// What must be settled before a voice conversation starts: the learner's one
/// voice consent (the server enforces it as well) and, for a free conversation,
/// an optional notebook as the topic.
enum _Gate { loading, granted, ask, failed }

class AgentPreflight extends StatefulWidget {
  const AgentPreflight({
    required this.live,
    required this.showTopic,
    required this.onTopic,
    required this.builder,
    super.key,
  });

  final bool live;
  final bool showTopic;
  final ValueChanged<String?> onTopic;

  /// Builds the start or live controls; `granted` is false until consent is given.
  final Widget Function(BuildContext context, bool granted) builder;

  @override
  State<AgentPreflight> createState() => _AgentPreflightState();
}

class _AgentPreflightState extends State<AgentPreflight>
    with LearnerScope<AgentPreflight> {
  // Without the settings repository the gate is left to the server.
  _Gate _gate = _Gate.granted;
  bool _saving = false, _saveFailed = false;
  List<NotebookSummary> _topics = const [];
  String _topicId = '';
  ReviewStrings get s => ReviewStrings.of(context);

  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _loadConsent();
    if (widget.showTopic) _loadTopics();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    if (!mounted) return;
    setState(() {
      _topics = const [];
      _topicId = '';
    });
    widget.onTopic(null);
    if (authenticated) {
      _loadConsent();
      if (widget.showTopic) _loadTopics();
    }
  }

  Future<void> _loadConsent() async {
    final settings = context.read<AccountSettingsRepository?>();
    if (settings == null) return;
    final scope = scopeRevision;
    setState(() => _gate = _Gate.loading);
    try {
      final status = await settings.consentStatus();
      if (currentScope(scope)) {
        setState(() => _gate = status == 'granted' ? _Gate.granted : _Gate.ask);
      }
    } catch (_) {
      if (currentScope(scope)) setState(() => _gate = _Gate.failed);
    }
  }

  Future<void> _loadTopics() async {
    final notebooks = context.read<ApiNotebooksRepository?>();
    final onboarding = context.read<OnboardingRepository?>();
    if (notebooks == null || onboarding == null) return;
    final scope = scopeRevision;
    try {
      final language = (await onboarding.loadProfile()).learningLanguageCode;
      if (language == null) return;
      final items = await notebooks.list(language);
      if (currentScope(scope)) setState(() => _topics = items);
    } catch (_) {
      // The topic is optional: without it the agent chooses.
    }
  }

  Future<void> _allow() async {
    final scope = scopeRevision;
    setState(() {
      _saving = true;
      _saveFailed = false;
    });
    try {
      await context.read<AccountSettingsRepository>().setConsent(true);
      if (currentScope(scope)) {
        setState(() {
          _gate = _Gate.granted;
          _saving = false;
        });
      }
    } catch (_) {
      if (currentScope(scope)) {
        setState(() {
          _saving = false;
          _saveFailed = true;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final live = widget.live;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!live && _gate == _Gate.failed)
          Column(
            key: const Key('consent-load-failed'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                s.t('Your voice settings could not be loaded.'),
                style: AppTypography.bodySmall.copyWith(color: theme.error),
              ),
              AppTextButton(
                label: s.t('Retry voice settings'),
                onPressed: _loadConsent,
              ),
            ],
          ),
        if (!live && _gate == _Gate.ask)
          AppCard(
            key: const Key('voice-consent-card'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  s.t(
                    'Voice conversations need your permission once. The agent processes your speech briefly, including sending audio to a speech service to score pronunciation, and does not store audio. You can switch this off any time in Profile.',
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                AppPrimaryButton(
                  key: const Key('allow-voice'),
                  label: s.t('Allow voice processing'),
                  isLoading: _saving,
                  onPressed: _saving ? null : _allow,
                ),
                if (_saveFailed)
                  Text(
                    s.t('That could not be saved. Please try again.'),
                    style: AppTypography.bodySmall.copyWith(color: theme.error),
                  ),
              ],
            ),
          ),
        if (widget.showTopic &&
            !live &&
            _gate == _Gate.granted &&
            _topics.isNotEmpty) ...[
          Text(s.t('Topic')),
          DropdownButton<String>(
            key: const Key('agent-topic'),
            isExpanded: true,
            value: _topicId,
            items: [
              DropdownMenuItem(value: '', child: Text(s.t('Chosen for you'))),
              for (final book in _topics)
                DropdownMenuItem(
                  value: book.id,
                  child: Text(book.name, overflow: TextOverflow.ellipsis),
                ),
            ],
            onChanged: (id) {
              setState(() => _topicId = id ?? '');
              widget.onTopic(_topicId.isEmpty ? null : _topicId);
            },
          ),
          const SizedBox(height: AppSpacing.md),
        ],
        widget.builder(context, _gate == _Gate.granted),
      ],
    );
  }
}
