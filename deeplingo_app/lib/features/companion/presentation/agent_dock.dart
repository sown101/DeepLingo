import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../../design_system/tokens/app_typography.dart';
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

class AgentDock extends StatelessWidget {
  const AgentDock({required this.onOpen, required this.compact, super.key});

  final VoidCallback onOpen;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    return NavigationGlass(
      tinted: true,
      child: SizedBox(
        height: compact ? 56 : 54,
        child: Material(
          color: Colors.transparent,
          child: InkWell(
            borderRadius: BorderRadius.circular(32),
            onTap: onOpen,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(
                children: [
                  const AppMascot(size: 40),
                  const SizedBox(width: 8),
                  Expanded(
                    child: MediaQuery.withClampedTextScaling(
                      maxScaleFactor: 1.3,
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            s.t('Talk with Tata'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: AppTypography.labelLarge,
                          ),
                          if (!compact)
                            Text(
                              s.t('Tap to talk with your agent'),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: AppTypography.bodySmall.copyWith(
                                color: theme.textSecondary,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  IconButton(
                    key: const Key('agent-launcher'),
                    tooltip: s.t('Open agent'),
                    onPressed: onOpen,
                    icon: DecoratedBox(
                      decoration: BoxDecoration(
                        color: theme.primary,
                        shape: BoxShape.circle,
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(8),
                        child: AppIcon(
                          Icons.keyboard_arrow_up_rounded,
                          size: 20,
                          color: theme.onPrimary,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class AgentDockPanel extends StatelessWidget {
  const AgentDockPanel({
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
