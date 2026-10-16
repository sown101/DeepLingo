import 'dart:convert';
import 'dart:typed_data';

import '../../../core/errors/app_failure.dart';
import '../../plan/domain/plan_models.dart';

/// Voice companion turn (ADR-018). Practice only: the backend builds the
/// context, validates the model turn and returns text, hints and reply audio.
/// Nothing here is learner state, and the client never decides correctness.
enum CompanionEntry { video, review, home }

enum CompanionNext { continueTalk, retry, close }

/// ask: the learner has not decided about companion memory yet.
enum MemoryStatus { ask, on, off }

class CompanionItem {
  const CompanionItem({required this.id, required this.text, this.meaning});
  final String id;
  final String text;
  final String? meaning;

  factory CompanionItem.fromJson(Map<String, Object?> json) => CompanionItem(
    id: _text(json, 'id'),
    text: _text(json, 'text'),
    meaning: _optionalText(json, 'meaning'),
  );
}

class CompanionHints {
  const CompanionHints({
    this.question,
    this.items = const [],
    this.frame,
    this.frameReason,
    this.modelSentence,
  });
  final String? question;
  final List<CompanionItem> items;
  final String? frame;
  final String? frameReason;
  final String? modelSentence;

  /// Number of ladder levels that have content (question, items, frame, model).
  int get levels => [
    question != null,
    items.isNotEmpty,
    frame != null,
    modelSentence != null,
  ].where((value) => value).length;
}

class CompanionCorrection {
  const CompanionCorrection({
    required this.quote,
    required this.suggestion,
    required this.note,
  });
  final String quote;
  final String suggestion;
  final String note;
}

class CompanionAudio {
  const CompanionAudio({required this.mimeType, required this.bytes});
  final String mimeType;
  final Uint8List bytes;
}

/// A word the companion looked up (ADR-021 G2): dictionary text with its
/// source, never model-written.
class LookedUpWord {
  const LookedUpWord({
    required this.word,
    required this.headword,
    required this.senses,
    this.sourceName,
    this.sourceLicense,
  });
  final String word;
  final String headword;
  final List<({String text, String? partOfSpeech})> senses;
  final String? sourceName;
  final String? sourceLicense;

  factory LookedUpWord.fromJson(Map<String, Object?> json) {
    final senses = json['senses'];
    if (senses is! List || senses.isEmpty) {
      throw const FormatException('Invalid senses');
    }
    return LookedUpWord(
      word: _text(json, 'word'),
      headword: _text(json, 'headword'),
      senses: [
        for (final raw in senses)
          (
            text: _text(_object(raw), 'text'),
            partOfSpeech: _optionalText(_object(raw), 'part_of_speech'),
          ),
      ],
      sourceName: _optionalText(json, 'source_name'),
      sourceLicense: _optionalText(json, 'source_license'),
    );
  }
}

class CompanionTurn {
  const CompanionTurn({
    required this.sessionTicket,
    required this.turn,
    required this.maxTurns,
    required this.finished,
    required this.languageCode,
    required this.supportLanguageCode,
    required this.entry,
    required this.topic,
    required this.reply,
    required this.replySupport,
    required this.hints,
    required this.usedItems,
    required this.next,
    this.libraryItemId,
    this.learnerTranscript,
    this.correction,
    this.audio,
    this.memoryStatus = MemoryStatus.off,
    this.lookedUp = const [],
    this.memoryUsed = const [],
    this.followUps = const [],
  });

  final String? sessionTicket;
  final int turn;
  final int maxTurns;
  final bool finished;
  final String languageCode;
  final String supportLanguageCode;
  final CompanionEntry entry;
  final String? libraryItemId;
  final String topic;
  final String? learnerTranscript;
  final String reply;
  final String replySupport;
  final CompanionHints hints;
  final CompanionCorrection? correction;
  final List<CompanionItem> usedItems;
  final CompanionNext next;
  final CompanionAudio? audio;
  final MemoryStatus memoryStatus;
  final List<LookedUpWord> lookedUp;

  /// Notes the companion read for this conversation (ADR-021 G3); opening
  /// turn only.
  final List<({String id, MemoryKind kind, String text})> memoryUsed;

  /// Next steps added to today's plan when the conversation ended
  /// (ADR-021 G4).
  final List<PlanItem> followUps;

  factory CompanionTurn.fromJson(Map<String, Object?> json) {
    final finished = json['finished'];
    if (finished is! bool) throw const FormatException('Invalid finished');
    final ticket = _optionalText(json, 'session_ticket');
    if (finished == (ticket != null)) {
      throw const FormatException('Invalid session state');
    }
    final turn = _int(json, 'turn');
    final maxTurns = _int(json, 'max_turns');
    if (maxTurns == 0 || turn > maxTurns) {
      throw const FormatException('Invalid turn');
    }
    final libraryItemId = _optionalText(json, 'library_item_id');
    if (libraryItemId != null && !_uuid.hasMatch(libraryItemId)) {
      throw const FormatException('Invalid library item');
    }
    final hints = _object(json['hints']);
    final frame = hints['frame'] == null ? null : _object(hints['frame']);
    final correction = json['correction'] == null
        ? null
        : _object(json['correction']);
    final audioStatus = json['audio_status'];
    final audioJson = json['audio'] == null ? null : _object(json['audio']);
    if (audioStatus != 'ready' && audioStatus != 'unavailable') {
      throw const FormatException('Invalid audio status');
    }
    if ((audioStatus == 'ready') != (audioJson != null)) {
      throw const FormatException('Invalid audio');
    }
    CompanionAudio? audio;
    if (audioJson != null) {
      final mime = _text(audioJson, 'mime_type');
      if (!_audioTypes.contains(mime)) {
        throw const FormatException('Invalid audio type');
      }
      audio = CompanionAudio(
        mimeType: mime,
        bytes: base64Decode(_text(audioJson, 'base64')),
      );
    }
    return CompanionTurn(
      sessionTicket: ticket,
      turn: turn,
      maxTurns: maxTurns,
      finished: finished,
      languageCode: _text(json, 'language_code'),
      supportLanguageCode: _text(json, 'support_language_code'),
      entry: switch (json['entry']) {
        'video' => CompanionEntry.video,
        'review' => CompanionEntry.review,
        'home' => CompanionEntry.home,
        _ => throw const FormatException('Invalid entry'),
      },
      libraryItemId: libraryItemId,
      topic: _text(json, 'topic'),
      learnerTranscript: _optionalText(json, 'learner_transcript'),
      reply: _text(json, 'reply'),
      replySupport: _text(json, 'reply_support'),
      hints: CompanionHints(
        question: _optionalText(hints, 'question'),
        items: _items(hints['items']),
        frame: frame == null ? null : _text(frame, 'frame'),
        frameReason: frame == null ? null : _text(frame, 'reason'),
        modelSentence: _optionalText(hints, 'model_sentence'),
      ),
      correction: correction == null
          ? null
          : CompanionCorrection(
              quote: _text(correction, 'quote'),
              suggestion: _text(correction, 'suggestion'),
              note: _text(correction, 'note'),
            ),
      usedItems: _items(json['used_items']),
      next: switch (json['next']) {
        'continue' => CompanionNext.continueTalk,
        'retry' => CompanionNext.retry,
        'close' => CompanionNext.close,
        _ => throw const FormatException('Invalid next'),
      },
      audio: audio,
      // Phase-1 backends omit memory: treat it as off.
      memoryStatus: json['memory_status'] == null
          ? MemoryStatus.off
          : _memoryStatus(json['memory_status']),
      // Older backends omit looked_up (before ADR-021 G2): no lookups.
      lookedUp: json['looked_up'] == null
          ? const []
          : _lookedUp(json['looked_up']),
      memoryUsed: json['memory_used'] == null
          ? const []
          : _memoryUsed(json['memory_used']),
      followUps: json['follow_ups'] == null
          ? const []
          : [
              for (final item in json['follow_ups']! as List)
                PlanItem.fromJson(_object(item)),
            ],
    );
  }
}

enum MemoryKind {
  interest,
  recurringError,
  practisedItem,
  preference,
  sessionSummary,
}

class MemoryNote {
  const MemoryNote({
    required this.id,
    required this.languageCode,
    required this.kind,
    required this.text,
    required this.usageCount,
    this.exampleQuote,
  });

  final String id;
  final String languageCode;
  final MemoryKind kind;
  final String text;
  final String? exampleQuote;
  final int usageCount;
}

/// What the companion remembers (ADR-018 phase 2); learner-owned.
class CompanionMemory {
  const CompanionMemory({required this.status, this.notes = const []});
  final MemoryStatus status;
  final List<MemoryNote> notes;

  factory CompanionMemory.fromJson(Map<String, Object?> json) {
    final status = _memoryStatus(json['status']);
    final raw = json['notes'];
    if (raw is! List) throw const FormatException('Invalid notes');
    final notes = [
      for (final item in raw)
        () {
          final note = _object(item);
          final id = _text(note, 'id');
          if (!_uuid.hasMatch(id)) {
            throw const FormatException('Invalid note id');
          }
          return MemoryNote(
            id: id,
            languageCode: _text(note, 'language_code'),
            kind: _memoryKind(note['kind']),
            text: _text(note, 'text'),
            exampleQuote: _optionalText(note, 'example_quote'),
            usageCount: _int(note, 'usage_count'),
          );
        }(),
    ];
    if (status != MemoryStatus.on && notes.isNotEmpty) {
      throw const FormatException('Memory notes without consent');
    }
    return CompanionMemory(status: status, notes: notes);
  }
}

CompanionMemory decodeCompanionMemory(Object? value) {
  try {
    if (value is! Map) throw const FormatException('Expected object');
    return CompanionMemory.fromJson(Map<String, Object?>.from(value));
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid companion memory response');
  }
}

MemoryStatus _memoryStatus(Object? value) => switch (value) {
  'ask' => MemoryStatus.ask,
  'on' => MemoryStatus.on,
  'off' => MemoryStatus.off,
  _ => throw const FormatException('Invalid memory status'),
};

CompanionTurn decodeCompanionTurn(Object? value) {
  try {
    if (value is! Map) throw const FormatException('Expected object');
    return CompanionTurn.fromJson(Map<String, Object?>.from(value));
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid companion response');
  }
}

final _uuid = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
const _audioTypes = {'audio/mpeg', 'audio/wav', 'audio/ogg'};

Map<String, Object?> _object(Object? value) {
  if (value is! Map) throw const FormatException('Expected object');
  return Map<String, Object?>.from(value);
}

MemoryKind _memoryKind(Object? value) => switch (value) {
  'interest' => MemoryKind.interest,
  'recurring_error' => MemoryKind.recurringError,
  'practised_item' => MemoryKind.practisedItem,
  'preference' => MemoryKind.preference,
  'session_summary' => MemoryKind.sessionSummary,
  _ => throw const FormatException('Invalid note kind'),
};

List<({String id, MemoryKind kind, String text})> _memoryUsed(Object? value) {
  if (value is! List) throw const FormatException('Expected list');
  return [
    for (final raw in value)
      (() {
        final note = _object(raw);
        final id = _text(note, 'id');
        if (!_uuid.hasMatch(id)) throw const FormatException('Invalid note id');
        return (
          id: id,
          kind: _memoryKind(note['kind']),
          text: _text(note, 'text'),
        );
      })(),
  ];
}

List<LookedUpWord> _lookedUp(Object? value) {
  if (value is! List) throw const FormatException('Expected list');
  return [for (final item in value) LookedUpWord.fromJson(_object(item))];
}

List<CompanionItem> _items(Object? value) {
  if (value is! List) throw const FormatException('Expected list');
  return [for (final item in value) CompanionItem.fromJson(_object(item))];
}

String _text(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('Invalid $key');
  }
  return value;
}

String? _optionalText(Map<String, Object?> json, String key) =>
    json[key] == null ? null : _text(json, key);

int _int(Map<String, Object?> json, String key) {
  final value = json[key];
  if (value is! int || value < 0) throw FormatException('Invalid $key');
  return value;
}
