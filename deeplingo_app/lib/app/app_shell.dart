import 'package:flutter/material.dart';

import 'package:go_router/go_router.dart';

import '../design_system/theme/app_theme_extension.dart';
import '../core/l10n/review_strings.dart';
import '../design_system/components/app_tab_bar.dart';
import '../features/companion/domain/companion_models.dart';
import '../features/companion/presentation/agent_dock.dart';
import 'router.dart';

/// Production Application Shell for DeepLingo Frontend V2.
class AppShell extends StatelessWidget {
  const AppShell({required this.navigationShell, super.key});
  final StatefulNavigationShell navigationShell;

  void _onItemTapped(BuildContext context, int index) {
    if (index == 2) {
      context.push(AppRoutes.agentPath(CompanionEntry.home, voice: true));
      return;
    }
    final branch = index == 3 ? 2 : index;
    navigationShell.goBranch(
      branch,
      initialLocation: branch == navigationShell.currentIndex,
    );
  }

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
          if (ModalRoute.isCurrentOf(context) != false)
            AgentDock(path: GoRouterState.of(context).uri.path),
        ],
      ),
      bottomNavigationBar: AppTabBar(
        selectedIndex: switch (navigationShell.currentIndex) {
          0 => 0,
          2 => 3,
          _ => 1,
        },
        onSelected: (index) => _onItemTapped(context, index),
        items: [
          AppTabItem(
            icon: Icons.home_outlined,
            selectedIcon: Icons.home_rounded,
            label: s.t('Home'),
          ),
          AppTabItem(
            icon: Icons.book_outlined,
            selectedIcon: Icons.book_rounded,
            label: s.t('Notebook'),
          ),
          AppTabItem(
            icon: Icons.mic_none_rounded,
            selectedIcon: Icons.mic_rounded,
            label: s.t('Tata'),
          ),
          AppTabItem(
            icon: Icons.bar_chart_outlined,
            selectedIcon: Icons.bar_chart_rounded,
            label: s.t('Progress'),
          ),
        ],
      ),
    );
  }
}
