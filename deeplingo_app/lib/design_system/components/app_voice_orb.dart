import 'package:flutter/material.dart';

import '../theme/app_theme_extension.dart';
import '../tokens/app_motion.dart';

/// Visual state of [AppVoiceOrb].
enum AppVoiceOrbState { idle, listening, thinking }

/// Abstract voice indicator (no character) for conversation screens.
///
/// Uses one-shot implicit animations only, so it settles between state
/// changes and never runs an endless ticker.
class AppVoiceOrb extends StatelessWidget {
  const AppVoiceOrb({required this.state, this.size = 96, super.key});

  final AppVoiceOrbState state;
  final double size;

  static const _bars = [0.45, 0.8, 1.0, 0.7, 0.4];

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    final duration = reduceMotion ? Duration.zero : AppMotion.slow;
    final color = switch (state) {
      AppVoiceOrbState.idle => theme.primary,
      AppVoiceOrbState.listening => theme.error,
      AppVoiceOrbState.thinking => theme.warning,
    };
    final active = state != AppVoiceOrbState.idle;

    return ExcludeSemantics(
      child: SizedBox.square(
        dimension: size * 1.3,
        child: Stack(
          alignment: Alignment.center,
          children: [
            AnimatedContainer(
              duration: duration,
              curve: AppMotion.decelerate,
              width: active ? size * 1.3 : size,
              height: active ? size * 1.3 : size,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: color.withAlpha(active ? 40 : 0),
              ),
            ),
            AnimatedScale(
              scale: active ? 1.06 : 1,
              duration: duration,
              curve: AppMotion.bounceSubtle,
              child: Container(
                width: size,
                height: size,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: theme.surface,
                  border: Border.all(color: theme.border),
                  boxShadow: const [
                    BoxShadow(
                      color: Color(0x2416221E),
                      blurRadius: 24,
                      offset: Offset(0, 10),
                    ),
                  ],
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    for (final factor in _bars)
                      AnimatedContainer(
                        duration: duration,
                        curve: AppMotion.bounceSubtle,
                        margin: const EdgeInsets.symmetric(horizontal: 2.5),
                        width: 6,
                        height: active ? size * 0.42 * factor : size * 0.16,
                        decoration: BoxDecoration(
                          color: color,
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
