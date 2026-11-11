/// My words. The server resolves every Concept and alone decides "known";
/// the app only shows these views and sends selectors.
library;

const declaredWordLevels = <String, List<String>>{
  'en': ['A1', 'A2', 'A2+', 'B1', 'B1+', 'B2', 'B2+'],
  'zh': ['HSK1', 'HSK2', 'HSK3', 'HSK4', 'HSK5', 'HSK6'],
};

enum WordList { saved, known }

class MyWord {
  const MyWord({
    required this.conceptId,
    required this.languageCode,
    required this.text,
    required this.kind,
    required this.list,
    required this.saved,
    this.gloss,
    this.reading,
    this.traditional,
    this.saveSource,
    this.addedAt,
    this.masteryOverall,
    this.nextReviewAt,
    this.status = 'active',
    this.rung = 0,
    this.levelLabel,
    this.aboveLevel = false,
  });

  final String conceptId;
  final String languageCode;
  final String text;
  final String kind;
  final String? gloss, reading, traditional;
  final WordList list;
  final bool saved;
  final String? saveSource;
  final DateTime? addedAt;
  final double? masteryOverall;
  final DateTime? nextReviewAt;
  final String status;
  final int rung;
  final String? levelLabel;
  final bool aboveLevel;

  factory MyWord.fromJson(Map<String, Object?> json) {
    final list = switch (json['list']) {
      'saved' => WordList.saved,
      'known' => WordList.known,
      _ => throw const FormatException('Invalid word list'),
    };
    final conceptId = json['concept_id'];
    final language = json['language_code'];
    final text = json['text'];
    final kind = json['kind'];
    final saved = json['saved'];
    final overall = json['mastery_overall'];
    final status =
        json['status'] ?? (list == WordList.known ? 'known' : 'active');
    final rung = json['rung'] ?? 0;
    if (!['active', 'backlog', 'suspended', 'known'].contains(status) ||
        rung is! int ||
        rung < 0 ||
        rung > 5) {
      throw const FormatException('Invalid word state');
    }
    if (conceptId is! String ||
        language is! String ||
        text is! String ||
        kind is! String ||
        saved is! bool ||
        (overall != null && overall is! num)) {
      throw const FormatException('Invalid word');
    }
    return MyWord(
      conceptId: conceptId,
      languageCode: language,
      text: text,
      kind: kind,
      list: list,
      saved: saved,
      gloss: _optional(json['gloss']),
      reading: _optional(json['reading']),
      traditional: _optional(json['traditional']),
      saveSource: _optional(json['save_source']),
      addedAt: _date(json['added_at']),
      masteryOverall: (overall as num?)?.toDouble(),
      nextReviewAt: _date(json['next_review_at']),
      status: status as String,
      rung: rung,
      levelLabel: _optional(json['level_label']),
      aboveLevel: json['above_level'] == true,
    );
  }
}

class DictionarySense {
  const DictionarySense({
    required this.senseId,
    required this.text,
    this.partOfSpeech,
    this.reading,
    this.example,
    this.meaning,
  });

  final String senseId;
  final String text;
  final String? partOfSpeech;
  final String? reading;
  final String? example;

  /// The same sense in the support language; null when the server could not translate it.
  final String? meaning;
}

class DictionaryEntryResult {
  const DictionaryEntryResult({
    required this.entryId,
    required this.headword,
    required this.senses,
    this.level,
    this.sourceName,
    this.sourceLicense,
  });

  final String entryId;
  final String headword;
  final String? level;
  final List<DictionarySense> senses;
  final String? sourceName;
  final String? sourceLicense;

  factory DictionaryEntryResult.fromJson(Map<String, Object?> json) {
    final entryId = json['entry_id'];
    final headword = json['headword'];
    final senses = json['senses'];
    if (entryId is! String || headword is! String || senses is! List) {
      throw const FormatException('Invalid dictionary entry');
    }
    return DictionaryEntryResult(
      entryId: entryId,
      headword: headword,
      level: _optional(json['level']),
      sourceName: _optional(json['source_name']),
      sourceLicense: _optional(json['source_license']),
      senses: [
        for (final raw in senses)
          if (raw is Map && raw['sense_id'] is String && raw['text'] is String)
            DictionarySense(
              senseId: raw['sense_id'] as String,
              text: raw['text'] as String,
              partOfSpeech: _optional(raw['part_of_speech']),
              reading: _optional(raw['reading']),
              example: _optional(raw['example']),
              meaning: _optional(raw['meaning']),
            )
          else
            throw const FormatException('Invalid dictionary sense'),
      ],
    );
  }
}

/// What the app may send to save a word: selectors only, never a Concept or a list.
sealed class SaveWordRequest {
  const SaveWordRequest();
  Map<String, Object?> toJson();
}

final class SaveFromLookup extends SaveWordRequest {
  const SaveFromLookup({
    required this.libraryItemId,
    required this.segmentId,
    required this.start,
    required this.end,
    this.senseId,
  });
  final String libraryItemId;
  final String segmentId;
  final int start;
  final int end;
  final String? senseId;

  @override
  Map<String, Object?> toJson() => {
    'source': 'lookup',
    'library_item_id': libraryItemId,
    'segment_id': segmentId,
    'start_codepoint': start,
    'end_codepoint': end,
    'sense_id': senseId,
  };
}

final class SaveFromDictionary extends SaveWordRequest {
  const SaveFromDictionary({
    required this.languageCode,
    required this.entryId,
    required this.senseId,
    this.acknowledgeAboveLevel = false,
  });
  final String languageCode;
  final String entryId;
  final String senseId;
  final bool acknowledgeAboveLevel;

  @override
  Map<String, Object?> toJson() => {
    'source': 'dictionary',
    'language_code': languageCode,
    'entry_id': entryId,
    'sense_id': senseId,
    if (acknowledgeAboveLevel) 'acknowledge_above_level': true,
  };
}

final class SaveFromOccurrence extends SaveWordRequest {
  const SaveFromOccurrence({
    required this.libraryItemId,
    required this.learningObjectId,
  });
  final String libraryItemId;
  final String learningObjectId;

  @override
  Map<String, Object?> toJson() => {
    'source': 'occurrence',
    'library_item_id': libraryItemId,
    'learning_object_id': learningObjectId,
  };
}

/// An example for a saved word. A dictionary example carries its source
/// and licence; an AI-written one is always labelled as such.
class ExampleSentence {
  const ExampleSentence({
    required this.id,
    required this.text,
    required this.sourceKind,
    required this.aiGenerated,
    this.startCodepoint,
    this.endCodepoint,
    this.translation,
    this.sourceName,
    this.licenseName,
    this.licenseUrl,
    this.sourceUrl,
    this.author,
  });

  final String id;
  final String text;
  final int? startCodepoint;
  final int? endCodepoint;
  final String? translation;
  final String sourceKind;
  final bool aiGenerated;
  final String? sourceName;
  final String? licenseName;
  final String? licenseUrl;
  final String? sourceUrl;
  final String? author;

  factory ExampleSentence.fromJson(Map<String, Object?> json) {
    final id = json['id'];
    final text = json['text'];
    final kind = json['source_kind'];
    final ai = json['ai_generated'];
    if (id is! String || text is! String || kind is! String || ai is! bool) {
      throw const FormatException('Invalid example');
    }
    if (kind != 'dictionary' &&
        kind != 'generated' &&
        kind != 'occurrence' &&
        kind != 'corpus') {
      throw const FormatException('Invalid example source');
    }
    int? number(Object? value) {
      if (value == null) return null;
      if (value is int) return value;
      throw const FormatException('Expected a number');
    }

    return ExampleSentence(
      id: id,
      text: text,
      sourceKind: kind,
      aiGenerated: ai,
      startCodepoint: number(json['start_codepoint']),
      endCodepoint: number(json['end_codepoint']),
      translation: _optional(json['translation']),
      sourceName: _optional(json['source_name']),
      licenseName: _optional(json['license_name']),
      licenseUrl: _optional(json['license_url']),
      sourceUrl: _optional(json['source_url']),
      author: _optional(json['author']),
    );
  }
}

abstract interface class WordsRepository {
  Future<List<MyWord>> list({String? languageCode});
  Future<List<ExampleSentence>> examples(String conceptId);

  /// Asks the server to write an example for a word that has none. No content is sent.
  Future<List<ExampleSentence>> writeExample(String conceptId);
  Future<MyWord> save(SaveWordRequest request);
  Future<void> remove(String conceptId);
  Future<List<DictionaryEntryResult>> search(String languageCode, String query);
}

String? _optional(Object? value) {
  if (value == null) return null;
  if (value is String) return value;
  throw const FormatException('Expected text');
}

DateTime? _date(Object? value) {
  final text = _optional(value);
  return text == null ? null : DateTime.tryParse(text);
}

abstract interface class WordStatusRepository {
  Future<MyWord> setStatus(String conceptId, String status);
}
