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
  Future<void> deleteAccount() =>
      api.post('/learner/me/account/delete', body: {'confirm': 'DELETE'});
}
