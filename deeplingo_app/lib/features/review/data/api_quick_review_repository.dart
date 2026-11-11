import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../../learning_session/domain/learning_session_models.dart';
import '../../shared/activity/data/pending_attempt_store.dart';
import '../../shared/activity/domain/activity_feedback.dart';
import '../../words/domain/words.dart';

final _uuid = RegExp(
  r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$',
  caseSensitive: false,
);
Map<String, Object?> _object(Object? raw) {
  if (raw is! Map) throw const FormatException('Invalid Quick review object');
  return Map<String, Object?>.from(raw);
}

String _identity(Object? raw) {
  if (raw is! String || !_uuid.hasMatch(raw)) {
    throw const FormatException('Invalid Quick review identity');
  }
  return raw;
}

List<Map<String, Object?>> _rows(Object? raw) {
  if (raw is! List) throw const FormatException('Invalid Quick review list');
  return raw.map(_object).toList();
}

class ReviewNotebook {
  const ReviewNotebook(this.id, this.name, this.language);
  final String id;
  final String name;
  final String language;
  factory ReviewNotebook.fromJson(Map<String, Object?> raw) {
    if (raw['name'] is! String || raw['language_code'] is! String) {
      throw const FormatException('Invalid notebook');
    }
    return ReviewNotebook(
      _identity(raw['id']),
      raw['name'] as String,
      raw['language_code'] as String,
    );
  }
}

class ReviewSkips {
  const ReviewSkips(this.ids, this.words);
  final Set<String> ids;
  final Map<String, String> words;
}

/// Stored questions and read-only cards. No generation, grading or scheduling.
class ApiQuickReviewRepository {
  const ApiQuickReviewRepository(this.api, {required this.pending});
  final ApiClient api;
  final PendingAttemptStore pending;
  static const maxConceptIds = 50;

  static String scope(
    String? groupId,
    String questionType, {
    List<String> conceptIds = const [],
  }) {
    final base = 'quick-review:${groupId ?? 'all'}:$questionType';
    if (conceptIds.isEmpty) return base;
    final ids = conceptIds.take(maxConceptIds).toSet().toList()..sort();
    return '$base:${ids.join(',')}';
  }

  Map<String, String> _query(String? groupId, String questionType) => {
    'group_id': ?groupId,
    'question_type': questionType,
  };
  Future<List<ReviewNotebook>> notebooks(String language) async => _rows(
    await api.get('/learner/me/lists', query: {'language_code': language}),
  ).map(ReviewNotebook.fromJson).where((n) => n.language == language).toList();
  Future<({int due, int fresh})> preview(
    String? groupId,
    String questionType,
  ) async {
    final raw = _object(
      await api.get(
        '/learner/me/quick-review',
        query: _query(groupId, questionType),
      ),
    );
    final due = raw['due_count'];
    final fresh = raw['new_count'];
    if (due is! int || due < 0 || fresh is! int || fresh < 0) {
      throw const FormatException('Invalid review counts');
    }
    return (due: due, fresh: fresh);
  }

  Future<LearningSessionSummary> start(
    String? groupId,
    String questionType, {
    List<String> conceptIds = const [],
  }) async {
    final ids = conceptIds.take(maxConceptIds).map(_identity).toList();
    // ApiClient.post has no query parameter; selectors stay in the URL.
    final result = LearningSessionSummary.fromJson(
      _object(
        await api.request(
          'POST',
          '/learner/me/quick-review/sessions',
          query: {
            ..._query(groupId, questionType),
            if (ids.isNotEmpty) 'concept_ids': ids,
          },
          body: const <String, Object?>{},
        ),
      ),
    );
    _identity(result.sessionId);
    if (result.activityCount > 20 ||
        (result.status == LearningSessionStatus.completed) !=
            (result.nextSessionActivityId == null)) {
      throw const FormatException('Invalid review batch');
    }
    if (result.nextSessionActivityId != null) {
      _identity(result.nextSessionActivityId);
    }
    return result;
  }

  Future<({LearningSessionNext state, Map<String, Object?>? context})> next(
    String sessionId,
  ) async {
    final raw = _object(
      await api.get(
        '/learner/me/quick-review/sessions/${_identity(sessionId)}/next',
      ),
    );
    final state = LearningSessionNext.fromJson(raw);
    if (state.sessionId != sessionId ||
        state.activityCount > 20 ||
        (state.status == LearningSessionStatus.completed &&
            state.completedCount != state.activityCount)) {
      throw const FormatException('Invalid review progression');
    }
    final current = raw['current_activity'];
    Map<String, Object?>? context;
    if (current is Map) {
      final activity = _object(current['activity']);
      _identity(activity['session_activity_id']);
      final execution = _object(activity['execution']);
      if (execution['context'] != null) {
        context = _object(execution['context']);
        if (context['kind'] == 'video') {
          _identity(context['library_item_id']);
          if (context['start_ms'] is! int || (context['start_ms'] as int) < 0) {
            throw const FormatException('Invalid review context');
          }
        } else if (context['kind'] != 'example') {
          throw const FormatException('Invalid review context');
        }
      }
    }
    return (state: state, context: context);
  }

  Future<ActivityAssessmentFeedback> submit(
    String scope,
    PendingAttempt item,
  ) async {
    try {
      final raw = _object(
        await api.post(
          '/learner/me/session-activities/${_identity(item.activityId)}/answer',
          body: {
            'raw_response': item.answer.toJson(),
            'submission_id': item.submissionId,
          },
        ),
      );
      // This endpoint returns the narrow feedback schema, without legacy status/attempt fields.
      final feedback = ActivityAssessmentFeedback.fromJson({
        ...raw,
        'status': 'assessed',
      });
      await pending.discard(scope, item.submissionId);
      return feedback;
    } on AppFailure catch (error) {
      if (isFinished(error)) await pending.discard(scope, item.submissionId);
      rethrow;
    }
  }

  static bool isFinished(AppFailure failure) {
    final raw = failure.detail;
    final detail = raw is Map ? raw['detail'] : null;
    return failure.statusCode == 409 &&
        (detail == 'activity_closed' || detail == 'activity_answered');
  }

  Future<void> skip(String sessionId, String activityId) async {
    final raw = _object(
      await api.post(
        '/learner/me/quick-review/sessions/${_identity(sessionId)}/activities/${_identity(activityId)}/skip',
        body: const <String, Object?>{},
      ),
    );
    _identity(raw['concept_id']);
    if (raw['question_closed'] is! bool) {
      throw const FormatException('Invalid review skip');
    }
  }

  Future<ReviewSkips> skips() async {
    final raw = _object(await api.get('/learner/me/quick-review/skips'));
    if (raw['concept_ids'] is! List) {
      throw const FormatException('Invalid review skips');
    }
    return ReviewSkips((raw['concept_ids'] as List).map(_identity).toSet(), {
      for (final row in _rows(raw['words'] ?? []))
        _identity(row['concept_id']): row['text'] as String,
    });
  }

  Future<void> restore(String conceptId) async {
    await api.request(
      'DELETE',
      '/learner/me/quick-review/skips/${_identity(conceptId)}',
    );
  }

  Future<List<MyWord>> cards(String language, String? groupId) async {
    final results = await Future.wait([
      api.get(
        '/learner/me/words',
        query: {'language_code': language, 'recognition_only': 'true'},
      ),
      skips(),
      if (groupId != null) api.get('/learner/me/lists/${_identity(groupId)}'),
    ]);
    final excluded = (results[1] as ReviewSkips).ids;
    Set<String>? members;
    if (groupId != null) {
      final notebook = _object(results[2]);
      if (notebook['language_code'] != language) {
        throw const NotebookLanguageMismatch();
      }
      members = _rows(notebook['words'])
          .map((w) => _identity(w['concept_id']))
          .toSet();
    }
    final now = DateTime.now();
    final cards = <MyWord>[];
    for (final raw in _rows(_object(results[0])['words'])) {
      if (raw['language_code'] != language ||
          raw['saved'] != true ||
          raw['explicit'] != true ||
          raw['list'] != 'saved' ||
          !{'active', 'backlog'}.contains(raw['status'])) {
        continue;
      }
      _identity(raw['concept_id']);
      for (final key in ['next_review_at', 'added_at']) {
        if (raw[key] != null &&
            (raw[key] is! String ||
                DateTime.tryParse(raw[key] as String) == null)) {
          throw const FormatException('Invalid review date');
        }
      }
      final word = MyWord.fromJson(raw);
      if (excluded.contains(word.conceptId) ||
          (members != null && !members.contains(word.conceptId)) ||
          (word.nextReviewAt != null && word.nextReviewAt!.isAfter(now))) {
        continue;
      }
      cards.add(word);
    }
    cards.sort((a, b) {
      if (a.nextReviewAt != null && b.nextReviewAt != null) {
        return a.nextReviewAt!.compareTo(b.nextReviewAt!);
      }
      if (a.nextReviewAt != null) return -1;
      if (b.nextReviewAt != null) return 1;
      final epoch = DateTime.fromMillisecondsSinceEpoch(0);
      return (b.addedAt ?? epoch).compareTo(a.addedAt ?? epoch);
    });
    return cards;
  }

  Future<List<ExampleSentence>> examples(String conceptId) async {
    final raw = _object(
      await api.get(
        '/learner/me/words/${_identity(conceptId)}/examples',
        query: {'read_only': 'true'},
      ),
    );
    return _rows(raw['examples']).map(ExampleSentence.fromJson).toList();
  }
}

class NotebookLanguageMismatch implements Exception {
  const NotebookLanguageMismatch();
}
