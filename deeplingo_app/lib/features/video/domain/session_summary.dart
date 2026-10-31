/// The server's summary of one session in a video, rebuilt from its own practice log.
/// Practice only: these counts are never scores.
class SummaryPart {
  const SummaryPart({
    required this.startSegmentId,
    required this.endSegmentId,
    required this.startMs,
    required this.endMs,
    required this.segmentCount,
  });
  final String startSegmentId;
  final String endSegmentId;
  final int startMs;
  final int endMs;
  final int segmentCount;

  factory SummaryPart.fromJson(Object? raw) {
    final json = _object(raw);
    final part = SummaryPart(
      startSegmentId: _uuid(json['start_segment_id']),
      endSegmentId: _uuid(json['end_segment_id']),
      startMs: _count(json['start_ms']),
      endMs: _count(json['end_ms']),
      segmentCount: _count(json['segment_count']),
    );
    if (part.endMs <= part.startMs || part.segmentCount <= 0) {
      throw const FormatException('Invalid part');
    }
    return part;
  }
}

class SessionSummary {
  const SessionSummary({
    required this.id,
    required this.part,
    required this.dictationSentences,
    required this.dictationWordsRight,
    required this.dictationWordsTotal,
    required this.dictationHints,
    required this.shadowingSentences,
    required this.questionsAnswered,
    required this.questionsRight,
    required this.lookups,
    required this.lookedUp,
    required this.companionTurns,
    required this.completed,
    required this.nextPart,
  });
  final String id;
  final SummaryPart part;
  final int dictationSentences,
      dictationWordsRight,
      dictationWordsTotal,
      dictationHints,
      shadowingSentences,
      questionsAnswered,
      questionsRight,
      lookups,
      companionTurns;
  final List<String> lookedUp;
  final bool completed;
  final SummaryPart? nextPart;

  /// A summary answering another request is never shown for this one.
  factory SessionSummary.fromJson(Object? raw, String requestId) {
    final json = _object(raw);
    final id = _uuid(json['id']);
    final completed = json['completed'] ?? false;
    if (id.toLowerCase() != requestId.toLowerCase() || completed is! bool) {
      throw const FormatException('Wrong summary');
    }
    final looked = json['looked_up'] ?? const <Object?>[];
    if (looked is! List) throw const FormatException('Invalid lookups');
    return SessionSummary(
      id: id,
      part: SummaryPart.fromJson(json['part']),
      dictationSentences: _count(json['dictation_sentences']),
      dictationWordsRight: _count(json['dictation_words_right']),
      dictationWordsTotal: _count(json['dictation_words_total']),
      dictationHints: _count(json['dictation_hints']),
      shadowingSentences: _count(json['shadowing_sentences']),
      questionsAnswered: _count(json['questions_answered']),
      questionsRight: _count(json['questions_right']),
      lookups: _count(json['lookups']),
      lookedUp: [
        for (final item in looked)
          if (item is String)
            item
          else
            throw const FormatException('Invalid word'),
      ].take(5).toList(),
      companionTurns: _count(json['companion_turns']),
      completed: completed,
      nextPart: json['next_part'] == null
          ? null
          : SummaryPart.fromJson(json['next_part']),
    );
  }

  /// One short line per thing practised; nothing for what was not used.
  List<String> get lines {
    String plural(int n, String word) => '$n $word${n == 1 ? '' : 's'}';
    return [
      if (dictationSentences > 0)
        'Dictation: ${plural(dictationSentences, 'sentence')}'
            '${dictationWordsTotal > 0 ? ', $dictationWordsRight of ${plural(dictationWordsTotal, 'word')} right' : ''}'
            '${dictationHints > 0 ? ', ${plural(dictationHints, 'hint')}' : ''}',
      if (shadowingSentences > 0)
        'Shadowing: ${plural(shadowingSentences, 'sentence')}',
      if (questionsAnswered > 0)
        'Questions: $questionsRight of $questionsAnswered right',
      if (lookups > 0)
        'Looked up: ${lookedUp.isNotEmpty ? lookedUp.join(', ') : plural(lookups, 'word')}',
      if (companionTurns > 0) 'Companion: ${plural(companionTurns, 'turn')}',
    ];
  }
}

final _uuidPattern = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);

String _uuid(Object? value) {
  if (value is! String || !_uuidPattern.hasMatch(value)) {
    throw const FormatException('Invalid id');
  }
  return value;
}

int _count(Object? value) {
  if (value == null) return 0;
  if (value is! int || value < 0) throw const FormatException('Invalid count');
  return value;
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}
