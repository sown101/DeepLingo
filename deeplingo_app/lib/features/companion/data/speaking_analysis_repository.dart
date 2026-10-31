import '../../../core/api/api_client.dart';
import '../domain/realtime_models.dart';

enum AnalysisUse { framed, spontaneous }

class AnalysisEvent {
  const AnalysisEvent({
    required this.conceptId,
    required this.text,
    required this.use,
  });
  final String conceptId;
  final String text;
  final AnalysisUse use;
}

/// The word-use analysis of one speaking session, as the server confirmed it.
class SpeakingAnalysis {
  const SpeakingAnalysis({required this.status, required this.events});
  final AnalysisStatus status;
  final List<AnalysisEvent> events;

  factory SpeakingAnalysis.fromJson(Object? raw) {
    final reference = parseAnalysisReference(raw);
    final events = raw is Map<String, Object?> ? raw['events'] : null;
    if (reference == null || events is! List || events.length > 12) {
      throw const FormatException('Invalid speaking update');
    }
    return SpeakingAnalysis(
      status: reference.status,
      events: [
        for (final event in events)
          if (event is Map<String, Object?> &&
              event['concept_id'] is String &&
              event['text'] is String &&
              (event['text'] as String).trim().isNotEmpty &&
              (event['kind'] == 'framed_use' ||
                  event['kind'] == 'spontaneous_use'))
            AnalysisEvent(
              conceptId: event['concept_id'] as String,
              text: event['text'] as String,
              use: event['kind'] == 'framed_use'
                  ? AnalysisUse.framed
                  : AnalysisUse.spontaneous,
            )
          else
            throw const FormatException('Invalid speaking update'),
      ],
    );
  }
}

class SpeakingAnalysisRepository {
  const SpeakingAnalysisRepository(this.api);
  final ApiClient api;

  Future<SpeakingAnalysis> load(String sessionId) async =>
      SpeakingAnalysis.fromJson(
        await api.get(
          '/learner/me/speaking-sessions/${Uri.encodeComponent(sessionId)}',
        ),
      );
}
