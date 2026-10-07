import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../design_system/theme/app_theme_extension.dart';
import '../design_system/components/app_buttons.dart';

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

    return Scaffold(
      backgroundColor: theme.bg,
      body: navigationShell,
      bottomNavigationBar: DecoratedBox(
        decoration: BoxDecoration(
          border: Border(
            top: BorderSide(
              color: theme.border,
              width: 1.0,
            ),
          ),
        ),
        child: NavigationBar(
          selectedIndex: navigationShell.currentIndex,
          onDestinationSelected: _onItemTapped,
          destinations: const [
            NavigationDestination(
              icon: Icon(Icons.home_outlined),
              selectedIcon: Icon(Icons.home_rounded),
              label: 'Home',
            ),
            NavigationDestination(
              icon: Icon(Icons.auto_stories_outlined),
              selectedIcon: Icon(Icons.auto_stories_rounded),
              label: 'Review',
            ),
            NavigationDestination(
              icon: Icon(Icons.local_library_outlined),
              selectedIcon: Icon(Icons.local_library_rounded),
              label: 'Library',
            ),
            NavigationDestination(
              icon: Icon(Icons.insights_outlined),
              selectedIcon: Icon(Icons.insights_rounded),
              label: 'Progress',
            ),
            NavigationDestination(
              icon: Icon(Icons.person_outline_rounded),
              selectedIcon: Icon(Icons.person_rounded),
              label: 'Profile',
            ),
          ],
        ),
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
