import 'package:flutter/animation.dart';

/// Motion timings and curves for DeepLingo Frontend V2.
///
/// Kept subtle and restrained to maintain focus on the learning content.
abstract final class AppMotion {
  // Durations
  static const Duration fast = Duration(milliseconds: 150);
  static const Duration normal = Duration(milliseconds: 250);
  static const Duration slow = Duration(milliseconds: 400);
  static const Duration sheetEnter = Duration(milliseconds: 320);
  static const Duration progress = Duration(milliseconds: 300);

  // Curves
  static const Curve standard = Curves.easeInOutCubic;
  static const Curve decelerate = Curves.easeOutCubic;
  static const Curve accelerate = Curves.easeInCubic;
  static const Curve bounceSubtle = Curves.easeOutBack;
}
