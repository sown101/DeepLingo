import 'dart:typed_data';

import 'companion_models.dart';

/// Learners send only an entry point, selectors, the signed session ticket and
/// raw PCM audio; the backend builds the conversation context.
abstract interface class CompanionRepository {
  Future<CompanionTurn> start(CompanionEntry entry, {String? libraryItemId});

  Future<CompanionTurn> turn(String sessionTicket, Uint8List pcm16);

  /// The learner left: the server closes the conversation and adds its follow-ups to today's plan.
  Future<void> finish(String sessionTicket);
}
