import 'package:flutter/material.dart';

/// Multilingual typography system for DeepLingo Frontend V2.
///
/// Specifically calibrated to comfortably render:
/// - Latin
/// - Vietnamese (generous line-height to prevent tone-mark / diacritic clipping)
/// - Japanese / Chinese / Korean (balanced CJK fallbacks and glyph metrics)
abstract final class AppTypography {
  static const fontFamily = 'Wix Madefor Text';

  /// Font family fallbacks covering Latin, Vietnamese, and East Asian scripts.
  static const List<String> fontFallbacks = [
    'Noto Sans',
    'Roboto',
    'Segoe UI',
    'PingFang SC',
    'Hiragino Sans',
    'Noto Sans CJK JP',
    'Noto Sans CJK SC',
    'Noto Sans CJK KR',
    'Apple SD Gothic Neo',
    'Microsoft YaHei',
    'Meiryo',
    'Malgun Gothic',
    'sans-serif',
  ];

  static const TextStyle displayLarge = TextStyle(
    fontSize: 32,
    fontWeight: FontWeight.w700,
    height: 1.35,
    letterSpacing: -0.5,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle displayMedium = TextStyle(
    fontSize: 28,
    fontWeight: FontWeight.w600,
    height: 1.35,
    letterSpacing: -0.3,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle headlineLarge = TextStyle(
    fontSize: 24,
    fontWeight: FontWeight.w600,
    height: 1.4,
    letterSpacing: -0.2,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle headlineSmall = TextStyle(
    fontSize: 20,
    fontWeight: FontWeight.w600,
    height: 1.4,
    letterSpacing: -0.1,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle titleLarge = TextStyle(
    fontSize: 18,
    fontWeight: FontWeight.w600,
    height: 1.45,
    letterSpacing: 0.0,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle titleMedium = TextStyle(
    fontSize: 16,
    fontWeight: FontWeight.w600,
    height: 1.45,
    letterSpacing: 0.1,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle titleSmall = TextStyle(
    fontSize: 14,
    fontWeight: FontWeight.w600,
    height: 1.45,
    letterSpacing: 0.1,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle bodyLarge = TextStyle(
    fontSize: 16,
    fontWeight: FontWeight.w400,
    height: 1.5,
    letterSpacing: 0.15,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle bodyMedium = TextStyle(
    fontSize: 14,
    fontWeight: FontWeight.w400,
    height: 1.5,
    letterSpacing: 0.2,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle bodySmall = TextStyle(
    fontSize: 13,
    fontWeight: FontWeight.w400,
    height: 1.45,
    letterSpacing: 0.2,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle labelLarge = TextStyle(
    fontSize: 15,
    fontWeight: FontWeight.w600,
    height: 1.35,
    letterSpacing: 0.2,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle labelMedium = TextStyle(
    fontSize: 13,
    fontWeight: FontWeight.w500,
    height: 1.35,
    letterSpacing: 0.3,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle labelSmall = TextStyle(
    fontSize: 11,
    fontWeight: FontWeight.w500,
    height: 1.3,
    letterSpacing: 0.3,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  static const TextStyle caption = TextStyle(
    fontSize: 12,
    fontWeight: FontWeight.w400,
    height: 1.4,
    letterSpacing: 0.2,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  /// Target-language text presentation: elevated size, generous line-height
  /// to protect diacritics and complex East Asian glyphs.
  static const TextStyle targetLanguage = TextStyle(
    fontSize: 24,
    fontWeight: FontWeight.w500,
    height: 1.6,
    letterSpacing: 0.3,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  /// Activity instruction / prompt text.
  static const TextStyle activityPrompt = TextStyle(
    fontSize: 17,
    fontWeight: FontWeight.w600,
    height: 1.45,
    letterSpacing: 0.1,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );

  /// Helper and explanation text.
  static const TextStyle explanationText = TextStyle(
    fontSize: 14,
    fontWeight: FontWeight.w400,
    height: 1.5,
    letterSpacing: 0.15,
    leadingDistribution: TextLeadingDistribution.even,
    fontFamily: fontFamily,
    fontFamilyFallback: fontFallbacks,
  );
}
