/// How much of a sentence the grammar explanation covers.
enum GrammarScope {
  selection,
  sentence;

  static GrammarScope parse(Object? value) => switch (value) {
    'selection' => selection,
    'sentence' => sentence,
    _ => throw const FormatException('Invalid scope'),
  };
}

class GrammarSection {
  const GrammarSection({required this.title, required this.text});
  final String title;
  final String text;
}

/// The server's explanation of the selected words or the whole sentence. It is never a checked
/// grammar entry: [aiUnverified] says whether a model wrote it.
class GrammarExplanation {
  const GrammarExplanation({
    required this.segmentId,
    required this.scope,
    required this.sourceText,
    required this.aiUnverified,
    required this.sentenceStructure,
    required this.grammar,
    required this.importantWords,
  });
  final String segmentId;
  final GrammarScope scope;
  final String sourceText;
  final bool aiUnverified;
  final GrammarSection sentenceStructure;
  final GrammarSection grammar;
  final GrammarSection importantWords;

  /// An answer for another sentence or scope is never applied to this one.
  factory GrammarExplanation.fromJson(
    Object? raw,
    String segmentId,
    GrammarScope scope,
  ) {
    final json = _object(raw);
    final content = _object(json['explanation']);
    final source = json['source'];
    if (json['segment_id'] != segmentId ||
        GrammarScope.parse(json['scope']) != scope ||
        (source != 'curriculum_draft' && source != 'ai_unverified')) {
      throw const FormatException('Wrong explanation');
    }
    GrammarSection section(Object? value) {
      final item = _object(value);
      return GrammarSection(
        title: _text(item['title'], 80),
        text: _text(item['text'], 1200),
      );
    }

    return GrammarExplanation(
      segmentId: segmentId,
      scope: scope,
      sourceText: _text(json['source_text'], 1800),
      aiUnverified: source == 'ai_unverified',
      sentenceStructure: section(content['sentence_structure']),
      grammar: section(content['grammar']),
      importantWords: section(content['important_words']),
    );
  }
}

String _text(Object? value, int max) {
  if (value is! String || value.trim().isEmpty || value.runes.length > max) {
    throw const FormatException('Invalid text');
  }
  return value;
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}
