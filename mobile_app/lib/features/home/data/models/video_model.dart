import '../../domain/entities/video.dart';

class VideoModel extends Video {
  const VideoModel({
    required super.videoId,
    required super.title,
    required super.channelName,
    required super.thumbnailUrl,
    required super.duration,
    required super.viewCount,
    super.publishedAt,
    super.originalLanguage,
    super.availableTranslations,
    super.languageInfo,
    super.processingStatus,
    super.hasTranscript,
    super.hasAiAnalysis,
    super.isInLibrary,
    super.watchProgress,
  });

  factory VideoModel.fromJson(Map<String, dynamic> json) {
    return VideoModel(
      videoId: json['video_id'] ?? '',
      title: json['title'] ?? 'No Title',
      channelName: json['channel_name'] ?? 'Unknown Channel',
      thumbnailUrl: json['thumbnail_url'] ?? '',
      duration: json['duration'] ?? 0,
      viewCount: json['view_count'] ?? 0,
      publishedAt: json['published_at'] != null
          ? DateTime.parse(json['published_at'])
          : null,

      // ⭐ NEW: Multi-language fields
      originalLanguage: json['original_language'] ?? 'en',
      availableTranslations: json['available_translations'] != null
          ? List<String>.from(json['available_translations'])
          : ['vi'],
      languageInfo: json['language_info'] != null
          ? LanguageInfoModel.fromJson(json['language_info'])
          : null,

      processingStatus: json['processing_status'] ?? 'pending',
      hasTranscript: json['has_transcript'] ?? false,
      hasAiAnalysis: json['has_ai_analysis'] ?? false,
      isInLibrary: json['is_in_library'] ?? false,
      watchProgress: (json['watch_progress'] ?? 0.0).toDouble(),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'video_id': videoId,
      'title': title,
      'channel_name': channelName,
      'thumbnail_url': thumbnailUrl,
      'duration': duration,
      'view_count': viewCount,
      'published_at': publishedAt?.toIso8601String(),

      // ⭐ NEW: Multi-language fields
      'original_language': originalLanguage,
      'available_translations': availableTranslations,
      'language_info': languageInfo != null
          ? LanguageInfoModel.fromLanguageInfo(languageInfo!).toJson()
          : null,

      'processing_status': processingStatus,
      'has_transcript': hasTranscript,
      'has_ai_analysis': hasAiAnalysis,
      'is_in_library': isInLibrary,
      'watch_progress': watchProgress,
    };
  }
}

/// Model for LanguageInfo
class LanguageInfoModel extends LanguageInfo {
  const LanguageInfoModel({
    required super.code,
    required super.nameEn,
    required super.nameNative,
    super.hasRomanization,
    super.romanizationSystem,
    required super.flagEmoji,
  });

  factory LanguageInfoModel.fromJson(Map<String, dynamic> json) {
    return LanguageInfoModel(
      code: json['code'] ?? 'en',
      nameEn: json['name_en'] ?? 'English',
      nameNative: json['name_native'] ?? 'English',
      hasRomanization: json['has_romanization'] ?? false,
      romanizationSystem: json['romanization_system'],
      flagEmoji: json['flag_emoji'] ?? '🌐',
    );
  }

  factory LanguageInfoModel.fromLanguageInfo(LanguageInfo info) {
    return LanguageInfoModel(
      code: info.code,
      nameEn: info.nameEn,
      nameNative: info.nameNative,
      hasRomanization: info.hasRomanization,
      romanizationSystem: info.romanizationSystem,
      flagEmoji: info.flagEmoji,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'code': code,
      'name_en': nameEn,
      'name_native': nameNative,
      'has_romanization': hasRomanization,
      'romanization_system': romanizationSystem,
      'flag_emoji': flagEmoji,
    };
  }
}