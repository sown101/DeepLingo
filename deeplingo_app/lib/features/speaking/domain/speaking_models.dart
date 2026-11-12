import '../../../core/errors/app_failure.dart';

/// Learner-facing speaking-practice projections. Scores are server
/// practice estimates for display; nothing here is learner state.

enum FeedbackBand { excellent, good, fair, retry }

enum WordErrorType {
  none,
  mispronunciation,
  omission,
  insertion,
  unexpectedBreak,
  missingBreak,
  monotone,
  other,
}

const _errorTypes = {
  'none': WordErrorType.none,
  'mispronunciation': WordErrorType.mispronunciation,
  'omission': WordErrorType.omission,
  'insertion': WordErrorType.insertion,
  'unexpected_break': WordErrorType.unexpectedBreak,
  'missing_break': WordErrorType.missingBreak,
  'monotone': WordErrorType.monotone,
  'other': WordErrorType.other,
};

class SpeakingScores {
  const SpeakingScores({
    required this.pronunciation,
    required this.accuracy,
    required this.fluency,
    required this.completeness,
    this.prosody,
  });
  final double pronunciation;
  final double accuracy;
  final double fluency;
  final double completeness;
  final double? prosody;

  factory SpeakingScores.fromJson(Map<String, Object?> json) => SpeakingScores(
    pronunciation: _score(json['pronunciation']),
    accuracy: _score(json['accuracy']),
    fluency: _score(json['fluency']),
    completeness: _score(json['completeness']),
    prosody: json['prosody'] == null ? null : _score(json['prosody']),
  );
}

class SpeakingPhoneme {
  const SpeakingPhoneme(this.phoneme, this.accuracy);
  final String phoneme;
  final double accuracy;
}

class SpeakingWord {
  const SpeakingWord({
    required this.word,
    required this.accuracy,
    required this.errorType,
    this.phonemes = const [],
  });
  final String word;
  final double accuracy;
  final WordErrorType errorType;
  final List<SpeakingPhoneme> phonemes;
}

class ShadowingAssessment {
  const ShadowingAssessment({
    required this.segmentId,
    required this.referenceText,
    required this.recognizedText,
    required this.band,
    required this.scores,
    required this.words,
  });
  final String segmentId;
  final String referenceText;
  final String recognizedText;
  final FeedbackBand band;
  final SpeakingScores scores;
  final List<SpeakingWord> words;

  factory ShadowingAssessment.fromJson(Map<String, Object?> json) =>
      ShadowingAssessment(
        segmentId: _text(json, 'segment_id'),
        referenceText: _text(json, 'reference_text'),
        recognizedText: _text(json, 'recognized_text', allowEmpty: true),
        band: _band(json['band']),
        scores: SpeakingScores.fromJson(_object(json['scores'])),
        words: _list(json['words']).map((value) {
          final word = _object(value);
          return SpeakingWord(
            word: _text(word, 'word'),
            accuracy: _score(word['accuracy']),
            errorType: _errorTypes[word['error_type']] ??
                (throw const FormatException('Invalid error type')),
            phonemes: _list(word['phonemes']).map((item) {
              final phoneme = _object(item);
              return SpeakingPhoneme(
                _text(phoneme, 'phoneme'),
                _score(phoneme['accuracy']),
              );
            }).toList(growable: false),
          );
        }).toList(growable: false),
      );
}

T decodeSpeaking<T>(T Function() decode) {
  try {
    return decode();
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid speaking response');
  }
}

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}

List<Object?> _list(Object? value) {
  if (value is! List) throw const FormatException('Expected list');
  return value;
}

String _text(Map<String, Object?> json, String key, {bool allowEmpty = false}) {
  final value = json[key];
  if (value is! String || (!allowEmpty && value.trim().isEmpty)) {
    throw FormatException('Invalid $key');
  }
  return value;
}

double _score(Object? value) {
  if (value is! num || !value.isFinite || value < 0 || value > 100) {
    throw const FormatException('Invalid score');
  }
  return value.toDouble();
}

FeedbackBand _band(Object? value) => switch (value) {
  'excellent' => FeedbackBand.excellent,
  'good' => FeedbackBand.good,
  'fair' => FeedbackBand.fair,
  'retry' => FeedbackBand.retry,
  _ => throw const FormatException('Invalid band'),
};
