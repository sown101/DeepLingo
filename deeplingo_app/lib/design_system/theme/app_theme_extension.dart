import 'package:flutter/material.dart';

import '../tokens/app_colors.dart';

/// Semantic theme extension for DeepLingo design tokens.
class AppCustomTheme extends ThemeExtension<AppCustomTheme> {
  const AppCustomTheme({
    required this.bg,
    required this.surface,
    required this.surfaceSubtle,
    required this.surfaceElevated,
    required this.border,
    required this.borderFocus,
    required this.textPrimary,
    required this.textSecondary,
    required this.textTertiary,
    required this.textDisabled,
    required this.primary,
    required this.primaryHover,
    required this.primaryContainer,
    required this.onPrimary,
    required this.onPrimaryContainer,
    required this.accent,
    required this.accentContainer,
    required this.onAccent,
    required this.success,
    required this.successContainer,
    required this.onSuccess,
    required this.error,
    required this.errorContainer,
    required this.onError,
    required this.warning,
    required this.warningContainer,
    required this.onWarning,
  });

  final Color bg;
  final Color surface;
  final Color surfaceSubtle;
  final Color surfaceElevated;
  final Color border;
  final Color borderFocus;
  final Color textPrimary;
  final Color textSecondary;
  final Color textTertiary;
  final Color textDisabled;
  final Color primary;
  final Color primaryHover;
  final Color primaryContainer;
  final Color onPrimary;
  final Color onPrimaryContainer;
  final Color accent;
  final Color accentContainer;
  final Color onAccent;
  final Color success;
  final Color successContainer;
  final Color onSuccess;
  final Color error;
  final Color errorContainer;
  final Color onError;
  final Color warning;
  final Color warningContainer;
  final Color onWarning;

  static const light = AppCustomTheme(
    bg: AppColors.lightBg,
    surface: AppColors.lightSurface,
    surfaceSubtle: AppColors.lightSurfaceSubtle,
    surfaceElevated: AppColors.lightSurfaceElevated,
    border: AppColors.lightBorder,
    borderFocus: AppColors.lightBorderFocus,
    textPrimary: AppColors.lightTextPrimary,
    textSecondary: AppColors.lightTextSecondary,
    textTertiary: AppColors.lightTextTertiary,
    textDisabled: AppColors.lightTextDisabled,
    primary: AppColors.lightPrimary,
    primaryHover: AppColors.lightPrimaryHover,
    primaryContainer: AppColors.lightPrimaryContainer,
    onPrimary: AppColors.lightOnPrimary,
    onPrimaryContainer: AppColors.lightOnPrimaryContainer,
    accent: AppColors.lightAccent,
    accentContainer: AppColors.lightAccentContainer,
    onAccent: AppColors.lightOnAccent,
    success: AppColors.lightSuccess,
    successContainer: AppColors.lightSuccessContainer,
    onSuccess: AppColors.lightOnSuccess,
    error: AppColors.lightError,
    errorContainer: AppColors.lightErrorContainer,
    onError: AppColors.lightOnError,
    warning: AppColors.lightWarning,
    warningContainer: AppColors.lightWarningContainer,
    onWarning: AppColors.lightOnWarning,
  );

  static const dark = AppCustomTheme(
    bg: AppColors.darkBg,
    surface: AppColors.darkSurface,
    surfaceSubtle: AppColors.darkSurfaceSubtle,
    surfaceElevated: AppColors.darkSurfaceElevated,
    border: AppColors.darkBorder,
    borderFocus: AppColors.darkBorderFocus,
    textPrimary: AppColors.darkTextPrimary,
    textSecondary: AppColors.darkTextSecondary,
    textTertiary: AppColors.darkTextTertiary,
    textDisabled: AppColors.darkTextDisabled,
    primary: AppColors.darkPrimary,
    primaryHover: AppColors.darkPrimaryHover,
    primaryContainer: AppColors.darkPrimaryContainer,
    onPrimary: AppColors.darkOnPrimary,
    onPrimaryContainer: AppColors.darkOnPrimaryContainer,
    accent: AppColors.darkAccent,
    accentContainer: AppColors.darkAccentContainer,
    onAccent: AppColors.darkOnAccent,
    success: AppColors.darkSuccess,
    successContainer: AppColors.darkSuccessContainer,
    onSuccess: AppColors.darkOnSuccess,
    error: AppColors.darkError,
    errorContainer: AppColors.darkErrorContainer,
    onError: AppColors.darkOnError,
    warning: AppColors.darkWarning,
    warningContainer: AppColors.darkWarningContainer,
    onWarning: AppColors.darkOnWarning,
  );

  @override
  ThemeExtension<AppCustomTheme> copyWith({
    Color? bg,
    Color? surface,
    Color? surfaceSubtle,
    Color? surfaceElevated,
    Color? border,
    Color? borderFocus,
    Color? textPrimary,
    Color? textSecondary,
    Color? textTertiary,
    Color? textDisabled,
    Color? primary,
    Color? primaryHover,
    Color? primaryContainer,
    Color? onPrimary,
    Color? onPrimaryContainer,
    Color? accent,
    Color? accentContainer,
    Color? onAccent,
    Color? success,
    Color? successContainer,
    Color? onSuccess,
    Color? error,
    Color? errorContainer,
    Color? onError,
    Color? warning,
    Color? warningContainer,
    Color? onWarning,
  }) => AppCustomTheme(
    bg: bg ?? this.bg,
    surface: surface ?? this.surface,
    surfaceSubtle: surfaceSubtle ?? this.surfaceSubtle,
    surfaceElevated: surfaceElevated ?? this.surfaceElevated,
    border: border ?? this.border,
    borderFocus: borderFocus ?? this.borderFocus,
    textPrimary: textPrimary ?? this.textPrimary,
    textSecondary: textSecondary ?? this.textSecondary,
    textTertiary: textTertiary ?? this.textTertiary,
    textDisabled: textDisabled ?? this.textDisabled,
    primary: primary ?? this.primary,
    primaryHover: primaryHover ?? this.primaryHover,
    primaryContainer: primaryContainer ?? this.primaryContainer,
    onPrimary: onPrimary ?? this.onPrimary,
    onPrimaryContainer: onPrimaryContainer ?? this.onPrimaryContainer,
    accent: accent ?? this.accent,
    accentContainer: accentContainer ?? this.accentContainer,
    onAccent: onAccent ?? this.onAccent,
    success: success ?? this.success,
    successContainer: successContainer ?? this.successContainer,
    onSuccess: onSuccess ?? this.onSuccess,
    error: error ?? this.error,
    errorContainer: errorContainer ?? this.errorContainer,
    onError: onError ?? this.onError,
    warning: warning ?? this.warning,
    warningContainer: warningContainer ?? this.warningContainer,
    onWarning: onWarning ?? this.onWarning,
  );

  @override
  ThemeExtension<AppCustomTheme> lerp(
    ThemeExtension<AppCustomTheme>? other,
    double t,
  ) {
    if (other is! AppCustomTheme) return this;
    return AppCustomTheme(
      bg: Color.lerp(bg, other.bg, t)!,
      surface: Color.lerp(surface, other.surface, t)!,
      surfaceSubtle: Color.lerp(surfaceSubtle, other.surfaceSubtle, t)!,
      surfaceElevated: Color.lerp(surfaceElevated, other.surfaceElevated, t)!,
      border: Color.lerp(border, other.border, t)!,
      borderFocus: Color.lerp(borderFocus, other.borderFocus, t)!,
      textPrimary: Color.lerp(textPrimary, other.textPrimary, t)!,
      textSecondary: Color.lerp(textSecondary, other.textSecondary, t)!,
      textTertiary: Color.lerp(textTertiary, other.textTertiary, t)!,
      textDisabled: Color.lerp(textDisabled, other.textDisabled, t)!,
      primary: Color.lerp(primary, other.primary, t)!,
      primaryHover: Color.lerp(primaryHover, other.primaryHover, t)!,
      primaryContainer: Color.lerp(
        primaryContainer,
        other.primaryContainer,
        t,
      )!,
      onPrimary: Color.lerp(onPrimary, other.onPrimary, t)!,
      onPrimaryContainer: Color.lerp(
        onPrimaryContainer,
        other.onPrimaryContainer,
        t,
      )!,
      accent: Color.lerp(accent, other.accent, t)!,
      accentContainer: Color.lerp(accentContainer, other.accentContainer, t)!,
      onAccent: Color.lerp(onAccent, other.onAccent, t)!,
      success: Color.lerp(success, other.success, t)!,
      successContainer: Color.lerp(
        successContainer,
        other.successContainer,
        t,
      )!,
      onSuccess: Color.lerp(onSuccess, other.onSuccess, t)!,
      error: Color.lerp(error, other.error, t)!,
      errorContainer: Color.lerp(errorContainer, other.errorContainer, t)!,
      onError: Color.lerp(onError, other.onError, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      warningContainer: Color.lerp(
        warningContainer,
        other.warningContainer,
        t,
      )!,
      onWarning: Color.lerp(onWarning, other.onWarning, t)!,
    );
  }
}

extension AppCustomThemeContext on BuildContext {
  AppCustomTheme get appTheme =>
      Theme.of(this).extension<AppCustomTheme>() ?? AppCustomTheme.light;
}
