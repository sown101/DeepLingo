import 'dart:convert';

import '../../plan/domain/plan_models.dart';
import 'companion_models.dart';

/// Realtime voice companion events (ADR-022). The backend validates every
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
  const RealtimeHint(this.hints);
  final CompanionHints hints;
}

class RealtimeCorrection extends RealtimeEvent {
  const RealtimeCorrection(this.correction);
  final CompanionCorrection correction;
}

class RealtimeLookedUp extends RealtimeEvent {
  const RealtimeLookedUp(this.words);
  final List<LookedUpWord> words;
}

class RealtimeEnded extends RealtimeEvent {
  const RealtimeEnded({
    required this.reason,
    required this.remembered,
    this.followUps = const [],
  });
  final String reason;
  final bool remembered;
  final List<PlanItem> followUps;
}

class RealtimeError extends RealtimeEvent {
  const RealtimeError(this.code);
  final String code;
}

String? _str(Object? value) =>
    value is String && value.trim().isNotEmpty ? value : null;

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
  'authentication_required' => 'Sign in again to start.',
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
  'policy' =>
    'The conversation was stopped because a reply broke the practice rules.',
  'provider_closed' => 'The connection to the companion closed.',
  'invalid_audio' => 'The microphone sent audio we could not use.',
  _ => 'The conversation has ended.',
};
