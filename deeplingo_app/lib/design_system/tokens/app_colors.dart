import 'package:flutter/material.dart';

/// Semantic color tokens for DeepLingo Frontend V2.
///
/// Designed to feel modern, calm, intelligent, immersive, premium, and human.
/// Never childish or neon. Suitable for sustained daily language learning.
abstract final class AppColors {
  // Light Palette
  static const lightBg = Color(0xFFF7FAF8);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSubtle = Color(0xFFEFF3F1);
  static const lightSurfaceElevated = Color(0xFFFFFFFF);
  static const lightBorder = Color(0xFFDDE4E1);
  static const lightBorderFocus = Color(0xFF1B4D3E);

  static const lightTextPrimary = Color(0xFF16221E);
  static const lightTextSecondary = Color(0xFF556760);
  static const lightTextTertiary = Color(0xFF8B9C96);
  static const lightTextDisabled = Color(0xFFBAC5C1);

  static const lightPrimary = Color(0xFF1B4D3E); // Deep evergreen teal
  static const lightPrimaryHover = Color(0xFF153F33);
  static const lightPrimaryContainer = Color(0xFFE2EFE9);
  static const lightOnPrimary = Color(0xFFFFFFFF);
  static const lightOnPrimaryContainer = Color(0xFF0F3228);

  static const lightAccent = Color(0xFFC96E3B); // Warm terracotta ochre
  static const lightAccentContainer = Color(0xFFFBEFE8);
  static const lightOnAccent = Color(0xFFFFFFFF);

  static const lightSuccess = Color(0xFF237A53); // Calm forest emerald
  static const lightSuccessContainer = Color(0xFFE1F5EC);
  static const lightOnSuccess = Color(0xFFFFFFFF);

  static const lightError = Color(0xFFB83838); // Refined crimson
  static const lightErrorContainer = Color(0xFFFDEAEA);
  static const lightOnError = Color(0xFFFFFFFF);

  static const lightWarning = Color(0xFFB57614); // Muted bronze amber
  static const lightWarningContainer = Color(0xFFFEF7EB);
  static const lightOnWarning = Color(0xFFFFFFFF);

  // Dark Palette
  static const darkBg = Color(0xFF0F1413);
  static const darkSurface = Color(0xFF161D1B);
  static const darkSurfaceSubtle = Color(0xFF1E2724);
  static const darkSurfaceElevated = Color(0xFF242E2B);
  static const darkBorder = Color(0xFF273430);
  static const darkBorderFocus = Color(0xFF48A987);

  static const darkTextPrimary = Color(0xFFEDF3F0);
  static const darkTextSecondary = Color(0xFFA2B4AD);
  static const darkTextTertiary = Color(0xFF6E8079);
  static const darkTextDisabled = Color(0xFF43514C);

  static const darkPrimary = Color(0xFF48A987); // Luminous calm sage teal
  static const darkPrimaryHover = Color(0xFF5CB897);
  static const darkPrimaryContainer = Color(0xFF15392F);
  static const darkOnPrimary = Color(0xFF0C241D);
  static const darkOnPrimaryContainer = Color(0xFFC6EADF);

  static const darkAccent = Color(0xFFE08A56);
  static const darkAccentContainer = Color(0xFF3E2316);
  static const darkOnAccent = Color(0xFFFFFFFF);

  static const darkSuccess = Color(0xFF3EB97E);
  static const darkSuccessContainer = Color(0xFF123825);
  static const darkOnSuccess = Color(0xFF072114);

  static const darkError = Color(0xFFE06666);
  static const darkErrorContainer = Color(0xFF3F1717);
  static const darkOnError = Color(0xFF240606);

  static const darkWarning = Color(0xFFDCA145);
  static const darkWarningContainer = Color(0xFF3D2C0E);
  static const darkOnWarning = Color(0xFF211603);
}
