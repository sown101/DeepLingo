import 'package:equatable/equatable.dart';

/// Entity chính cho 1 câu subtitle.
///
/// Ngôn ngữ gốc được lưu trong [text].
/// Các bản dịch được lưu trong [translations] dạng Map.
/// Trạng thái đã AI phân tích: [isAnalyzed] = vocabulary.isNotEmpty.
class Subtitle extends Equatable {
  final String id;
  final String videoId;
  final double startTime;
  final double endTime;
  final int sequenceNumber;

  /// Text ngôn ngữ gốc của video (en, zh, ja, ko, ...)
  final String text;

  /// Bản dịch JSONB: {"vi": "...", "en": "...", "zh": "..."}
  final Map<String, String> translations;

  /// Phiên âm JSONB: {"pinyin": "...", "romaji": "...", "hangul-roman": "..."}
  final Map<String, String> romanizations;

  final bool hasSlang;
  final bool hasIdiom;
  final bool hasGrammarError;

  /// Độ khó theo framework của ngôn ngữ gốc:
  ///   en → CEFR  : A1 A2 B1 B2 C1 C2
  ///   zh → HSK   : HSK1..HSK6
  ///   ja → JLPT  : N5 N4 N3 N2 N1
  ///   ko → TOPIK : TOPIK1..TOPIK6
  final String? difficultyLevel;

  final List<GrammarNote> grammarNotes;
  final List<VocabularyWord> vocabulary;

  /// True nếu AI đã phân tích câu này (vocabulary không rỗng).
  /// Thay thế cho cột ai_analyzed không tồn tại trong DB.
  bool get isAnalyzed => vocabulary.isNotEmpty;

  const Subtitle({
    required this.id,
    required this.videoId,
    required this.startTime,
    required this.endTime,
    required this.sequenceNumber,
    required this.text,
    this.translations = const {},
    this.romanizations = const {},
    this.hasSlang = false,
    this.hasIdiom = false,
    this.hasGrammarError = false,
    this.difficultyLevel,
    this.grammarNotes = const [],
    this.vocabulary = const [],
  });

  @override
  List<Object?> get props => [
    id,
    videoId,
    startTime,
    endTime,
    sequenceNumber,
    text,
    translations,
    romanizations,
    hasSlang,
    hasIdiom,
    hasGrammarError,
    difficultyLevel,
    grammarNotes,
    vocabulary,
  ];

  /// Lấy bản dịch theo [langCode], fallback về [fallback] nếu không có.
  String? getTranslation(String langCode, {String fallback = 'en'}) {
    return translations[langCode] ?? translations[fallback];
  }

  /// Lấy phiên âm.
  /// Truyền [system] trực tiếp ('pinyin', 'romaji', 'hangul-roman')
  /// hoặc truyền [sourceLanguage] để auto-detect system.
  String? getRomanization({String? system, String? sourceLanguage}) {
    if (system != null) return romanizations[system];
    if (sourceLanguage != null) {
      final s = _romanizationSystemFor(sourceLanguage);
      if (s != null) return romanizations[s];
    }
    return romanizations.isNotEmpty ? romanizations.values.first : null;
  }

  bool hasTranslation(String langCode) =>
      translations.containsKey(langCode) &&
          translations[langCode]!.isNotEmpty;

  bool get hasRomanizationData => romanizations.isNotEmpty;

  List<String> get availableLanguages => translations.keys.toList();

  static String? _romanizationSystemFor(String langCode) {
    const map = {
      'zh': 'pinyin',
      'ja': 'romaji',
      'ko': 'hangul-roman',
    };
    return map[langCode];
  }

  Subtitle copyWith({
    List<GrammarNote>? grammarNotes,
    List<VocabularyWord>? vocabulary,
    Map<String, String>? romanizations,
    Map<String, String>? translations,
    String? difficultyLevel,
    bool? hasSlang,
    bool? hasIdiom,
    bool? hasGrammarError,
  }) {
    return Subtitle(
      id: id,
      videoId: videoId,
      startTime: startTime,
      endTime: endTime,
      sequenceNumber: sequenceNumber,
      text: text,
      translations: translations ?? this.translations,
      romanizations: romanizations ?? this.romanizations,
      hasSlang: hasSlang ?? this.hasSlang,
      hasIdiom: hasIdiom ?? this.hasIdiom,
      hasGrammarError: hasGrammarError ?? this.hasGrammarError,
      difficultyLevel: difficultyLevel ?? this.difficultyLevel,
      grammarNotes: grammarNotes ?? this.grammarNotes,
      vocabulary: vocabulary ?? this.vocabulary,
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────

class GrammarNote extends Equatable {
  final String type;       // slang | idiom | grammar_point | tense | ...
  final String? word;      // từ liên quan (nullable)
  final String? note;      // giải thích bằng user_language (nullable)
  final String? correction;
  final String severity;   // info | warning | error

  const GrammarNote({
    required this.type,
    this.word,
    this.note,
    this.correction,
    this.severity = 'info',
  });

  @override
  List<Object?> get props => [type, word, note, correction, severity];
}

// ─────────────────────────────────────────────────────────────────────────────

/// Từ vựng trong 1 câu.
///
/// [meaning] là nghĩa bằng user_language (backend trả về field "meaning",
/// không còn meaning_vi / meaning_zh riêng lẻ).
class VocabularyWord extends Equatable {
  final String word;
  final String pronunciation;
  final String type;      // noun | verb | adjective | phrasal_verb | ...

  /// Nghĩa bằng user_language – backend trả về field "meaning"
  final String meaning;

  /// Romanization của chính từ này (vd pinyin "nǐ hǎo" cho 你好)
  final String? romanization;

  /// Ví dụ câu khác dùng từ này
  final String? example;

  const VocabularyWord({
    required this.word,
    required this.pronunciation,
    required this.type,
    required this.meaning,
    this.romanization,
    this.example,
  });

  @override
  List<Object?> get props =>
      [word, pronunciation, type, meaning, romanization, example];
}

// ─────────────────────────────────────────────────────────────────────────────

/// Kết quả từ API POST /subtitles/{id}/explain (on-demand).
/// Khác với [Subtitle] (data khi xem video), đây là data chi tiết
/// khi user bấm "Giải thích" – có thể từ cache hoặc AI mới tạo.
class SubtitleExplanation extends Equatable {
  final String subtitleId;
  final String originalText;
  final Map<String, String> translations;
  final Map<String, String> romanizations;

  /// True nếu lấy từ cache DB, false nếu AI vừa tạo mới
  final bool fromCache;

  final String? simpleExplanation;
  final String? detailedBreakdown;
  final List<ExplainVocabItem> keyVocabulary;
  final List<ExplainGrammarPoint> grammarPoints;
  final String? culturalContext;
  final List<SimilarExpression> similarExpressions;
  final String? usageTips;
  final String? commonMistakes;
  final String? difficultyLevel;
  final PronunciationGuide? pronunciationGuide;

  const SubtitleExplanation({
    required this.subtitleId,
    required this.originalText,
    this.translations = const {},
    this.romanizations = const {},
    this.fromCache = false,
    this.simpleExplanation,
    this.detailedBreakdown,
    this.keyVocabulary = const [],
    this.grammarPoints = const [],
    this.culturalContext,
    this.similarExpressions = const [],
    this.usageTips,
    this.commonMistakes,
    this.difficultyLevel,
    this.pronunciationGuide,
  });

  @override
  List<Object?> get props => [subtitleId, fromCache];
}

class ExplainVocabItem extends Equatable {
  final String word;
  final String? meaning;
  final String? type;
  final String? usageNote;

  const ExplainVocabItem({
    required this.word,
    this.meaning,
    this.type,
    this.usageNote,
  });

  @override
  List<Object?> get props => [word];
}

class ExplainGrammarPoint extends Equatable {
  final String? point;
  final String? explanation;
  final String? example;

  const ExplainGrammarPoint({this.point, this.explanation, this.example});

  @override
  List<Object?> get props => [point];
}

class SimilarExpression extends Equatable {
  final String expression;
  final String? difference;
  final String? example;

  const SimilarExpression({
    required this.expression,
    this.difference,
    this.example,
  });

  @override
  List<Object?> get props => [expression];
}

class PronunciationGuide extends Equatable {
  final String? romanizationSystem;
  final String? fullSentencePronunciation;
  final List<DifficultWord> difficultWords;

  const PronunciationGuide({
    this.romanizationSystem,
    this.fullSentencePronunciation,
    this.difficultWords = const [],
  });

  @override
  List<Object?> get props => [romanizationSystem, fullSentencePronunciation];
}

class DifficultWord extends Equatable {
  final String word;
  final String? pronunciation;
  final String? tip;

  const DifficultWord({required this.word, this.pronunciation, this.tip});

  @override
  List<Object?> get props => [word];
}