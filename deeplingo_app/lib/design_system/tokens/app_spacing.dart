import 'package:flutter/widgets.dart';

/// Predictable 4pt/8pt spacing scale for DeepLingo Frontend V2.
abstract final class AppSpacing {
  static const double xxs = 2.0;
  static const double xs = 4.0;
  static const double sm = 8.0;
  static const double md = 12.0;
  static const double base = 16.0;
  static const double lg = 20.0;
  static const double xl = 24.0;
  static const double xxl = 32.0;
  static const double xxxl = 40.0;
  static const double huge = 48.0;
  static const double massive = 64.0;

  // Insets helpers
  static const EdgeInsets zero = EdgeInsets.zero;
  static const EdgeInsets insetXs = EdgeInsets.all(xs);
  static const EdgeInsets insetSm = EdgeInsets.all(sm);
  static const EdgeInsets insetMd = EdgeInsets.all(md);
  static const EdgeInsets insetBase = EdgeInsets.all(base);
  static const EdgeInsets insetLg = EdgeInsets.all(lg);
  static const EdgeInsets insetXl = EdgeInsets.all(xl);
  static const EdgeInsets insetXxl = EdgeInsets.all(xxl);

  static const EdgeInsets screenPadding = EdgeInsets.symmetric(
    horizontal: base,
    vertical: lg,
  );

  static const EdgeInsets screenPaddingWide = EdgeInsets.symmetric(
    horizontal: xxl,
    vertical: xxl,
  );
}
