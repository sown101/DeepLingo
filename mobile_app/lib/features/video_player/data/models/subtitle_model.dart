import '../../domain/entities/subtitle.dart';

class SubtitleModel extends Subtitle {
  const SubtitleModel({
    required super.id,
    required super.videoId,
    required super.startTime,
    required super.endTime,
    required super.sequenceNumber,
    required super.text,
    super.translations,
    super.romanizations,
    super.hasSlang,
    super.hasIdiom,
    super.hasGrammarError,
    super.difficultyLevel,
    super.grammarNotes,
    super.vocabulary,
  });

  factory SubtitleModel.fromJson(Map<String, dynamic> json) {
    return SubtitleModel(
      id: json['id'] ?? '',
      videoId: json['video_id'] ?? '',
      startTime: (json['start_time'] ?? 0).toDouble(),
      endTime: (json['end_time'] ?? 0).toDouble(),
      sequenceNumber: json['sequence_number'] ?? 0,
      text: json['text'] ?? '',
      translations: _parseStringMap(json['translations']),
      romanizations: _parseStringMap(json['romanizations']),
      hasSlang: json['has_slang'] ?? false,
      hasIdiom: json['has_idiom'] ?? false,
      hasGrammarError: json['has_grammar_error'] ?? false,
      difficultyLevel: json['difficulty_level'],
      grammarNotes: _parseGrammarNotes(json['grammar_notes']),
      vocabulary: _parseVocabulary(json['vocabulary']),
    );
  }

  Map<String, dynamic> toJson() => {
    'id': id,
    'video_id': videoId,
    'start_time': startTime,
    'end_time': endTime,
    'sequence_number': sequenceNumber,
    'text': text,
    'translations': translations,
    'romanizations': romanizations,
    'has_slang': hasSlang,
    'has_idiom': hasIdiom,
    'has_grammar_error': hasGrammarError,
    'difficulty_level': difficultyLevel,
    'grammar_notes': {
      'notes': grammarNotes.map((n) => _grammarNoteToJson(n)).toList()
    },
    'vocabulary': {
      'words': vocabulary.map((v) => _vocabWordToJson(v)).toList()
    },
  };

  // ── Parse helpers (static, reused by SubtitleExplanationModel) ───────────

  static Map<String, String> _parseStringMap(dynamic raw) {
    if (raw == null || raw is! Map) return {};
    return Map.fromEntries(
      (raw as Map)
          .entries
          .where((e) => e.key != null && e.value != null)
          .map((e) => MapEntry(e.key.toString(), e.value.toString())),
    );
  }

  static List<GrammarNote> _parseGrammarNotes(dynamic raw) {
    if (raw == null) return [];
    // Hỗ trợ cả {"notes": [...]} lẫn [...]
    dynamic list = (raw is Map && raw.containsKey('notes')) ? raw['notes'] : raw;
    if (list is! List) return [];
    return list
        .whereType<Map>()
        .map((n) => GrammarNoteModel.fromJson(Map<String, dynamic>.from(n)))
        .toList();
  }

  static List<VocabularyWord> _parseVocabulary(dynamic raw) {
    if (raw == null) return [];
    // Hỗ trợ cả {"words": [...]} lẫn [...]
    dynamic list = (raw is Map && raw.containsKey('words')) ? raw['words'] : raw;
    if (list is! List) return [];
    return list
        .whereType<Map>()
        .map((v) => VocabularyWordModel.fromJson(Map<String, dynamic>.from(v)))
        .toList();
  }

  static Map<String, dynamic> _grammarNoteToJson(GrammarNote n) => {
    'type': n.type,
    'word': n.word,
    'note': n.note,
    'correction': n.correction,
    'severity': n.severity,
  };

  static Map<String, dynamic> _vocabWordToJson(VocabularyWord v) => {
    'word': v.word,
    'pronunciation': v.pronunciation,
    'type': v.type,
    'meaning': v.meaning,
    'romanization': v.romanization,
    'example': v.example,
  };
}

// ─────────────────────────────────────────────────────────────────────────────

class GrammarNoteModel extends GrammarNote {
  const GrammarNoteModel({
    required super.type,
    super.word,
    super.note,
    super.correction,
    super.severity,
  });

  factory GrammarNoteModel.fromJson(Map<String, dynamic> json) =>
      GrammarNoteModel(
        type: json['type'] ?? 'info',
        word: json['word']?.toString(),
        note: json['note']?.toString(),
        correction: json['correction']?.toString(),
        severity: json['severity'] ?? 'info',
      );
}

// ─────────────────────────────────────────────────────────────────────────────

class VocabularyWordModel extends VocabularyWord {
  const VocabularyWordModel({
    required super.word,
    required super.pronunciation,
    required super.type,
    required super.meaning,
    super.romanization,
    super.example,
  });

  factory VocabularyWordModel.fromJson(Map<String, dynamic> json) =>
      VocabularyWordModel(
        word: json['word'] ?? '',
        pronunciation: json['pronunciation'] ?? '',
        type: json['type'] ?? '',
        // Backend mới trả về 1 field "meaning" bằng user_language
        // Không còn meaning_vi / meaning_zh / meaning_en riêng lẻ
        meaning: json['meaning'] ?? '',
        romanization: json['romanization']?.toString(),
        example: json['example']?.toString(),
      );
}

// ─────────────────────────────────────────────────────────────────────────────

/// Parse SubtitleExplanation từ response của
/// POST /subtitles/{id}/explain
class SubtitleExplanationModel extends SubtitleExplanation {
  const SubtitleExplanationModel({
    required super.subtitleId,
    required super.originalText,
    super.translations,
    super.romanizations,
    super.fromCache,
    super.simpleExplanation,
    super.detailedBreakdown,
    super.keyVocabulary,
    super.grammarPoints,
    super.culturalContext,
    super.similarExpressions,
    super.usageTips,
    super.commonMistakes,
    super.difficultyLevel,
    super.pronunciationGuide,
  });

  factory SubtitleExplanationModel.fromJson(
      String subtitleId, Map<String, dynamic> json) {
    final exp = (json['explanation'] as Map<String, dynamic>?) ?? {};

    final keyVocab = ((exp['key_vocabulary'] as List?) ?? [])
        .whereType<Map>()
        .map((v) => ExplainVocabItem(
      word: v['word']?.toString() ?? '',
      meaning: v['meaning']?.toString(),
      type: v['type']?.toString(),
      usageNote: v['usage_note']?.toString(),
    ))
        .toList();

    final grammarPoints = ((exp['grammar_points'] as List?) ?? [])
        .whereType<Map>()
        .map((g) => ExplainGrammarPoint(
      point: g['point']?.toString(),
      explanation: g['explanation']?.toString(),
      example: g['example']?.toString(),
    ))
        .toList();

    final similar = ((exp['similar_expressions'] as List?) ?? [])
        .whereType<Map>()
        .map((s) => SimilarExpression(
      expression: s['expression']?.toString() ?? '',
      difference: s['difference']?.toString(),
      example: s['example']?.toString(),
    ))
        .toList();

    PronunciationGuide? pronGuide;
    if (exp['pronunciation_guide'] is Map) {
      final pg = exp['pronunciation_guide'] as Map;
      final difficultWords = ((pg['difficult_words'] as List?) ?? [])
          .whereType<Map>()
          .map((d) => DifficultWord(
        word: d['word']?.toString() ?? '',
        pronunciation: d['pronunciation']?.toString(),
        tip: d['tip']?.toString(),
      ))
          .toList();
      pronGuide = PronunciationGuide(
        romanizationSystem: pg['romanization_system']?.toString(),
        fullSentencePronunciation:
        pg['full_sentence_pronunciation']?.toString(),
        difficultWords: difficultWords,
      );
    }

    return SubtitleExplanationModel(
      subtitleId: subtitleId,
      originalText: json['original_text']?.toString() ?? '',
      translations: SubtitleModel._parseStringMap(json['translations']),
      romanizations: SubtitleModel._parseStringMap(json['romanizations']),
      fromCache: json['from_cache'] == true,
      simpleExplanation: exp['simple_explanation']?.toString(),
      detailedBreakdown: exp['detailed_breakdown']?.toString(),
      keyVocabulary: keyVocab,
      grammarPoints: grammarPoints,
      culturalContext: exp['cultural_context']?.toString(),
      similarExpressions: similar,
      usageTips: exp['usage_tips']?.toString(),
      commonMistakes: exp['common_mistakes']?.toString(),
      difficultyLevel: exp['difficulty_level']?.toString(),
      pronunciationGuide: pronGuide,
    );
  }
}