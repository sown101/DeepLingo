import 'video_models.dart';

/// Meaning of any word or phrase the learner tapped in the transcript (read-only).
///
/// Mirrors `POST /learner/me/library/videos/{id}/lookup`. The decoder checks the unit is the
/// segment's own text and contains the selection, and that dictionary text always comes
/// with its https licence credit.
class WordLookup {
  const WordLookup({
    required this.selectionStart,
    required this.selectionEnd,
    required this.unitStart,
    required this.unitEnd,
    required this.unitText,
    required this.isPhrase,
    required this.selectionIsPart,
    required this.provenance,
    this.headword,
    this.reading,
    this.partOfSpeech,
    this.dictionaryGloss,
    this.meaning,
    this.note,
    this.level,
    this.source,
    this.senseId,
    this.pattern = const [],
    this.patternExplanation,
    this.examples = const [],
    this.contextBefore,
    this.contextAfter,
  });

  final int selectionStart;
  final int selectionEnd;
  final int unitStart;
  final int unitEnd;
  final String unitText;
  final bool isPhrase;
  final bool selectionIsPart;
  final String provenance;
  final String? headword;
  final String? reading;
  final String? partOfSpeech;
  final String? dictionaryGloss;
  final String? meaning;
  final String? note;
  final String? level;
  final LookupSource? source;

  /// The dictionary sense the server chose; sent back as-is to save the word.
  final String? senseId;
  final List<String> pattern;
  final String? patternExplanation;
  final List<({String text, String translation})> examples;
  final String? contextBefore;
  final String? contextAfter;

  bool get fromDictionary => provenance == 'translated_from_sense';

  static const _provenances = {
    'translated_from_sense',
    'ai_unverified',
    'dictionary_only',
    'unavailable',
  };

  factory WordLookup.fromJson(Map<String, Object?> json, String segmentText) {
    final runes = segmentText.runes.toList();
    int at(String key) {
      final value = json[key];
      if (value is! int || value < 0 || value > runes.length) {
        throw FormatException('Invalid $key');
      }
      return value;
    }

    final selectionStart = at('selection_start');
    final selectionEnd = at('selection_end');
    final unitStart = at('unit_start');
    final unitEnd = at('unit_end');
    if (selectionEnd <= selectionStart ||
        unitEnd <= unitStart ||
        unitStart > selectionStart ||
        unitEnd < selectionEnd) {
      throw const FormatException('Invalid lookup span');
    }
    final unitText = requiredText(json, 'unit_text');
    if (String.fromCharCodes(runes.sublist(unitStart, unitEnd)) != unitText) {
      throw const FormatException('Invalid lookup unit');
    }
    final kind = json['unit_kind'];
    if (kind != 'word' && kind != 'phrase') {
      throw const FormatException('Invalid lookup unit kind');
    }
    final part = json['selection_is_part'];
    if (part is! bool) throw const FormatException('Invalid lookup flag');
    final provenance = json['meaning_provenance'];
    if (provenance is! String || !_provenances.contains(provenance)) {
      throw const FormatException('Invalid lookup provenance');
    }
    final meaning = _optional(json, 'meaning');
    if ((provenance == 'translated_from_sense' ||
            provenance == 'ai_unverified') &&
        meaning == null) {
      throw const FormatException('Lookup meaning missing');
    }
    final gloss = _optional(json, 'dictionary_gloss');
    final source = json['source'] == null
        ? null
        : LookupSource.fromJson(videoObject(json['source']));
    if ((source == null) != (gloss == null)) {
      throw const FormatException('Invalid lookup source');
    }
    return WordLookup(
      selectionStart: selectionStart,
      selectionEnd: selectionEnd,
      unitStart: unitStart,
      unitEnd: unitEnd,
      unitText: unitText,
      isPhrase: kind == 'phrase',
      selectionIsPart: part,
      provenance: provenance,
      headword: _optional(json, 'headword'),
      reading: _optional(json, 'reading'),
      partOfSpeech: _optional(json, 'part_of_speech'),
      dictionaryGloss: gloss,
      meaning: meaning,
      note: _optional(json, 'note'),
      level: _optional(json, 'level'),
      source: source,
      senseId: _optional(json, 'sense_id'),
      pattern: List.unmodifiable(
        (json['pattern'] as List? ?? const []).map((item) {
          if (item is! String || item.trim().isEmpty) {
            throw const FormatException('Invalid lookup pattern');
          }
          return item;
        }),
      ),
      patternExplanation: _optional(json, 'pattern_explanation'),
      examples: List.unmodifiable(
        (json['examples'] as List? ?? const []).map((item) {
          final row = videoObject(item);
          return (
            text: requiredText(row, 'text'),
            translation: requiredText(row, 'translation'),
          );
        }),
      ),
      contextBefore: _optional(json, 'context_before'),
      contextAfter: _optional(json, 'context_after'),
    );
  }
}

class LookupSource {
  const LookupSource({
    required this.name,
    required this.licenseName,
    required this.licenseUrl,
    required this.entryUrl,
  });

  final String name;
  final String licenseName;
  final String licenseUrl;
  final String entryUrl;

  factory LookupSource.fromJson(Map<String, Object?> json) => LookupSource(
    name: requiredText(json, 'name'),
    licenseName: requiredText(json, 'license_name'),
    licenseUrl: _https(json, 'license_url'),
    entryUrl: _https(json, 'entry_url'),
  );
}

String? _optional(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String _https(Map<String, Object?> json, String key) {
  final value = requiredText(json, key);
  final uri = Uri.tryParse(value);
  if (uri == null || uri.scheme != 'https' || uri.host.isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}
