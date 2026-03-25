import 'package:equatable/equatable.dart';

class Video extends Equatable {
  final String videoId;
  final String title;
  final String channelName;
  final String thumbnailUrl;
  final int duration;
  final int viewCount;
  final DateTime? publishedAt;

  // ⭐ NEW: Multi-language support (ISO 639-1)
  final String originalLanguage; // ISO 639-1: en, zh, ja, ko, vi, etc.
  final List<String> availableTranslations; // ["vi", "en", "zh"]
  final LanguageInfo? languageInfo;

  // Processing info
  final String processingStatus; // pending, processing, completed, failed
  final bool hasTranscript;
  final bool hasAiAnalysis;

  // User-specific (optional)
  final bool isInLibrary;
  final double watchProgress;

  const Video({
    required this.videoId,
    required this.title,
    required this.channelName,
    required this.thumbnailUrl,
    required this.duration,
    required this.viewCount,
    this.publishedAt,
    // ⭐ NEW: Language defaults
    this.originalLanguage = 'en',
    this.availableTranslations = const ['vi'],
    this.languageInfo,
    this.processingStatus = 'pending',
    this.hasTranscript = false,
    this.hasAiAnalysis = false,
    this.isInLibrary = false,
    this.watchProgress = 0.0,
  });

  @override
  List<Object?> get props => [
    videoId,
    title,
    channelName,
    thumbnailUrl,
    duration,
    viewCount,
    publishedAt,
    originalLanguage,
    availableTranslations,
    languageInfo,
    processingStatus,
    hasTranscript,
    hasAiAnalysis,
    isInLibrary,
    watchProgress,
  ];

  // ⭐ Helper: Check if specific language is available
  bool hasTranslation(String langCode) {
    return availableTranslations.contains(langCode);
  }

  // ⭐ Helper: Check if romanization is available
  bool hasRomanization() {
    return languageInfo?.hasRomanization ?? false;
  }

  // ⭐ Helper: Get flag emoji
  String getFlagEmoji() {
    return languageInfo?.flagEmoji ?? '🌐';
  }
}

/// Language information for the video
class LanguageInfo extends Equatable {
  final String code; // ISO 639-1: en, zh, ja, ko, etc.
  final String nameEn; // English name
  final String nameNative; // Native name (中文, 日本語, etc.)
  final bool hasRomanization; // Supports Pinyin/Romaji?
  final String? romanizationSystem; // pinyin | romaji | hangul-roman
  final String flagEmoji; // 🇨🇳 🇯🇵 🇰🇷 🇺🇸 🇻🇳

  const LanguageInfo({
    required this.code,
    required this.nameEn,
    required this.nameNative,
    this.hasRomanization = false,
    this.romanizationSystem,
    required this.flagEmoji,
  });

  @override
  List<Object?> get props => [
    code,
    nameEn,
    nameNative,
    hasRomanization,
    romanizationSystem,
    flagEmoji,
  ];
}