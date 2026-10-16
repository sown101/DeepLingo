import 'dart:typed_data';

import 'companion_models.dart';

/// Learners send only an entry point, selectors, the signed session ticket and
/// raw PCM audio; the backend builds the conversation context (ADR-018).
abstract interface class CompanionRepository {
  Future<CompanionTurn> start(CompanionEntry entry, {String? libraryItemId});

  Future<CompanionTurn> turn(String sessionTicket, Uint8List pcm16);

  /// The learner left: lets the server keep memory notes if they allowed it.
  Future<void> finish(String sessionTicket);

  Future<CompanionMemory> loadMemory();

  /// Turning memory off deletes every note on the server.
  Future<CompanionMemory> setMemoryEnabled(bool enabled);

  /// The learner corrects a note (ADR-021 G3); the server cleans the text.
  Future<void> editMemoryNote(String noteId, String text);

  Future<void> deleteMemoryNote(String noteId);

  Future<void> deleteAllMemory();
}
