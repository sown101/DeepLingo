import 'dart:typed_data';

import '../../../core/api/api_client.dart';
import '../../../core/audio/speech_recorder.dart';
import '../../plan/domain/plan_models.dart';
import '../domain/companion_models.dart';
import '../domain/companion_repository.dart';

class ApiCompanionRepository implements CompanionRepository {
  const ApiCompanionRepository(this.api);
  final ApiClient api;

  // Transcription, the model turn and speech synthesis run in one request.
  static const _turnTimeout = Duration(seconds: 45);

  @override
  Future<CompanionTurn> start(
    CompanionEntry entry, {
    String? libraryItemId,
  }) async {
    final value = await api.post(
      '/learner/me/companion/sessions',
      body: {
        'entry': entry.name,
        if (entry == CompanionEntry.video && libraryItemId != null)
          'library_item_id': libraryItemId,
      },
    );
    return decodeCompanionTurn(value);
  }

  @override
  Future<CompanionTurn> turn(String sessionTicket, Uint8List pcm16) async {
    final value = await api.postMultipart(
      '/learner/me/companion/turns',
      fields: {'session_ticket': sessionTicket, 'day': localDay()},
      files: [
        MultipartBytes(
          field: 'audio',
          filename: 'turn.wav',
          bytes: wavFromPcm16(pcm16),
        ),
      ],
      timeout: _turnTimeout,
    );
    return decodeCompanionTurn(value);
  }

  @override
  Future<void> finish(String sessionTicket) async {
    await api.postMultipart(
      '/learner/me/companion/finish',
      fields: {'session_ticket': sessionTicket, 'day': localDay()},
      files: const [],
      timeout: _turnTimeout,
    );
  }

  @override
  Future<CompanionMemory> loadMemory() async =>
      decodeCompanionMemory(await api.get('/learner/me/companion/memory'));

  @override
  Future<CompanionMemory> setMemoryEnabled(bool enabled) async =>
      decodeCompanionMemory(
        await api.put(
          '/learner/me/companion/memory/settings',
          body: {'enabled': enabled},
        ),
      );

  @override
  Future<void> editMemoryNote(String noteId, String text) async {
    await api.request(
      'PATCH',
      '/learner/me/companion/memory/${Uri.encodeComponent(noteId)}',
      body: {'text': text},
    );
  }

  @override
  Future<void> deleteMemoryNote(String noteId) async {
    await api.request(
      'DELETE',
      '/learner/me/companion/memory/${Uri.encodeComponent(noteId)}',
    );
  }

  @override
  Future<void> deleteAllMemory() async {
    await api.request('DELETE', '/learner/me/companion/memory');
  }
}
