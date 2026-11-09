import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/api/api_client.dart';
import '../../../core/l10n/review_strings.dart';
import '../../shared/learner_scope.dart';
import '../data/api_companion_repository.dart';
import '../domain/agent_context.dart';
import '../domain/companion_models.dart';
import '../domain/companion_repository.dart';
import 'agent_preflight.dart';
import 'companion_screen.dart';
import 'realtime_screen.dart';

/// Both voice transports use the same server selectors; switching disposes the previous session.
class ContextConversation extends StatefulWidget {
  const ContextConversation({
    required this.entry,
    required this.context,
    this.libraryItemId,
    super.key,
  });
  final CompanionEntry entry;
  final AgentContext context;
  final String? libraryItemId;
  @override
  State<ContextConversation> createState() => _ContextConversationState();
}

class _ContextConversationState extends State<ContextConversation>
    with LearnerScope<ContextConversation> {
  bool _live = true, _valid = true, _recordedStarted = false;
  @override
  void initState() {
    super.initState();
    initLearnerScope();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    setState(() => _valid = false);
  }

  @override
  Widget build(BuildContext context) {
    if (!_valid) return const SizedBox.shrink();
    final s = ReviewStrings.of(context);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: SegmentedButton<bool>(
            segments: [
              ButtonSegment(value: true, label: Text(s.t('Live voice'))),
              ButtonSegment(value: false, label: Text(s.t('Conversation'))),
            ],
            selected: {_live},
            onSelectionChanged: (value) => setState(() {
              _live = value.first;
              _recordedStarted = false;
            }),
          ),
        ),
        Expanded(
          child: _live
              ? RealtimeScreen(
                  key: const ValueKey('context-live'),
                  entry: widget.entry,
                  libraryItemId: widget.libraryItemId,
                  context: widget.context,
                  scaffold: false,
                )
              : RepositoryProvider<CompanionRepository>(
                  key: const ValueKey('context-recorded'),
                  create: (_) => ApiCompanionRepository(
                    context.read<ApiClient>(),
                    context: widget.context,
                  ),
                  child: Column(
                    children: [
                      if (!_recordedStarted)
                        Expanded(
                          child: SingleChildScrollView(
                            child: AgentPreflight(
                              live: false,
                              showTopic: false,
                              onTopic: (_) {},
                              builder: (_, granted) => ElevatedButton(
                                onPressed: granted
                                    ? () => setState(
                                        () => _recordedStarted = true,
                                      )
                                    : null,
                                child: Text(s.t('Start talking')),
                              ),
                            ),
                          ),
                        ),
                      if (_recordedStarted)
                        Expanded(
                          child: CompanionScreen(
                            entry: widget.entry,
                            libraryItemId: widget.libraryItemId,
                            scaffold: false,
                            autoStart: true,
                            compact: true,
                          ),
                        ),
                    ],
                  ),
                ),
        ),
      ],
    );
  }
}
