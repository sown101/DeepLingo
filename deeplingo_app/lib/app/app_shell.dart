import 'package:flutter/material.dart';

import 'package:go_router/go_router.dart';

import '../design_system/theme/app_theme_extension.dart';
import '../core/l10n/review_strings.dart';
import '../design_system/components/app_buttons.dart';
import '../design_system/components/app_tab_bar.dart';
import '../features/companion/presentation/agent_dock.dart';

/// Production Application Shell for DeepLingo Frontend V2.
class AppShell extends StatelessWidget {
  const AppShell({required this.navigationShell, super.key});
  final StatefulNavigationShell navigationShell;

  /// Branch order matches the destinations below.
  void _onItemTapped(int index) => navigationShell.goBranch(
    index,
    // Tapping the active tab returns that tab to its root screen.
    initialLocation: index == navigationShell.currentIndex,
  );

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);

    return Scaffold(
      backgroundColor: theme.bg,
      // The bar area is transparent; content scrolls behind the capsule.
      extendBody: true,
      body: Stack(
        children: [
          navigationShell,
          AgentDock(path: GoRouterState.of(context).uri.path),
        ],
      ),
      bottomNavigationBar: AppTabBar(
        selectedIndex: navigationShell.currentIndex,
        onSelected: _onItemTapped,
        items: [
          AppTabItem(
            icon: Icons.home_outlined,
            selectedIcon: Icons.home_rounded,
            label: s.t('Home'),
          ),
          AppTabItem(
            icon: Icons.auto_stories_outlined,
            selectedIcon: Icons.auto_stories_rounded,
            label: s.t('Review'),
          ),
          AppTabItem(
            icon: Icons.local_library_outlined,
            selectedIcon: Icons.local_library_rounded,
            label: s.t('Library'),
          ),
          AppTabItem(
            icon: Icons.insights_outlined,
            selectedIcon: Icons.insights_rounded,
            label: s.t('Progress'),
          ),
          AppTabItem(
            icon: Icons.person_outline_rounded,
            selectedIcon: Icons.person_rounded,
            label: s.t('Profile'),
          ),
        ],
      ),
    );
  }
}

class StructuralPage extends StatelessWidget {
  const StructuralPage(
    this.label, {
    this.actionLabel,
    this.onAction,
    super.key,
  });
  final String label;
  final String? actionLabel;
  final VoidCallback? onAction;
  @override
  Widget build(BuildContext context) => Center(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label),
        if (actionLabel != null && onAction != null) ...[
          const SizedBox(height: 16),
          AppSecondaryButton(
            label: actionLabel!,
            onPressed: onAction,
            fullWidth: false,
          ),
        ],
      ],
    ),
  );
}
