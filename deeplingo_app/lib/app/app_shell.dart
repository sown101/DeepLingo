import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show ScrollDirection;

import 'package:go_router/go_router.dart';

import '../design_system/theme/app_theme_extension.dart';
import '../core/l10n/review_strings.dart';
import '../design_system/components/app_tab_bar.dart';
import '../features/companion/domain/companion_models.dart';
import '../features/companion/presentation/agent_dock.dart';
import 'router.dart';

/// Production Application Shell for DeepLingo Frontend V2.
class AppShell extends StatefulWidget {
  const AppShell({required this.navigationShell, super.key});
  final StatefulNavigationShell navigationShell;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  String? _dockPath;
  String? _collapsedPath;
  String? _path;

  StatefulNavigationShell get navigationShell => widget.navigationShell;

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

    final path = GoRouterState.of(context).uri.path;
    if (_path != path) {
      _path = path;
      _dockPath = null;
      _collapsedPath = null;
    }
    final compact = _collapsedPath == path;
    final isCurrent = ModalRoute.isCurrentOf(context) != false;
    final dock = AgentDock(
      compact: compact,
      onOpen: () => setState(() => _dockPath = path),
    );
    final tabs = AppTabBar(
      collapsed: compact,
      selectedIndex: switch (navigationShell.currentIndex) {
        0 => 0,
        2 => 3,
        _ => 1,
      },
      onSelected: (index) {
        if (compact) {
          setState(() => _collapsedPath = null);
        } else {
          _onItemTapped(context, index);
        }
      },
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
    );

    return Scaffold(
      backgroundColor: theme.bg,
      body: NotificationListener<UserScrollNotification>(
        onNotification: (notification) {
          if (notification.depth != 0 ||
              notification.metrics.axis != Axis.vertical ||
              notification.direction == ScrollDirection.idle) {
            return false;
          }
          final next = notification.direction == ScrollDirection.reverse;
          if (next != compact) {
            setState(() => _collapsedPath = next ? path : null);
          }
          return false;
        },
        child: LayoutBuilder(
          builder: (context, bounds) => Stack(
            children: [
              navigationShell,
              if (isCurrent && _dockPath == path)
                Align(
                  alignment: Alignment.bottomCenter,
                  child: AgentDockPanel(
                    entry: agentEntryFor(path),
                    height: bounds.maxHeight * .62,
                    onClose: () => setState(() => _dockPath = null),
                  ),
                ),
            ],
          ),
        ),
      ),
      bottomNavigationBar: SafeArea(
        top: false,
        minimum: const EdgeInsets.fromLTRB(8, 4, 8, 8),
        child: compact
            ? Row(
                children: [
                  tabs,
                  const SizedBox(width: 8),
                  Expanded(child: dock),
                ],
              )
            : Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (isCurrent) dock,
                  if (isCurrent) const SizedBox(height: 6),
                  tabs,
                ],
              ),
      ),
    );
  }
}
