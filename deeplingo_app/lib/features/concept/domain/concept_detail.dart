import '../../../core/errors/app_failure.dart';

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
    );
  }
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
