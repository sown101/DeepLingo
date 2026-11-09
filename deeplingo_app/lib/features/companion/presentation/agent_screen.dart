import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../domain/companion_models.dart';
import 'companion_screen.dart';
import 'realtime_screen.dart';

enum AgentMode { conversation, voice }

/// The one place to talk with the agent: a turn-based conversation or live voice.
/// Other screens reach it through the agent button (the dock) or a link.
class AgentScreen extends StatelessWidget {
  const AgentScreen({
    required this.mode,
    required this.entry,
    this.libraryItemId,
    super.key,
  });

  final AgentMode mode;
  final CompanionEntry entry;
  final String? libraryItemId;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    String path(AgentMode next) => AppRoutes.agentPath(
      entry,
      libraryItemId: libraryItemId,
      voice: next == AgentMode.voice,
    );
    return Scaffold(
      appBar: AppBar(title: Text(s.t('Agent'))),
      body: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(
                AppSpacing.lg,
                AppSpacing.sm,
                AppSpacing.lg,
                0,
              ),
              child: Semantics(
                label: s.t('Agent modes'),
                child: SegmentedButton<AgentMode>(
                  key: const Key('agent-modes'),
                  showSelectedIcon: false,
                  segments: [
                    ButtonSegment(
                      value: AgentMode.conversation,
                      label: Text(s.t('Conversation')),
                    ),
                    ButtonSegment(
                      value: AgentMode.voice,
                      label: Text(s.t('Live voice')),
                    ),
                  ],
                  selected: {mode},
                  onSelectionChanged: (next) => context.go(path(next.first)),
                ),
              ),
            ),
            // A new mode or entry is a new conversation, so the host is keyed by both.
            Expanded(
              child: switch (mode) {
                AgentMode.voice => RealtimeScreen(
                  key: ValueKey('voice/${entry.name}/$libraryItemId'),
                  entry: entry,
                  libraryItemId: libraryItemId,
                  scaffold: false,
                ),
                AgentMode.conversation => CompanionScreen(
                  key: ValueKey('conversation/${entry.name}/$libraryItemId'),
                  entry: entry,
                  libraryItemId: libraryItemId,
                  scaffold: false,
                  // One scrolling list, so large text never pushes the controls away.
                  compact: true,
                ),
              },
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
              child: Wrap(
                alignment: WrapAlignment.center,
                children: [
                  AppTextButton(
                    key: const Key('agent-roleplay'),
                    label: s.t('Roleplay'),
                    onPressed: () =>
                        context.push('${AppRoutes.agent}?practice=roleplay'),
                  ),
                  AppTextButton(
                    key: const Key('agent-jam'),
                    label: s.t('Speak for one minute'),
                    onPressed: () => context.push(AppRoutes.speakingJam),
                  ),
                  AppTextButton(
                    key: const Key('agent-knows'),
                    label: s.t('What the agent knows about you'),
                    onPressed: () => context.go(AppRoutes.profile),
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
