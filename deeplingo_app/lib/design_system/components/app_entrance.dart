import 'dart:math' as math;

import 'package:flutter/widgets.dart';

import '../tokens/app_motion.dart';

/// Fades and lifts its child in once, optionally staggered by [index].
///
/// Purely decorative: the child is laid out and hit-testable from the first
/// frame. Respects the platform "reduce motion" setting.
class AppEntrance extends StatefulWidget {
  const AppEntrance({required this.child, this.index = 0, super.key});

  final Widget child;
  final int index;

  static const Duration _step = Duration(milliseconds: 50);

  @override
  State<AppEntrance> createState() => _AppEntranceState();
}

class _AppEntranceState extends State<AppEntrance>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  late final Animation<double> _progress;

  @override
  void initState() {
    super.initState();
    final delay = AppEntrance._step * math.min(widget.index, 6);
    final total = delay + AppMotion.slow;
    _controller = AnimationController(vsync: this, duration: total);
    final start = delay.inMicroseconds / total.inMicroseconds;
    _progress = CurvedAnimation(
      parent: _controller,
      curve: Interval(start, 1, curve: AppMotion.decelerate),
    );
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_controller.isAnimating || _controller.isCompleted) return;
    if (MediaQuery.maybeDisableAnimationsOf(context) ?? false) {
      _controller.value = 1;
    } else {
      _controller.forward();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: _progress,
      child: AnimatedBuilder(
        animation: _progress,
        builder: (context, child) => Transform.translate(
          offset: Offset(0, 16 * (1 - _progress.value)),
          child: child,
        ),
        child: widget.child,
      ),
    );
  }
}

/// Plays a one-shot horizontal shake (for an incorrect outcome).
class AppShake extends StatelessWidget {
  const AppShake({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.maybeDisableAnimationsOf(context) ?? false) return child;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 420),
      builder: (context, t, child) => Transform.translate(
        offset: Offset(math.sin(t * math.pi * 4) * 8 * (1 - t), 0),
        child: child,
      ),
      child: child,
    );
  }
}

/// Plays a one-shot springy scale-in (for a correct outcome).
class AppPop extends StatelessWidget {
  const AppPop({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.maybeDisableAnimationsOf(context) ?? false) return child;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0.6, end: 1),
      duration: const Duration(milliseconds: 500),
      curve: Curves.elasticOut,
      builder: (context, scale, child) =>
          Transform.scale(scale: scale, child: child),
      child: child,
    );
  }
}
