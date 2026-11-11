import 'package:flutter/animation.dart';

/// Motion timings and curves for DeepLingo Frontend V2.
///
/// Kept subtle and restrained to maintain focus on the learning content.
abstract final class AppMotion {
  // Durations
  static const Duration fast = Duration(milliseconds: 120);
  static const Duration normal = Duration(milliseconds: 200);
  static const Duration slow = Duration(milliseconds: 420);
  static const Duration sheetEnter = Duration(milliseconds: 320);
  static const Duration progress = Duration(milliseconds: 300);

  // Curves
  static const Curve standard = Curves.easeInOutCubic;
  static const Curve decelerate = Cubic(0.2, 0.8, 0.2, 1);
  static const Curve accelerate = Curves.easeInCubic;
  static const Curve bounceSubtle = Curves.easeOutBack;
}
