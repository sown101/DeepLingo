import '../../../core/api/api_client.dart';
import '../../words/domain/notebooks.dart';

class AgentPrivacySettings {
  AgentPrivacySettings(Object? rawConsent, Object? rawSignals)
    : consent = notebookText(notebookObject(rawConsent)['status']),
      signals = notebookRows(notebookObject(rawSignals)['signals'])
          .map(AgentSignal.fromJson)
          .toList() {
    if (!['ask', 'granted', 'revoked'].contains(consent)) {
      throw const FormatException('Invalid consent');
    }
  }
  final String consent;
  final List<AgentSignal> signals;
}

class AgentSignal {
  AgentSignal.fromJson(Map<String, Object?> r)
    : id = notebookId(r['id']),
      language = notebookText(r['language_code']),
      kind = notebookText(r['kind']),
      code = notebookText(r['code']) {
    if (!(allowed[kind]?.contains(code) ?? false)) {
      throw const FormatException('Invalid personalization signal');
    }
  }
  final String id, language, kind, code;
  static const allowed = <String, Set<String>>{
    'topic': {
      'travel',
      'food',
      'technology',
      'work_career',
      'school',
      'sports',
      'music',
      'movies',
      'games',
      'books',
      'news',
      'shopping',
      'nature',
      'art',
      'daily_life',
      'culture',
      'business',
    },
    'goal': {
      'travel',
      'work',
      'study_abroad',
      'exam',
      'conversation',
      'watching_media',
      'reading',
      'hobby',
    },
    'error_type': {
      'verb_tense',
      'subject_verb_agreement',
      'articles',
      'prepositions',
      'word_order',
      'plural_forms',
      'pronouns',
      'conjunctions',
      'word_choice',
      'measure_words',
      'aspect_particles',
      'complements',
    },
    'pace': {'slow', 'steady', 'fast'},
    'turn_length': {'short', 'medium', 'long'},
  };
}

class AccountSettingsRepository {
  const AccountSettingsRepository(this.api);
  final ApiClient api;
  Future<AgentPrivacySettings> agentSettings() async {
    final values = await Future.wait([
      api.get('/learner/me/agent/consent'),
      api.get('/learner/me/agent/signals'),
    ]);
    return AgentPrivacySettings(values[0], values[1]);
  }

  /// `ask`, `granted` or `revoked`: the one voice consent the server enforces.
  Future<String> consentStatus() async {
    final status = notebookText(
      notebookObject(await api.get('/learner/me/agent/consent'))['status'],
    );
    if (!['ask', 'granted', 'revoked'].contains(status)) {
      throw const FormatException('Invalid consent');
    }
    return status;
  }

  Future<void> setConsent(bool granted) =>
      api.put('/learner/me/agent/consent', body: {'granted': granted});
  Future<void> deleteSignal(String? id) => api.request(
    'DELETE',
    id == null
        ? '/learner/me/agent/signals'
        : '/learner/me/agent/signals/${notebookId(id)}',
  );
  Future<({String status, bool active})> transcriptConsent() async {
    final response = notebookObject(
      await api.get('/learner/me/agent/transcripts/consent'),
    );
    final status = response['status'];
    final active = response['active'];
    if (!['ask', 'granted', 'revoked'].contains(status) || active is! bool) {
      throw const FormatException('Invalid transcript consent');
    }
    return (status: status as String, active: active);
  }

  Future<void> setTranscriptConsent(bool granted) async {
    await api.put(
      '/learner/me/agent/transcripts/consent',
      body: {'granted': granted},
    );
  }

  Future<TranscriptPage> transcripts([String? before]) async =>
      TranscriptPage.fromJson(
        notebookObject(
          await api.get(
            '/learner/me/agent/transcripts',
            query: before == null ? null : {'before': before},
          ),
        ),
      );

  Future<void> deleteTranscript([String? id]) async {
    if (id == null) {
      await api.request('DELETE', '/learner/me/agent/transcripts');
    } else {
      await api.request(
        'DELETE',
        '/learner/me/agent/transcripts/${notebookId(id)}',
      );
    }
  }

  Future<void> deleteAccount() =>
      api.post('/learner/me/account/delete', body: {'confirm': 'DELETE'});
}

class TranscriptPage {
  TranscriptPage.fromJson(Map<String, Object?> data)
    : turns = notebookRows(data['transcripts'])
          .map(KeptTranscript.fromJson)
          .toList(growable: false),
      next = data['next_before'] as String?;

  final List<KeptTranscript> turns;
  final String? next;
}

class KeptTranscript {
  KeptTranscript.fromJson(Map<String, Object?> data)
    : id = notebookId(data['id']),
      when = DateTime.parse(notebookText(data['occurred_at'])).toLocal(),
      learnerText = notebookText(data['learner_text']),
      agentText = data['agent_text'] as String?,
      topic = data['topic'] as String?,
      corrections = [
        for (final row in notebookRows(data['grammar_errors']))
          (
            quote: notebookText(row['quote']),
            suggestion: notebookText(row['suggestion']),
            note: row['note'] as String?,
          ),
      ],
      weakWords = [
        for (final row in notebookRows(data['word_scores']))
          if (row['error_type'] == 'mispronunciation' ||
              (row['accuracy'] as num) < 60)
            notebookText(row['word']),
      ];

  final String id;
  final DateTime when;
  final String learnerText;
  final String? agentText;
  final String? topic;
  final List<({String quote, String suggestion, String? note})> corrections;
  final List<String> weakWords;
}
