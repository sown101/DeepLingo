import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/l10n/review_strings.dart';
import '../../onboarding/application/onboarding_bloc.dart';
import '../../onboarding/domain/language_selection.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../shared/learner_scope.dart';
import '../../words/domain/words.dart';
import '../data/account_settings_repository.dart';
import 'appearance_card.dart';
import 'transcripts_card.dart';

class ProfileSettings extends StatefulWidget {
  const ProfileSettings({required this.repository, super.key});
  final AccountSettingsRepository repository;
  @override
  State<ProfileSettings> createState() => _ProfileSettingsState();
}

class _ProfileSettingsState extends State<ProfileSettings>
    with LearnerScope<ProfileSettings> {
  LearnerLanguageProfile? _profile;
  List<SupportedLanguage>? _languages;
  String? _learning, _support;
  String _level = '';
  bool _levelEdited = false,
      _profileFailed = false,
      _saving = false,
      _saveFailed = false,
      _saved = false;
  AgentPrivacySettings? _agent;
  bool _agentFailed = false, _agentBusy = false, _changeFailed = false;
  bool _deleteOpen = false, _deleting = false, _deleteFailed = false;
  final _confirmation = TextEditingController();
  int _profileRead = 0, _agentRead = 0;
  ReviewStrings get s => ReviewStrings.of(context);
  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _loadProfile();
    _loadAgent();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    _profileRead++;
    _agentRead++;
    setState(() {
      _profile = null;
      _languages = null;
      _learning = null;
      _support = null;
      _level = '';
      _levelEdited = false;
      _agent = null;
      _confirmation.clear();
      _deleteOpen = false;
      _deleting = false;
      _deleteFailed = false;
      _profileFailed = false;
      _saving = false;
      _saveFailed = false;
      _saved = false;
      _agentFailed = false;
      _agentBusy = false;
      _changeFailed = false;
    });
    if (authenticated) {
      _loadProfile();
      _loadAgent();
    }
  }

  Future<void> _loadProfile() async {
    final scope = scopeRevision;
    final request = ++_profileRead;
    try {
      final onboarding = context.read<OnboardingRepository>();
      final profile = await onboarding.loadProfile();
      if (!currentScope(scope) || request != _profileRead) return;
      final languages = await onboarding.loadSupportedLanguages();
      if (!currentScope(scope) || request != _profileRead) return;
      setState(() {
        _profile = profile;
        _languages = languages.where((l) => l.isActive).toList();
        _learning = profile.learningLanguageCode;
        _support = profile.supportLanguageCode;
        _level = profile.declaredLevel ?? '';
        _levelEdited = false;
        _profileFailed = false;
      });
    } catch (_) {
      if (currentScope(scope) && request == _profileRead) {
        setState(() => _profileFailed = true);
      }
    }
  }

  Future<void> _loadAgent() async {
    final scope = scopeRevision;
    final request = ++_agentRead;
    try {
      final settings = await widget.repository.agentSettings();
      if (currentScope(scope) && request == _agentRead) {
        setState(() {
          _agent = settings;
          _agentFailed = false;
        });
      }
    } catch (_) {
      if (currentScope(scope) && request == _agentRead) {
        setState(() => _agentFailed = true);
      }
    }
  }

  Future<void> _saveProfile() async {
    if (_saving ||
        _learning == null ||
        _support == null ||
        _learning == _support) {
      return;
    }
    final scope = scopeRevision;
    final onboarding = context.read<OnboardingRepository>();
    final bloc = context.read<OnboardingBloc?>();
    final principal = widget.repository.api.session.principalId;
    setState(() {
      _saving = true;
      _saveFailed = false;
      _saved = false;
    });
    try {
      final profile = await onboarding.saveProfile(
        LanguageSelection(
          learningLanguageCode: _learning!,
          supportLanguageCode: _support!,
          declaredLevel:
              _levelEdited || _learning == _profile?.learningLanguageCode
              ? _level
              : null,
        ),
      );
      if (!currentScope(scope)) return;
      setState(() {
        _profile = profile;
        _learning = profile.learningLanguageCode;
        _support = profile.supportLanguageCode;
        _level = profile.declaredLevel ?? '';
        _levelEdited = false;
        _saved = true;
      });
      bloc?.add(OnboardingProfileUpdated(profile, principal));
    } catch (_) {
      if (currentScope(scope)) setState(() => _saveFailed = true);
    } finally {
      if (currentScope(scope)) setState(() => _saving = false);
    }
  }

  Future<void> _agentChange(Future<void> Function() action) async {
    if (_agentBusy) return;
    final scope = scopeRevision;
    setState(() {
      _agentBusy = true;
      _changeFailed = false;
    });
    try {
      await action();
    } catch (_) {
      if (currentScope(scope)) setState(() => _changeFailed = true);
    } finally {
      if (currentScope(scope)) {
        await _loadAgent();
        if (currentScope(scope)) setState(() => _agentBusy = false);
      }
    }
  }

  Future<void> _deleteAccount() async {
    if (_deleting || _confirmation.text != 'DELETE') return;
    final scope = scopeRevision;
    setState(() {
      _deleting = true;
      _deleteFailed = false;
    });
    try {
      await widget.repository.deleteAccount();
      if (currentScope(scope)) await widget.repository.api.session.invalidate();
    } catch (_) {
      if (currentScope(scope)) setState(() => _deleteFailed = true);
    } finally {
      if (currentScope(scope)) setState(() => _deleting = false);
    }
  }

  @override
  void dispose() {
    _confirmation.dispose();
    super.dispose();
  }

  String _signalLabel(String code) {
    final words = code.replaceAll('_', ' ');
    return words[0].toUpperCase() + words.substring(1);
  }

  @override
  Widget build(BuildContext context) {
    final agent = _agent;
    final languages = _languages ?? <SupportedLanguage>[];
    final currentLevels = declaredWordLevels[_learning] ?? <String>[];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          s.t('Learning settings'),
          style: Theme.of(context).textTheme.titleLarge,
        ),
        if (_profileFailed) ...[
          Text(s.t('Your profile settings could not be loaded.')),
          TextButton(
            key: const Key('retry-profile-settings'),
            onPressed: _loadProfile,
            child: Text(s.t('Retry profile settings')),
          ),
        ] else if (_profile == null || _languages == null)
          Text(s.t('Loading profile settings…')),
        if (_profile != null && _languages != null) ...[
          Text(s.t('Learning language')),
          DropdownButton<String>(
            key: const Key('profile-learning-language'),
            isExpanded: true,
            value: languages.any((l) => l.code == _learning) ? _learning : null,
            items: [
              for (final language in languages)
                DropdownMenuItem(
                  value: language.code,
                  child: Text(language.name),
                ),
            ],
            onChanged: _saving
                ? null
                : (value) => setState(() {
                    _learning = value;
                    _level = value == _profile!.learningLanguageCode
                        ? _profile!.declaredLevel ?? ''
                        : '';
                    _levelEdited = false;
                    _saved = false;
                  }),
          ),
          Text(s.t('Support language')),
          DropdownButton<String>(
            key: const Key('profile-support-language'),
            isExpanded: true,
            value: languages.any((l) => l.code == _support) ? _support : null,
            items: [
              for (final language in languages)
                DropdownMenuItem(
                  value: language.code,
                  child: Text(language.name),
                ),
            ],
            onChanged: _saving
                ? null
                : (value) => setState(() {
                    _support = value;
                    _saved = false;
                  }),
          ),
          Text(s.t('My level')),
          DropdownButton<String>(
            key: const Key('profile-declared-level'),
            isExpanded: true,
            value: currentLevels.contains(_level) ? _level : '',
            items: [
              DropdownMenuItem(value: '', child: Text(s.t('Not set'))),
              for (final level in currentLevels)
                DropdownMenuItem(value: level, child: Text(level)),
            ],
            onChanged: _saving
                ? null
                : (value) => setState(() {
                    _level = value ?? '';
                    _levelEdited = true;
                    _saved = false;
                  }),
          ),
          Text(
            s.t(
              'Your own estimate, not a test score. Used for word-level warnings and video coverage estimates.',
            ),
          ),
          if (_learning == _support)
            Text(s.t('Choose different learning and support languages.')),
          ElevatedButton(
            key: const Key('save-profile'),
            onPressed:
                _saving ||
                    _learning == null ||
                    _support == null ||
                    _learning == _support
                ? null
                : _saveProfile,
            child: Text(_saving ? s.t('Saving…') : s.t('Save profile')),
          ),
          if (_saveFailed)
            Text(s.t('Your profile could not be saved. Please try again.')),
          if (_saved) Text(s.t('Profile saved.')),
        ],
        const SizedBox(height: 24),
        const AppearanceCard(),
        const SizedBox(height: 24),
        Text(
          s.t('Voice and personalization'),
          style: Theme.of(context).textTheme.titleLarge,
        ),
        Text(
          s.t(
            'One setting for every conversation with the agent. It lets the agent process your speech briefly, including sending audio to a speech service to score pronunciation. Audio is not stored.',
          ),
        ),
        if (_agentFailed) ...[
          Text(s.t('Your agent settings could not be loaded.')),
          TextButton(
            key: const Key('retry-agent-settings'),
            onPressed: _loadAgent,
            child: Text(s.t('Retry agent settings')),
          ),
        ] else if (agent == null)
          Text(s.t('Loading agent settings…')),
        if (_changeFailed)
          Text(s.t('That change could not be saved. Please try again.')),
        if (agent != null) ...[
          Text(
            agent.consent == 'ask'
                ? s.t('You have not decided yet.')
                : agent.consent == 'granted'
                ? s.t('Voice processing is on.')
                : s.t('Voice processing is off.'),
            key: const Key('voice-consent'),
          ),
          if (agent.consent == 'granted')
            OutlinedButton(
              key: const Key('voice-revoke'),
              onPressed: _agentBusy
                  ? null
                  : () =>
                        _agentChange(() => widget.repository.setConsent(false)),
              child: Text(s.t('Turn off voice processing')),
            )
          else
            ElevatedButton(
              key: const Key('voice-allow'),
              onPressed: _agentBusy
                  ? null
                  : () =>
                        _agentChange(() => widget.repository.setConsent(true)),
              child: Text(
                agent.consent == 'ask'
                    ? s.t('Allow voice processing')
                    : s.t('Turn on voice processing'),
              ),
            ),
          if (agent.consent == 'ask')
            TextButton(
              key: const Key('voice-not-now'),
              onPressed: _agentBusy
                  ? null
                  : () =>
                        _agentChange(() => widget.repository.setConsent(false)),
              child: Text(s.t('Not now')),
            ),
          Text(
            s.t('What Tata knows about you'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          if (agent.signals.isEmpty)
            Text(s.t('The agent has not noted anything about you yet.')),
          for (final signal in agent.signals)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      '${s.t(switch (signal.kind) {
                        "topic" => "Interest",
                        "goal" => "Goal",
                        "error_type" => "Often mixed up",
                        "pace" => "Speaking pace",
                        _ => "Turn length",
                      })} · ${signal.language}',
                    ),
                    Text(s.t(_signalLabel(signal.code))),
                    TextButton(
                      key: Key('delete-signal-${signal.id}'),
                      onPressed: _agentBusy
                          ? null
                          : () => _agentChange(
                              () => widget.repository.deleteSignal(signal.id),
                            ),
                      child: Text(
                        s.t('Delete signal: {name}', {
                          'name': s.t(_signalLabel(signal.code)),
                        }),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          if (agent.signals.isNotEmpty)
            TextButton(
              key: const Key('delete-all-signals'),
              onPressed: _agentBusy
                  ? null
                  : () => _agentChange(
                      () => widget.repository.deleteSignal(null),
                    ),
              child: Text(s.t('Delete everything the agent knows')),
            ),
        ],
        const SizedBox(height: 16),
        TranscriptsCard(
          repository: widget.repository,
          voiceStatus: agent?.consent,
        ),
        const SizedBox(height: 24),
        Text(
          s.t('Delete my account'),
          style: Theme.of(context).textTheme.titleLarge,
        ),
        if (!_deleteOpen) ...[
          Text(
            s.t(
              'Deletes your account and everything that belongs to it: your words, notebooks, progress and what the agent knows about you. This cannot be undone. Videos shared by everyone stay.',
            ),
          ),
          TextButton(
            key: const Key('delete-account-open'),
            onPressed: () => setState(() => _deleteOpen = true),
            child: Text(s.t('Delete my account')),
          ),
        ] else ...[
          TextField(
            key: const Key('delete-account-confirmation'),
            controller: _confirmation,
            enabled: !_deleting,
            autocorrect: false,
            enableSuggestions: false,
            onChanged: (_) => setState(() {}),
            decoration: InputDecoration(
              labelText: s.t('Type {word} to confirm', {'word': 'DELETE'}),
            ),
          ),
          ElevatedButton(
            key: const Key('delete-account-submit'),
            onPressed: _deleting || _confirmation.text != 'DELETE'
                ? null
                : _deleteAccount,
            child: Text(s.t('Delete my account and data')),
          ),
          TextButton(
            onPressed: _deleting
                ? null
                : () => setState(() {
                    _deleteOpen = false;
                    _confirmation.clear();
                    _deleteFailed = false;
                  }),
            child: Text(s.t('Cancel')),
          ),
          if (_deleteFailed)
            Text(
              s.t(
                'Your account could not be deleted. Nothing was removed. Please try again.',
              ),
            ),
        ],
      ],
    );
  }
}
