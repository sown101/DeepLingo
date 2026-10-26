import '../../../core/errors/app_failure.dart';

/// Learner-facing speaking-practice projections (ADR-014). Scores are server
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

class JamTopic {
  const JamTopic({required this.id, required this.category, required this.title});
  final String id;
  final String category;
  final String title;
}

class JamHint {
  const JamHint({
    required this.id,
    required this.text,
    required this.kind,
    required this.source,
    this.meaning,
    this.tip,
    this.example,
  });
  final String id;
  final String text;
  final String kind;
  final String source;
  final String? meaning;
  final String? tip;
  final String? example;
}

class JamPhrase {
  const JamPhrase(this.text, this.meaning);
  final String text;
  final String meaning;
}

class JamSession {
  const JamSession({
    required this.ticket,
    required this.languageCode,
    required this.supportLanguageCode,
    required this.topicId,
    required this.topicTitle,
    required this.prompt,
    required this.ideaStarters,
    required this.hints,
    required this.extraPhrases,
    required this.durationSeconds,
    required this.chunkSeconds,
  });
  final String ticket;
  final String languageCode;
  final String supportLanguageCode;
  final String topicId;
  final String topicTitle;
  final String prompt;
  final List<String> ideaStarters;
  final List<JamHint> hints;
  final List<JamPhrase> extraPhrases;
  final int durationSeconds;
  final int chunkSeconds;

  factory JamSession.fromJson(Map<String, Object?> json) {
    final topic = _object(json['topic']);
    final duration = _int(json['duration_seconds']);
    final chunk = _int(json['chunk_seconds']);
    if (duration < 10 || duration > 180 || chunk < 2 || chunk > 12) {
      throw const FormatException('Invalid JAM timing');
    }
    _oneOf(json['hint_source'], const {'coach', 'basic'});
    return JamSession(
      ticket: _text(json, 'ticket'),
      languageCode: _text(json, 'language_code'),
      supportLanguageCode: _text(json, 'support_language_code'),
      topicId: _text(topic, 'id'),
      topicTitle: _text(topic, 'title'),
      prompt: _text(topic, 'prompt'),
      ideaStarters: _strings(topic['idea_starters']),
      hints: _list(json['hints']).map((value) {
        final hint = _object(value);
        return JamHint(
          id: _text(hint, 'id'),
          text: _text(hint, 'text'),
          kind: _text(hint, 'kind'),
          source: _oneOf(hint['source'], const {'practiced', 'from_video'}),
          meaning: _optionalText(hint, 'meaning'),
          tip: _optionalText(hint, 'tip'),
          example: _optionalText(hint, 'example'),
        );
      }).toList(growable: false),
      extraPhrases: _list(json['extra_phrases']).map((value) {
        final phrase = _object(value);
        return JamPhrase(_text(phrase, 'text'), _text(phrase, 'meaning'));
      }).toList(growable: false),
      durationSeconds: duration,
      chunkSeconds: chunk,
    );
  }
}

class JamLiveResult {
  const JamLiveResult({
    required this.sequence,
    required this.text,
    required this.usedHintIds,
    required this.suggestedHintIds,
  });
  final int sequence;
  final String text;
  final List<String> usedHintIds;
  final List<String> suggestedHintIds;

  factory JamLiveResult.fromJson(
    Map<String, Object?> json, {
    required int expectedSequence,
    required Set<String> hintIds,
  }) {
    final sequence = _int(json['sequence']);
    final used = _strings(json['used_hint_ids']);
    final suggested = _strings(json['suggested_hint_ids']);
    if (sequence != expectedSequence ||
        [...used, ...suggested].any((id) => !hintIds.contains(id))) {
      throw const FormatException('Mismatched JAM live result');
    }
    return JamLiveResult(
      sequence: sequence,
      text: _text(json, 'text', allowEmpty: true),
      usedHintIds: used,
      suggestedHintIds: suggested,
    );
  }
}

class JamCorrection {
  const JamCorrection(this.quote, this.better, this.explanation, this.kind);
  final String quote;
  final String better;
  final String explanation;
  final String kind;
}

class JamMissedOpportunity {
  const JamMissedOpportunity(this.hintId, this.text, this.example);
  final String hintId;
  final String text;
  final String example;
}

class JamReport {
  const JamReport({
    required this.transcript,
    required this.speechMs,
    required this.wordCount,
    required this.wordsPerMinute,
    required this.fillerCount,
    required this.longPauseCount,
    required this.usedHintIds,
    required this.hintCount,
    required this.feedbackReady,
    required this.summary,
    required this.strengths,
    required this.corrections,
    required this.missedOpportunities,
    required this.onTopic,
    required this.pronunciationBand,
    required this.pronunciation,
    required this.weakWords,
  });
  final String transcript;
  final int speechMs;
  final int wordCount;
  final int? wordsPerMinute;
  final int fillerCount;
  final int longPauseCount;
  final List<String> usedHintIds;
  final int hintCount;
  final bool feedbackReady;
  final String? summary;
  final List<String> strengths;
  final List<JamCorrection> corrections;
  final List<JamMissedOpportunity> missedOpportunities;
  final bool? onTopic;
  final FeedbackBand? pronunciationBand;
  final SpeakingScores? pronunciation;
  final List<String> weakWords;

  factory JamReport.fromJson(Map<String, Object?> json) {
    final metrics = _object(json['metrics']);
    final pronunciation = json['pronunciation'] == null
        ? null
        : _object(json['pronunciation']);
    final onTopic = json['on_topic'];
    if (onTopic != null && onTopic is! bool) {
      throw const FormatException('Invalid on_topic');
    }
    return JamReport(
      transcript: _text(json, 'transcript'),
      speechMs: _int(metrics['speech_ms']),
      wordCount: _int(metrics['word_count']),
      wordsPerMinute: metrics['words_per_minute'] == null
          ? null
          : _int(metrics['words_per_minute']),
      fillerCount: _int(metrics['filler_count']),
      longPauseCount: _int(metrics['long_pause_count']),
      usedHintIds: _strings(json['used_hint_ids']),
      hintCount: _int(json['hint_count']),
      feedbackReady:
          _oneOf(json['feedback_status'], const {'ready', 'unavailable'}) ==
          'ready',
      summary: _optionalText(json, 'summary'),
      strengths: _strings(json['strengths']),
      corrections: _list(json['corrections']).map((value) {
        final item = _object(value);
        return JamCorrection(
          _text(item, 'quote'),
          _text(item, 'better'),
          _text(item, 'explanation'),
          _oneOf(item['kind'], const {'grammar', 'vocabulary', 'naturalness'}),
        );
      }).toList(growable: false),
      missedOpportunities: _list(json['missed_opportunities']).map((value) {
        final item = _object(value);
        return JamMissedOpportunity(
          _text(item, 'hint_id'),
          _text(item, 'text'),
          _text(item, 'example'),
        );
      }).toList(growable: false),
      onTopic: onTopic as bool?,
      pronunciationBand: pronunciation == null ? null : _band(pronunciation['band']),
      pronunciation: pronunciation == null
          ? null
          : SpeakingScores.fromJson(_object(pronunciation['scores'])),
      weakWords: pronunciation == null ? const [] : _strings(pronunciation['weak_words']),
    );
  }
}

List<JamTopic> decodeJamTopics(Object? value) => _list(
  _object(value)['topics'],
).map((item) {
  final topic = _object(item);
  return JamTopic(
    id: _text(topic, 'id'),
    category: _text(topic, 'category'),
    title: _text(topic, 'title'),
  );
}).toList(growable: false);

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

List<String> _strings(Object? value) => _list(value).map((item) {
  if (item is! String || item.trim().isEmpty) {
    throw const FormatException('Expected text');
  }
  return item;
}).toList(growable: false);

String _text(Map<String, Object?> json, String key, {bool allowEmpty = false}) {
  final value = json[key];
  if (value is! String || (!allowEmpty && value.trim().isEmpty)) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String? _optionalText(Map<String, Object?> json, String key) =>
    json[key] == null ? null : _text(json, key);

int _int(Object? value) {
  if (value is! int || value < 0) throw const FormatException('Invalid int');
  return value;
}

double _score(Object? value) {
  if (value is! num || !value.isFinite || value < 0 || value > 100) {
    throw const FormatException('Invalid score');
  }
  return value.toDouble();
}

String _oneOf(Object? value, Set<String> allowed) {
  if (value is! String || !allowed.contains(value)) {
    throw const FormatException('Unexpected value');
  }
  return value;
}

FeedbackBand _band(Object? value) => switch (value) {
  'excellent' => FeedbackBand.excellent,
  'good' => FeedbackBand.good,
  'fair' => FeedbackBand.fair,
  'retry' => FeedbackBand.retry,
  _ => throw const FormatException('Invalid band'),
};
