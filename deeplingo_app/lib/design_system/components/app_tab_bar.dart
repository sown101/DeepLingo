import 'dart:ui' show ImageFilter;

import 'package:flutter/material.dart';

import 'app_icon.dart';
import '../theme/app_theme_extension.dart';

/// One destination in [AppTabBar].
class AppTabItem {
  const AppTabItem({
    required this.icon,
    required this.selectedIcon,
    required this.label,
  });

  final IconData icon;
  final IconData selectedIcon;
  final String label;
}

class AppTabBar extends StatelessWidget {
  const AppTabBar({
    required this.items,
    required this.selectedIndex,
    required this.onSelected,
    this.collapsed = false,
    super.key,
  });

  final List<AppTabItem> items;
  final int selectedIndex;
  final ValueChanged<int> onSelected;
  final bool collapsed;

  static const double height = 64;

  Widget _tab(BuildContext context, int index) {
    final item = items[index];
    final selected = index == selectedIndex;
    final theme = context.appTheme;
    void tap() => onSelected(index);
    return Semantics(
      button: true,
      selected: selected,
      label: item.label,
      onTap: tap,
      excludeSemantics: true,
      child: Tooltip(
        message: item.label,
        excludeFromSemantics: true,
        child: Material(
          color: selected ? theme.primaryContainer : Colors.transparent,
          borderRadius: BorderRadius.circular(26),
          child: InkWell(
            onTap: tap,
            borderRadius: BorderRadius.circular(26),
            child: Center(
              child: AppIcon(
                selected ? item.selectedIcon : item.icon,
                size: 24,
                color: selected ? theme.primary : theme.textPrimary,
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => NavigationGlass(
    child: SizedBox(
      height: collapsed ? 56 : height,
      width: collapsed ? 64 : double.infinity,
      child: Padding(
        padding: EdgeInsets.all(collapsed ? 4 : 6),
        child: collapsed
            ? _tab(context, selectedIndex)
            : Row(
                children: [
                  for (var i = 0; i < items.length; i++)
                    Expanded(child: _tab(context, i)),
                ],
              ),
      ),
    ),
  );
}

/// Surface shared by the two phone navigation capsules.
class NavigationGlass extends StatelessWidget {
  const NavigationGlass({required this.child, this.tinted = false, super.key});
  final Widget child;
  final bool tinted;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final radius = BorderRadius.circular(32);
    final fill = tinted
        ? Color.lerp(theme.surface, theme.primaryContainer, .65)!
        : theme.surface;
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: radius,
        boxShadow: const [
          BoxShadow(
            color: Color(0x30000000),
            blurRadius: 20,
            offset: Offset(0, 6),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: radius,
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
          child: DecoratedBox(
            decoration: BoxDecoration(
              borderRadius: radius,
              border: Border.all(color: theme.border),
              color: fill.withValues(alpha: .87),
            ),
            child: child,
          ),
        ),
      ),
    );
  }
}

EdgeInsetsGeometry tabBarScrollPadding(
  BuildContext context,
  EdgeInsetsGeometry base,
) => base.add(EdgeInsets.only(bottom: MediaQuery.paddingOf(context).bottom));
