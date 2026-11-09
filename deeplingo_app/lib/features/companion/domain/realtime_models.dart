import 'dart:convert';

import '../../plan/domain/plan_models.dart';
import 'companion_models.dart';

/// Realtime voice companion events. The backend validates every
/// companion turn, hint and correction before it sends them; the client only
/// renders them. Malformed or unknown events are dropped, never shown.
sealed class RealtimeEvent {
  const RealtimeEvent();
}

class RealtimeReady extends RealtimeEvent {
  const RealtimeReady({required this.maxSeconds, required this.topic});
  final int maxSeconds;
  final String topic;
}

class RealtimeAudioFormat extends RealtimeEvent {
  const RealtimeAudioFormat(this.sampleRate);
  final int sampleRate;
}

enum RealtimeRole { learner, companion }

class RealtimeTranscript extends RealtimeEvent {
  const RealtimeTranscript(this.role, this.text);
  final RealtimeRole role;
  final String text;
}

class RealtimeTurnComplete extends RealtimeEvent {
  const RealtimeTurnComplete();
}

class RealtimeInterrupted extends RealtimeEvent {
  const RealtimeInterrupted();
}

class RealtimeHint extends RealtimeEvent {
  const RealtimeHint(this.hints, {this.level = 1});
  final CompanionHints hints;

  /// The server's help step: 1 question and words, 2 adds a frame, 3 adds a model answer.
  final int level;
}

class RealtimeIdea {
  const RealtimeIdea({required this.sentence, required this.explanation});
  final String sentence;
  final String explanation;
}

/// Things the learner could say (Ideas) or more natural ways to say it (Sound natural).
class RealtimeIdeas extends RealtimeEvent {
  const RealtimeIdeas(this.items, {required this.natural});
  final List<RealtimeIdea> items;
  final bool natural;
}

/// An AI-written rule behind the learner's sentence; never from a checked grammar entry.
class RealtimeGrammar extends RealtimeEvent {
  const RealtimeGrammar({required this.explanation, this.example});
  final String explanation;
  final String? example;
}

class RealtimeCorrection extends RealtimeEvent {
  const RealtimeCorrection(this.correction);
  final CompanionCorrection correction;
}

class RealtimeLookedUp extends RealtimeEvent {
  const RealtimeLookedUp(this.words);
  final List<LookedUpWord> words;
}

/// Counts and word names only: no speech, no score.
class SessionSummary {
  const SessionSummary({
    required this.spokenTurns,
    required this.corrections,
    required this.hints,
    required this.suggestions,
    required this.wordsToReuse,
    this.weakWords = const [],
    this.errorTypes = const [],
    this.grammarNotes = const [],
  });
  final int spokenTurns;
  final int corrections;
  final int hints;
  final int suggestions;
  final List<String> wordsToReuse;

  /// Words that sounded wrong: practice feedback only, no scores.
  final List<String> weakWords;

  /// Kinds of grammar mistake (codes like verb_tense), never the sentences.
  final List<String> errorTypes;
  final List<({String code, String note, String? example})> grammarNotes;
}

enum AnalysisStatus {
  queued,
  processing,
  projecting,
  completed,
  failed,
  expired,
  unavailable;

  bool get pending =>
      this == queued || this == processing || this == projecting;
}

/// Where the post-session word analysis can be read.
class AnalysisReference {
  const AnalysisReference({required this.sessionId, required this.status});
  final String sessionId;
  final AnalysisStatus status;
}

class RealtimeEnded extends RealtimeEvent {
  const RealtimeEnded({
    required this.reason,
    required this.remembered,
    this.followUps = const [],
    this.summary,
    this.analysis,
  });
  final String reason;
  final bool remembered;
  final List<PlanItem> followUps;
  final SessionSummary? summary;
  final AnalysisReference? analysis;
}

class RealtimeError extends RealtimeEvent {
  const RealtimeError(this.code);
  final String code;
}

String? _str(Object? value) =>
    value is String && value.trim().isNotEmpty ? value : null;

final _uuid = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
final _code = RegExp(r'^[a-z_]{1,32}$');

int? _count(Object? value) =>
    value is int && value >= 0 && value <= 1000 ? value : null;

List<String> _names(Object? value, {int limit = 6}) => [
  if (value is List)
    for (final word in value)
      if (word is String && word.trim().isNotEmpty && word.length <= 60) word,
].take(limit).toList();

/// A reference to the speaking-session analysis, or null when malformed.
AnalysisReference? parseAnalysisReference(Object? raw) {
  if (raw is! Map<String, Object?>) return null;
  final id = raw['session_id'];
  final status = AnalysisStatus.values.where((s) => s.name == raw['status']);
  return id is String && _uuid.hasMatch(id) && status.isNotEmpty
      ? AnalysisReference(sessionId: id, status: status.first)
      : null;
}

SessionSummary? parseSessionSummary(Object? raw) {
  if (raw is! Map<String, Object?>) return null;
  final spoken = _count(raw['spoken_turns']);
  final corrections = _count(raw['corrections']);
  final hints = _count(raw['hints']);
  final suggestions = _count(raw['suggestions']);
  final words = raw['words_to_reuse'];
  if (spoken == null ||
      corrections == null ||
      hints == null ||
      suggestions == null ||
      words is! List) {
    return null;
  }
  final kinds = raw['error_types'];
  final notes = raw['grammar_notes'];
  return SessionSummary(
    spokenTurns: spoken,
    corrections: corrections,
    hints: hints,
    suggestions: suggestions,
    wordsToReuse: _names(words),
    weakWords: _names(raw['weak_words']),
    errorTypes: [
      if (kinds is List)
        for (final kind in kinds)
          if (kind is String && _code.hasMatch(kind)) kind,
    ].take(6).toList(),
    grammarNotes: [
      if (notes is List)
        for (final entry in notes)
          if (entry is Map<String, Object?> &&
              entry['code'] is String &&
              _code.hasMatch(entry['code'] as String) &&
              _str(entry['note']) != null &&
              (entry['note'] as String).trim().length <= 300)
            (
              code: entry['code'] as String,
              note: (entry['note'] as String).trim(),
              example: switch (_str(entry['example'])) {
                final example? when example.length <= 120 => example,
                _ => null,
              },
            ),
    ].take(3).toList(),
  );
}

RealtimeEvent? parseRealtimeEvent(String raw) {
  final Object? decoded;
  try {
    decoded = jsonDecode(raw);
  } on FormatException {
    return null;
  }
  if (decoded is! Map<String, Object?>) return null;
  final json = decoded;
  try {
    switch (json['type']) {
      case 'ready':
        final seconds = json['max_seconds'];
        final topic = _str(json['topic']);
        return seconds is int && topic != null
            ? RealtimeReady(maxSeconds: seconds, topic: topic)
            : null;
      case 'audio_format':
        final rate = json['sample_rate'];
        return rate is int && rate >= 8000 && rate <= 48000
            ? RealtimeAudioFormat(rate)
            : null;
      case 'transcript':
        final role = switch (json['role']) {
          'learner' => RealtimeRole.learner,
          'companion' => RealtimeRole.companion,
          _ => null,
        };
        final text = json['text'];
        return role != null && text is String
            ? RealtimeTranscript(role, text)
            : null;
      case 'turn_complete':
        return const RealtimeTurnComplete();
      case 'interrupted':
        return const RealtimeInterrupted();
      case 'hint':
        final items = json['items'];
        return RealtimeHint(
          level: switch (json['level']) {
            2 => 2,
            3 => 3,
            _ => 1,
          },
          CompanionHints(
            question: _str(json['question']),
            frame: _str(json['frame']),
            frameReason: _str(json['frame_reason']),
            modelSentence: _str(json['model_sentence']),
            items: [
              if (items is List)
                for (final item in items)
                  if (item is Map<String, Object?> &&
                      _str(item['id']) != null &&
                      _str(item['text']) != null)
                    CompanionItem.fromJson(item),
            ],
          ),
        );
      case 'suggestions' || 'natural':
        final raw = json['items'];
        final ideas = <RealtimeIdea>[
          if (raw is List)
            for (final item in raw)
              if (item is Map<String, Object?> &&
                  _str(item['sentence']) != null &&
                  _str(item['explanation']) != null)
                RealtimeIdea(
                  sentence: item['sentence'] as String,
                  explanation: item['explanation'] as String,
                ),
        ].take(3).toList();
        return ideas.isEmpty
            ? null
            : RealtimeIdeas(ideas, natural: json['type'] == 'natural');
      case 'grammar':
        final explanation = _str(json['explanation']);
        final example = _str(json['example']);
        return explanation != null &&
                explanation.length <= 600 &&
                (example == null || example.length <= 300)
            ? RealtimeGrammar(explanation: explanation, example: example)
            : null;
      case 'correction':
        final quote = _str(json['quote']);
        final suggestion = _str(json['suggestion']);
        final note = _str(json['note']);
        return quote != null && suggestion != null && note != null
            ? RealtimeCorrection(
                CompanionCorrection(
                  quote: quote,
                  suggestion: suggestion,
                  note: note,
                ),
              )
            : null;
      case 'looked_up':
        final word = _str(json['word']);
        final entries = json['entries'];
        if (word == null || entries is! List) return null;
        final words = <LookedUpWord>[];
        for (final entry in entries) {
          if (entry is! Map<String, Object?>) continue;
          try {
            words.add(LookedUpWord.fromJson({...entry, 'word': word}));
          } on Object {
            // A broken entry is skipped; the others are still dictionary text.
          }
        }
        return words.isEmpty ? null : RealtimeLookedUp(words);
      case 'ended':
        final followUps = <PlanItem>[];
        final raw = json['follow_ups'];
        if (raw is List) {
          try {
            for (final item in raw) {
              followUps.add(PlanItem.fromJson(item as Map<String, Object?>));
            }
          } on Object {
            followUps.clear();
          }
        }
        return RealtimeEnded(
          reason: _str(json['reason']) ?? 'ended',
          remembered: json['remembered'] == true,
          followUps: followUps,
          summary: parseSessionSummary(json['summary']),
          analysis: parseAnalysisReference(json['analysis']),
        );
      case 'error':
        return RealtimeError(_str(json['code']) ?? 'realtime_error');
      default:
        return null;
    }
  } on Object {
    return null;
  }
}

/// `https://host/api/v1/v3` -> `wss://host/api/v1/v3/learner/me/companion/realtime`.
Uri realtimeUri(Uri apiBase) {
  final path = apiBase.path.replaceFirst(RegExp(r'/$'), '');
  return apiBase.replace(
    scheme: apiBase.scheme == 'http' ? 'ws' : 'wss',
    path: '$path/learner/me/companion/realtime',
    query: null,
  );
}

String realtimeFailureMessage(String code) => switch (code) {
  'realtime_not_available' =>
    'Reflex practice is not open for this account yet.',
  'realtime_limit' => "You have reached today's reflex practice time. Try the regular conversation.",
  'realtime_budget_exhausted' => 'The Live budget is exhausted or reserved. Contact the project owner to continue.',
  'authentication_required' => 'Sign in again to start.',
  'voice_consent_required' =>
    'Allow voice processing in Profile to talk with the agent.',
  'companion_topic_not_found' =>
    'That topic is no longer in your notebooks. Choose another.',
  'companion_video_not_found' => 'This video is no longer in your Library.',
  'companion_video_not_ready' =>
    'This video is not ready for conversation yet.',
  'companion_no_items' =>
    'Watch and prepare a video first, then come back to practise.',
  'language_profile_required' => 'Choose your learning language first.',
  'microphone_denied' => 'Allow microphone access to practise speaking.',
  'microphone_unavailable' => 'No microphone is available on this device.',
  _ =>
    'Reflex practice is unavailable right now. Try the regular conversation.',
};

String realtimeEndMessage(String reason) => switch (reason) {
  'learner_ended' => 'You ended the conversation.',
  'time_limit' => 'Time is up for this conversation.',
  'budget' => 'This Live session reached its reserved budget limit.',
  'policy' =>
    'The conversation was stopped because a reply broke the practice rules.',
  'provider_closed' => 'The connection to the companion closed.',
  'invalid_audio' => 'The microphone sent audio we could not use.',
  _ => 'The conversation has ended.',
};
