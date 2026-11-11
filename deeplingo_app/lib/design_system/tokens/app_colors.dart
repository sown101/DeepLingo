import 'package:flutter/material.dart';

/// Semantic colors from the DeepLingo web design tokens.
abstract final class AppColors {
  // Light Palette
  static const lightBg = Color(0xFFF2F2F7);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSubtle = Color(0xFFE9E9EE);
  static const lightSurfaceElevated = Color(0xFFFFFFFF);
  static const lightBorder = Color(0xFFC6C6C8);
  static const lightBorderFocus = Color(0xFF0F7F78);

  static const lightTextPrimary = Color(0xFF000000);
  static const lightTextSecondary = Color(0xFF3C3C43);
  static const lightTextTertiary = Color(0xFF6C6C70);
  static const lightTextDisabled = Color(0xFFAEAEB2);

  static const lightPrimary = Color(0xFF12958B);
  static const lightPrimaryHover = Color(0xFF0F7F78);
  static const lightPrimaryContainer = Color(0xFFDDF2EF);
  static const lightOnPrimary = Color(0xFFFFFFFF);
  static const lightOnPrimaryContainer = Color(0xFF0B6963);

  static const lightAccent = Color(0xFFFF8D28);
  static const lightAccentContainer = Color(0xFFFFF1E4);
  static const lightOnAccent = Color(0xFFFFFFFF);

  static const lightSuccess = Color(0xFF34C759);
  static const lightSuccessContainer = Color(0xFFE5F7EA);
  static const lightOnSuccess = Color(0xFFFFFFFF);

  static const lightError = Color(0xFFFF383C);
  static const lightErrorContainer = Color(0xFFFDE8EA);
  static const lightOnError = Color(0xFFFFFFFF);

  static const lightWarning = Color(0xFFB64D00);
  static const lightWarningContainer = Color(0xFFFFF1E4);
  static const lightOnWarning = Color(0xFFFFFFFF);

  // Dark Palette
  static const darkBg = Color(0xFF000000);
  static const darkSurface = Color(0xFF1C1C1E);
  static const darkSurfaceSubtle = Color(0xFF2C2C2E);
  static const darkSurfaceElevated = Color(0xFF2C2C2E);
  static const darkBorder = Color(0xFF38383A);
  static const darkBorderFocus = Color(0xFF5CD0C5);

  static const darkTextPrimary = Color(0xFFFFFFFF);
  static const darkTextSecondary = Color(0xFFEBEBF5);
  static const darkTextTertiary = Color(0xFF98989F);
  static const darkTextDisabled = Color(0xFF636366);

  static const darkPrimary = Color(0xFF2BB8AC);
  static const darkPrimaryHover = Color(0xFF5CD0C5);
  static const darkPrimaryContainer = Color(0xFF123B38);
  static const darkOnPrimary = Color(0xFF06221F);
  static const darkOnPrimaryContainer = Color(0xFF7FDDD3);

  static const darkAccent = Color(0xFFFF9230);
  static const darkAccentContainer = Color(0xFF3A2208);
  static const darkOnAccent = Color(0xFFFFFFFF);

  static const darkSuccess = Color(0xFF30D158);
  static const darkSuccessContainer = Color(0xFF0E2A16);
  static const darkOnSuccess = Color(0xFF072114);

  static const darkError = Color(0xFFFF4245);
  static const darkErrorContainer = Color(0xFF3A1214);
  static const darkOnError = Color(0xFF240606);

  static const darkWarning = Color(0xFFFF9230);
  static const darkWarningContainer = Color(0xFF3A2208);
  static const darkOnWarning = Color(0xFF211603);
}
