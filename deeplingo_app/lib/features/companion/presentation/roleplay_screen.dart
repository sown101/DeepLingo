import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/api/api_client.dart';
import '../../../core/l10n/review_strings.dart';
import '../../shared/learner_scope.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../words/data/api_notebooks_repository.dart';
import '../../words/domain/notebooks.dart';
import '../domain/agent_context.dart';
import '../domain/companion_models.dart';
import '../domain/roleplay.dart';
import 'context_conversation.dart';

class RoleplayScreen extends StatefulWidget {
  const RoleplayScreen({super.key});
  @override
  State<RoleplayScreen> createState() => _RoleplayScreenState();
}

class _RoleplayScreenState extends State<RoleplayScreen>
    with LearnerScope<RoleplayScreen> {
  List<RoleplayScenario>? _scenarios;
  String? _id, _topicId;
  List<NotebookSummary> _topics = [];
  bool _swapped = false, _started = false, _failed = false;
  int _generation = 0;
  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _load();
    _loadTopics();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    _generation++;
    setState(() {
      _scenarios = null;
      _id = null;
      _topicId = null;
      _topics = [];
      _started = false;
      _swapped = false;
      _failed = false;
    });
    if (authenticated) {
      _load();
      _loadTopics();
    }
  }

  Future<void> _loadTopics() async {
    final scope = scopeRevision;
    final profile = context.read<OnboardingRepository?>();
    final repo = context.read<ApiNotebooksRepository?>();
    if (profile == null || repo == null) return;
    try {
      final language = (await profile.loadProfile()).learningLanguageCode;
      if (language == null || !currentScope(scope)) return;
      final topics = await repo.list(language);
      if (currentScope(scope)) setState(() => _topics = topics);
    } catch (_) {
      // A notebook is optional; the server can select the words itself.
    }
  }

  Future<void> _load() async {
    final generation = ++_generation, scope = scopeRevision;
    setState(() => _failed = false);
    try {
      final raw = await context.read<ApiClient>().get(
        '/learner/me/companion/scenarios',
      );
      final values = RoleplayScenario.parse(raw);
      if (values.isEmpty) throw const FormatException("No scenarios available");
      if (!currentScope(scope) || generation != _generation) return;
      setState(() {
        _scenarios = values;
        _id = values.firstOrNull?.id;
      });
    } catch (_) {
      if (currentScope(scope) && generation == _generation) {
        setState(() => _failed = true);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final scenario = _scenarios?.where((v) => v.id == _id).firstOrNull;
    final role = _swapped ? 1 : 0;
    return Scaffold(
      appBar: AppBar(title: Text(s.t('Roleplay'))),
      body: SafeArea(
        child: _started && scenario != null
            ? ContextConversation(
                key: ValueKey('$scopeRevision/$_id/$_swapped'),
                entry: CompanionEntry.home,
                context: AgentContext(
                  scenarioId: scenario.id,
                  swapRoles: _swapped,
                  topicId: _topicId,
                ),
              )
            : ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  if (_failed) ...[
                    Text(s.t('Situations could not be loaded.')),
                    TextButton(onPressed: _load, child: Text(s.t('Retry'))),
                  ] else if (_scenarios == null)
                    Text(s.t('Loading situations…')),
                  if (_scenarios != null)
                    DropdownButtonFormField<String>(
                      key: const Key('roleplay-situation'),
                      initialValue: _id,
                      isExpanded: true,
                      decoration: InputDecoration(labelText: s.t('Situation')),
                      items: [
                        for (final scene in _scenarios!)
                          DropdownMenuItem(
                            value: scene.id,
                            child: Text(
                              scene.title,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (id) => setState(() {
                        _id = id;
                        _swapped = false;
                      }),
                    ),
                  if (_topics.isNotEmpty)
                    DropdownButtonFormField<String>(
                      key: const Key('roleplay-topic'),
                      initialValue: _topicId ?? '',
                      isExpanded: true,
                      decoration: InputDecoration(labelText: s.t('Topic')),
                      items: [
                        DropdownMenuItem(
                          value: '',
                          child: Text(s.t('Chosen for you')),
                        ),
                        for (final topic in _topics)
                          DropdownMenuItem(
                            value: topic.id,
                            child: Text(
                              topic.name,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (id) =>
                          setState(() => _topicId = id == '' ? null : id),
                    ),
                  if (scenario != null) ...[
                    const SizedBox(height: 12),
                    Text(scenario.context),
                    DropdownButtonFormField<int>(
                      key: ValueKey('roleplay-role/$_id/$_swapped'),
                      initialValue: role,
                      isExpanded: true,
                      decoration: InputDecoration(labelText: s.t('Your role')),
                      items: [
                        for (var i = 0; i < 2; i++)
                          DropdownMenuItem(
                            value: i,
                            child: Text(
                              scenario.roles[i],
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (index) =>
                          setState(() => _swapped = index == 1),
                    ),
                    const SizedBox(height: 12),
                    Text('${s.t("Tata's role")}: ${scenario.roles[1 - role]}'),
                    Text('${s.t('Your goal')}: ${scenario.goals[role]}'),
                  ],
                  const SizedBox(height: 16),
                  ElevatedButton(
                    key: const Key('roleplay-continue'),
                    onPressed: scenario == null
                        ? null
                        : () => setState(() => _started = true),
                    child: Text(s.t('Continue')),
                  ),
                ],
              ),
      ),
    );
  }
}
