import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../domain/companion_models.dart';
import 'companion_screen.dart';

final _videoPath = RegExp(
  r'^/library/videos/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:/|$)',
  caseSensitive: false,
);

/// What the agent is asked about on this screen: the video being looked at,
/// Review, or Home (everything else).
({CompanionEntry entry, String? libraryItemId}) agentEntryFor(String path) {
  final video = _videoPath.firstMatch(path)?[1];
  if (video != null) return (entry: CompanionEntry.video, libraryItemId: video);
  return (
    entry: path.startsWith(AppRoutes.review)
        ? CompanionEntry.review
        : CompanionEntry.home,
    libraryItemId: null,
  );
}

/// The agent button on every main screen. It opens a small conversation panel
/// over the lower part of the screen; the full conversation is one tap away.
class AgentDock extends StatefulWidget {
  const AgentDock({required this.path, super.key});

  /// The current location, which decides what the agent talks about.
  final String path;

  @override
  State<AgentDock> createState() => _AgentDockState();
}

class _AgentDockState extends State<AgentDock> {
  bool _open = false;

  @override
  void didUpdateWidget(AgentDock old) {
    super.didUpdateWidget(old);
    // A conversation belongs to the screen it was opened on.
    if (old.path != widget.path) _open = false;
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final target = agentEntryFor(widget.path);
    return LayoutBuilder(
      builder: (context, box) => Align(
        alignment: Alignment.bottomRight,
        child: Padding(
          // Clear of the tab bar that floats at the bottom.
          padding: const EdgeInsets.only(bottom: 96),
          child: _open
              ? _Panel(
                  // A new screen or video is a new conversation.
                  key: ValueKey('${target.entry.name}/${target.libraryItemId}'),
                  entry: target,
                  height: box.maxHeight * 0.5,
                  onClose: () => setState(() => _open = false),
                )
              : Padding(
                  padding: const EdgeInsets.only(right: AppSpacing.base),
                  child: FloatingActionButton.small(
                    key: const Key('agent-launcher'),
                    tooltip: s.t('Open agent'),
                    onPressed: () => setState(() => _open = true),
                    child: const Icon(Icons.record_voice_over_rounded),
                  ),
                ),
        ),
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  const _Panel({
    required this.entry,
    required this.height,
    required this.onClose,
    super.key,
  });
  final ({CompanionEntry entry, String? libraryItemId}) entry;
  final double height;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
      child: Material(
        key: const Key('agent-panel'),
        elevation: 8,
        color: theme.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(color: theme.border),
        ),
        clipBehavior: Clip.antiAlias,
        child: SizedBox(
          height: height,
          width: double.infinity,
          child: Semantics(
            container: true,
            label: s.t('Agent conversation'),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpacing.sm,
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: AppTextButton(
                            key: const Key('agent-open-full'),
                            label: s.t('Open full conversation'),
                            onPressed: () {
                              onClose();
                              context.push(
                                AppRoutes.agentPath(
                                  entry.entry,
                                  libraryItemId: entry.libraryItemId,
                                ),
                              );
                            },
                          ),
                        ),
                      ),
                      IconButton(
                        key: const Key('agent-close'),
                        tooltip: s.t('Close agent'),
                        icon: const AppIcon(Icons.close_rounded),
                        onPressed: onClose,
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: CompanionScreen(
                    entry: entry.entry,
                    libraryItemId: entry.libraryItemId,
                    scaffold: false,
                    autoStart: false,
                    compact: true,
                    onLeave: onClose,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
