import 'package:flutter/material.dart';

/// Elevation and shadow definitions for DeepLingo Frontend V2.
///
/// Features soft, ambient diffusions rather than harsh dark drop-shadows.
abstract final class AppElevation {
  static const List<BoxShadow> level0 = [];

  static const List<BoxShadow> level1 = [
    BoxShadow(
      color: Color(0x0A000000),
      offset: Offset(0, 2),
      blurRadius: 8,
      spreadRadius: 0,
    ),
  ];

  static const List<BoxShadow> level2 = [
    BoxShadow(
      color: Color(0x0F000000),
      offset: Offset(0, 4),
      blurRadius: 16,
      spreadRadius: 0,
    ),
    BoxShadow(
      color: Color(0x05000000),
      offset: Offset(0, 1),
      blurRadius: 4,
      spreadRadius: 0,
    ),
  ];

  static const List<BoxShadow> level3 = [
    BoxShadow(
      color: Color(0x1A000000),
      offset: Offset(0, 8),
      blurRadius: 32,
      spreadRadius: 0,
    ),
  ];

  // Dark mode subtle shadows / glow
  static const List<BoxShadow> darkLevel1 = [
    BoxShadow(color: Color(0x40000000), offset: Offset(0, 2), blurRadius: 8),
  ];

  static const List<BoxShadow> darkLevel2 = [
    BoxShadow(color: Color(0x60000000), offset: Offset(0, 4), blurRadius: 16),
  ];
}
