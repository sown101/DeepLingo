import 'dart:math';

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Invalid grammar response');
  return Map<String, Object?>.from(value);
}

String _text(Object? value, {int? max}) {
  if (value is! String ||
      value.isEmpty ||
      (max != null && value.length > max)) {
    throw const FormatException('Invalid grammar text');
  }
  return value;
}

List<T> _list<T>(Object? value, T Function(Object?) parse) {
  if (value is! List) throw const FormatException('Invalid grammar list');
  return value.map(parse).toList();
}

int _count(Object? value) {
  if (value is! int || value < 0) {
    throw const FormatException('Invalid grammar count');
  }
  return value;
}

void _unique(Iterable<String> keys) {
  if (keys.toSet().length != keys.length) {
    throw const FormatException('Duplicate grammar identity');
  }
}

class GrammarOption {
  const GrammarOption(this.id, this.text);
  final String id;
  final String text;
  factory GrammarOption.parse(Object? value) {
    final raw = _object(value);
    return GrammarOption(_text(raw['id'], max: 20), _text(raw['text']));
  }
}

class GrammarQuestion {
  const GrammarQuestion(this.id, this.grammarKey, this.prompt, this.options);
  final String id;
  final String grammarKey;
  final String prompt;
  final List<GrammarOption> options;
  factory GrammarQuestion.parse(Object? value) {
    final raw = _object(value);
    final options = _list(raw['options'], GrammarOption.parse);
    if (options.length != 4) {
      throw const FormatException('Invalid grammar options');
    }
    _unique(options.map((o) => o.id));
    return GrammarQuestion(
      _text(raw['id'], max: 120),
      _text(raw['grammar_key']),
      _text(raw['prompt']),
      options,
    );
  }
}

class GrammarTopic {
  const GrammarTopic(this.key, this.title);
  final String key;
  final String title;
  factory GrammarTopic.parse(Object? value) {
    final raw = _object(value);
    return GrammarTopic(_text(raw['key']), _text(raw['title']));
  }
}

class GrammarLesson {
  const GrammarLesson(this.summary, this.rules, this.examples, this.mistakes);

  final String summary;
  final List<String> rules;
  final List<({String text, String meaning})> examples;
  final List<({String wrong, String right, String why})> mistakes;

  factory GrammarLesson.parse(Object? value) {
    final raw = _object(value);
    return GrammarLesson(
      _text(raw['summary']),
      _list(raw['rules'], _text),
      _list(raw['examples'], (value) {
        final example = _object(value);
        return (
          text: _text(example['text']),
          meaning: _text(example['meaning']),
        );
      }),
      _list(raw['mistakes'] ?? [], (value) {
        final mistake = _object(value);
        return (
          wrong: _text(mistake['wrong']),
          right: _text(mistake['right']),
          why: _text(mistake['why']),
        );
      }),
    );
  }
}

class GrammarPoint {
  const GrammarPoint(
    this.key,
    this.title,
    this.topicKey,
    this.correctCount,
    this.incorrectCount, {
    this.lesson,
  });
  final String key;
  final String title;
  final String topicKey;
  final int correctCount;
  final int incorrectCount;
  final GrammarLesson? lesson;
  factory GrammarPoint.parse(Object? value) {
    final raw = _object(value);
    return GrammarPoint(
      _text(raw['key']),
      _text(raw['title']),
      _text(raw['topic_key']),
      _count(raw['correct_count']),
      _count(raw['incorrect_count']),
      lesson: raw['lesson'] == null ? null : GrammarLesson.parse(raw['lesson']),
    );
  }
}

class GrammarCatalog {
  const GrammarCatalog(
    this.language,
    this.supportLanguage,
    this.levels,
    this.bankHash,
    this.topics,
    this.points,
    this.questions,
  );
  final String language;
  final String supportLanguage;
  final List<String> levels;
  final String? bankHash;
  final List<GrammarTopic> topics;
  final List<GrammarPoint> points;
  final List<GrammarQuestion> questions;
  bool get available => supportLanguage == 'vi' && levels.isNotEmpty;
  factory GrammarCatalog.parse(Object? value, {required bool withQuestions}) {
    final raw = _object(value);
    final levels = _list(raw['levels'], _text);
    final hash = raw['bank_hash'];
    if (hash != null &&
        (hash is! String || !RegExp(r'^[0-9a-f]{64}$').hasMatch(hash))) {
      throw const FormatException('Invalid grammar bank hash');
    }
    if (levels.isNotEmpty && hash == null) {
      throw const FormatException('Missing grammar bank hash');
    }
    final topics = _list(raw['topics'], GrammarTopic.parse);
    final points = _list(raw['points'], GrammarPoint.parse);
    final questions = _list(raw['questions'], GrammarQuestion.parse);
    _unique(levels);
    _unique(topics.map((t) => t.key));
    _unique(points.map((p) => p.key));
    _unique(questions.map((q) => q.id));
    if (!withQuestions && questions.isNotEmpty) {
      throw const FormatException(
        'Catalog must not deliver questions without a level',
      );
    }
    if (points.any((p) => !topics.any((t) => t.key == p.topicKey)) ||
        questions.any((q) => !points.any((p) => p.key == q.grammarKey))) {
      throw const FormatException('Invalid grammar references');
    }
    return GrammarCatalog(
      _text(raw['language']),
      _text(raw['support_language']),
      levels,
      hash as String?,
      topics,
      points,
      questions,
    );
  }
}

/// Immutable selectors for one answer. Reuse the same instance on every retry.
class GrammarAnswer {
  const GrammarAnswer({
    required this.questionId,
    required this.selectedOptionId,
    required this.attemptId,
    required this.bankHash,
  });
  factory GrammarAnswer.prepare(
    GrammarQuestion question,
    String selectedOptionId,
    String bankHash,
  ) {
    if (!question.options.any((o) => o.id == selectedOptionId)) {
      throw const FormatException('Invalid grammar selection');
    }
    final random = Random.secure();
    final bytes = List.generate(16, (_) => random.nextInt(256));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    final hex = bytes.map((v) => v.toRadixString(16).padLeft(2, '0')).join();
    final id =
        '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
    return GrammarAnswer(
      questionId: question.id,
      selectedOptionId: selectedOptionId,
      attemptId: id,
      bankHash: bankHash,
    );
  }
  final String questionId;
  final String selectedOptionId;
  final String attemptId;
  final String bankHash;
  Map<String, String> toJson() => {
    'question_id': questionId,
    'selected_option_id': selectedOptionId,
    'attempt_id': attemptId,
    'bank_hash': bankHash,
  };
}

class GrammarGrade {
  const GrammarGrade(this.isCorrect, this.correctOptionId, this.explanation);
  final bool isCorrect;
  final String correctOptionId;
  final String explanation;
  factory GrammarGrade.parse(
    Object? value,
    GrammarAnswer answer,
    GrammarQuestion question,
  ) {
    final raw = _object(value);
    if (raw['attempt_id'] != answer.attemptId ||
        raw['question_id'] != answer.questionId ||
        raw['is_correct'] is! bool ||
        !question.options.any((o) => o.id == raw['correct_option_id'])) {
      throw const FormatException('Invalid grammar grade');
    }
    return GrammarGrade(
      raw['is_correct'] as bool,
      raw['correct_option_id'] as String,
      _text(raw['explanation']),
    );
  }
}

enum GrammarConflict { attempt, bank }

class GrammarAnswerConflict implements Exception {
  const GrammarAnswerConflict(this.kind);
  final GrammarConflict kind;
}
