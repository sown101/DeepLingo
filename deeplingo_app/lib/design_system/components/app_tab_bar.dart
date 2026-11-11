import 'package:flutter/material.dart';

import 'app_icon.dart';
import '../theme/app_theme_extension.dart';
import '../tokens/app_motion.dart';
import '../tokens/app_typography.dart';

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

/// Floating capsule tab bar (Apple-style, solid surface, no glass).
///
/// A pill slides behind the selected item. Selection is owned by the caller
/// (the router shell); this widget only presents it.
class AppTabBar extends StatelessWidget {
  const AppTabBar({
    required this.items,
    required this.selectedIndex,
    required this.onSelected,
    super.key,
  });

  final List<AppTabItem> items;
  final int selectedIndex;
  final ValueChanged<int> onSelected;

  static const double height = 64;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final duration = reduceMotion ? Duration.zero : AppMotion.slow;
    final count = items.length;
    final alignX = count <= 1 ? 0.0 : -1 + 2 * selectedIndex / (count - 1);

    // Labels stay legible but bounded so the capsule never overflows at large
    // accessibility text sizes; the page content still scales fully.
    return MediaQuery.withClampedTextScaling(
      maxScaleFactor: 1.3,
      child: SafeArea(
        top: false,
        minimum: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 6, 16, 0),
          child: Container(
            height: height,
            padding: const EdgeInsets.all(6),
            decoration: BoxDecoration(
              color: theme.surface,
              borderRadius: BorderRadius.circular(height / 2),
              border: Border.all(color: theme.border),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x2416221E),
                  blurRadius: 30,
                  offset: Offset(0, 10),
                ),
                BoxShadow(
                  color: Color(0x0F16221E),
                  blurRadius: 2,
                  offset: Offset(0, 1),
                ),
              ],
            ),
            child: Stack(
              children: [
                AnimatedAlign(
                  duration: duration,
                  curve: AppMotion.bounceSubtle,
                  alignment: Alignment(alignX, 0),
                  child: FractionallySizedBox(
                    widthFactor: 1 / count,
                    heightFactor: 1,
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: theme.primaryContainer,
                        borderRadius: BorderRadius.circular(26),
                      ),
                    ),
                  ),
                ),
                Row(
                  children: [
                    for (var i = 0; i < count; i++)
                      Expanded(
                        child: _TabButton(
                          item: items[i],
                          selected: i == selectedIndex,
                          duration: duration,
                          onTap: () => onSelected(i),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _TabButton extends StatelessWidget {
  const _TabButton({
    required this.item,
    required this.selected,
    required this.duration,
    required this.onTap,
  });

  final AppTabItem item;
  final bool selected;
  final Duration duration;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final color = selected ? theme.onPrimaryContainer : theme.textSecondary;

    return Semantics(
      button: true,
      selected: selected,
      label: item.label,
      excludeSemantics: true,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(26),
        splashColor: Colors.transparent,
        highlightColor: theme.primaryContainer.withAlpha(90),
        child: FittedBox(
          fit: BoxFit.scaleDown,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              AnimatedScale(
                scale: selected && duration != Duration.zero ? 1.08 : 1,
                duration: duration,
                curve: AppMotion.bounceSubtle,
                child: AppIcon(
                  selected ? item.selectedIcon : item.icon,
                  color: color,
                  size: 20,
                ),
              ),
              const SizedBox(height: 2),
              AnimatedDefaultTextStyle(
                duration: duration,
                style: AppTypography.labelSmall.copyWith(
                  color: color,
                  fontWeight: FontWeight.w600,
                  fontSize: 11,
                ),
                child: Text(
                  item.label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Scroll padding for screens under the floating [AppTabBar]: content can pass
/// behind the transparent bar area while the last item still scrolls clear.
EdgeInsetsGeometry tabBarScrollPadding(
  BuildContext context,
  EdgeInsetsGeometry base,
) => base.add(EdgeInsets.only(bottom: MediaQuery.paddingOf(context).bottom));
