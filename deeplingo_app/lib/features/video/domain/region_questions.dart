/// Comprehension practice about the study part. The server sends the questions without their
/// answers and checks the chosen option; nothing here is a score.
enum QuestionsState {
  noRegion,
  notPrepared,
  preparing,
  ready,
  none,
  unavailable;

  static QuestionsState parse(Object? value) => switch (value) {
    'no_region' => noRegion,
    'not_prepared' => notPrepared,
    'preparing' => preparing,
    'ready' => ready,
    'none' => none,
    'unavailable' => unavailable,
    _ => throw const FormatException('Invalid questions status'),
  };
}

class RegionQuestion {
  const RegionQuestion({
    required this.id,
    required this.position,
    required this.question,
    required this.options,
  });
  final String id;
  final int position;
  final String question;
  final List<String> options;
}

class RegionQuestions {
  const RegionQuestions({required this.status, required this.questions});
  final QuestionsState status;
  final List<RegionQuestion> questions;

  factory RegionQuestions.fromJson(Object? raw) {
    final json = _object(raw);
    final status = QuestionsState.parse(json['status']);
    final list = json['questions'];
    if (list is! List) throw const FormatException('Invalid questions');
    final questions = [
      for (final item in list)
        () {
          final q = _object(item);
          final options = q['options'];
          final position = q['position'];
          if (options is! List || options.length != 4 || position is! int) {
            throw const FormatException('Invalid question');
          }
          return RegionQuestion(
            id: _uuid(q['id']),
            position: position,
            question: _text(q['question']),
            options: [for (final option in options) _text(option)],
          );
        }(),
    ];
    if (status != QuestionsState.ready && questions.isNotEmpty) {
      throw const FormatException('Questions without a ready status');
    }
    questions.sort((a, b) => a.position.compareTo(b.position));
    return RegionQuestions(status: status, questions: questions);
  }
}

/// The server's check of one chosen option, with where the answer is in the video.
class QuestionAnswer {
  const QuestionAnswer({
    required this.questionId,
    required this.selectedOption,
    required this.correct,
    required this.correctIndex,
    required this.evidenceSegmentId,
    required this.evidenceQuote,
    required this.explanation,
  });
  final String questionId;
  final int selectedOption;
  final bool correct;
  final int correctIndex;
  final String evidenceSegmentId;
  final String evidenceQuote;
  final String explanation;

  /// An answer to a different question is never applied to this one.
  factory QuestionAnswer.fromJson(Object? raw, String questionId) {
    final json = _object(raw);
    final id = _uuid(json['question_id']);
    final correct = json['correct'];
    if (id.toLowerCase() != questionId.toLowerCase() || correct is! bool) {
      throw const FormatException('Wrong question');
    }
    return QuestionAnswer(
      questionId: id,
      selectedOption: _option(json['selected_option']),
      correct: correct,
      correctIndex: _option(json['correct_index']),
      evidenceSegmentId: _uuid(json['evidence_segment_id']),
      evidenceQuote: _text(json['evidence_quote']),
      explanation: _text(json['explanation']),
    );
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

String _text(Object? value) {
  if (value is! String || value.trim().isEmpty) {
    throw const FormatException('Invalid text');
  }
  return value;
}

int _option(Object? value) {
  if (value is! int || value < 0 || value > 3) {
    throw const FormatException('Invalid option');
  }
  return value;
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}
