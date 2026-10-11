import '../../../core/errors/app_failure.dart';

/// ADR-017: `dictionary` only when the meaning was translated from a credited
/// dictionary sense; everything else, including older backends, is unverified.
enum MeaningProvenance { dictionary, unverified }

class DictionarySense {
  const DictionarySense({
    required this.headword,
    required this.definition,
    required this.sourceName,
    required this.sourceUrl,
    required this.licenseName,
    required this.licenseUrl,
    this.reading,
    this.partOfSpeech,
  });

  final String headword;
  final String? reading;
  final String? partOfSpeech;
  final String definition;
  final String sourceName;
  final String sourceUrl;
  final String licenseName;
  final String licenseUrl;

  factory DictionarySense.fromJson(Map<String, Object?> json) =>
      DictionarySense(
        headword: _text(json, 'headword'),
        reading: _optionalText(json, 'reading'),
        partOfSpeech: _optionalText(json, 'part_of_speech'),
        definition: _text(json, 'definition'),
        sourceName: _text(json, 'source_name'),
        sourceUrl: _httpsUrl(json, 'source_url'),
        licenseName: _text(json, 'license_name'),
        licenseUrl: _httpsUrl(json, 'license_url'),
      );
}

class ConceptDetail {
  const ConceptDetail({
    required this.libraryItemId,
    required this.learningObjectId,
    required this.expression,
    required this.occurrenceText,
    required this.sourceSegmentText,
    required this.startCodepoint,
    required this.endCodepoint,
    required this.learningLanguageCode,
    required this.supportLanguageCode,
    required this.contextualMeaning,
    this.explanation,
    this.meaningProvenance = MeaningProvenance.unverified,
    this.dictionarySense,
  });

  final String libraryItemId;
  final String learningObjectId;
  final String expression;
  final String occurrenceText;
  final String sourceSegmentText;
  final int startCodepoint;
  final int endCodepoint;
  final String learningLanguageCode;
  final String supportLanguageCode;
  final String contextualMeaning;
  final String? explanation;
  final MeaningProvenance meaningProvenance;
  final DictionarySense? dictionarySense;

  factory ConceptDetail.fromJson(Map<String, Object?> json) {
    final source = _text(json, 'source_segment_text');
    final occurrence = _text(json, 'occurrence_text');
    final start = json['start_codepoint'];
    final end = json['end_codepoint'];
    final runes = source.runes.toList();
    if (start is! int ||
        end is! int ||
        start < 0 ||
        end <= start ||
        end > runes.length ||
        String.fromCharCodes(runes.sublist(start, end)) != occurrence) {
      throw const FormatException('Invalid Concept occurrence');
    }
    final explanation = json['explanation'];
    if (explanation != null &&
        (explanation is! String || explanation.trim().isEmpty)) {
      throw const FormatException('Invalid Concept explanation');
    }
    final (provenance, sense) = _meaningSource(json);
    return ConceptDetail(
      libraryItemId: _text(json, 'library_item_id'),
      learningObjectId: _text(json, 'learning_object_id'),
      expression: _text(json, 'expression'),
      occurrenceText: occurrence,
      sourceSegmentText: source,
      startCodepoint: start,
      endCodepoint: end,
      learningLanguageCode: _text(json, 'learning_language_code'),
      supportLanguageCode: _text(json, 'support_language_code'),
      contextualMeaning: _text(json, 'contextual_meaning'),
      explanation: explanation as String?,
      meaningProvenance: provenance,
      dictionarySense: sense,
    );
  }
}

(MeaningProvenance, DictionarySense?) _meaningSource(
  Map<String, Object?> json,
) {
  final provenance = json['meaning_provenance'] ?? 'unverified';
  final sense = json['dictionary_sense'];
  if (provenance == 'unverified') {
    if (sense != null) {
      throw const FormatException('Invalid meaning provenance');
    }
    return (MeaningProvenance.unverified, null);
  }
  if (provenance != 'dictionary' || sense is! Map) {
    throw const FormatException('Invalid meaning provenance');
  }
  return (
    MeaningProvenance.dictionary,
    DictionarySense.fromJson(Map<String, Object?>.from(sense)),
  );
}

String? _optionalText(Map<String, Object?> json, String key) =>
    json[key] == null ? null : _text(json, key);

String _httpsUrl(Map<String, Object?> json, String key) {
  final value = _text(json, key);
  final uri = Uri.tryParse(value);
  if (uri == null || uri.scheme != 'https' || uri.host.isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String _text(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

ConceptDetail decodeConcept(Object? value) {
  try {
    if (value is! Map) throw const FormatException('Expected object');
    return ConceptDetail.fromJson(Map<String, Object?>.from(value));
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid Concept response');
  }
}
