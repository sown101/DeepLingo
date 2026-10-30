import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/notebooks.dart';

class ApiNotebooksRepository {
  const ApiNotebooksRepository(this.api);
  final ApiClient api;
  static String? errorCode(Object error) {
    if (error is! AppFailure) return null;
    final raw = error.detail;
    final detail = raw is Map ? raw['detail'] : null;
    return detail is Map && detail['code'] is String
        ? detail['code'] as String
        : null;
  }

  Future<List<NotebookSummary>> list(String language) async {
    final rows = notebookRows(
      await api.get('/learner/me/lists', query: {'language_code': language}),
    );
    final lists = rows.map(NotebookSummary.fromJson).toList();
    if (lists.any((n) => n.language != language)) {
      throw const FormatException('Notebook language mismatch');
    }
    return lists;
  }

  Future<NotebookSummary> create(String language, String name) async =>
      NotebookSummary.fromJson(
        notebookObject(
          await api.post(
            '/learner/me/lists',
            body: {'language_code': language, 'name': name.trim()},
          ),
        ),
      );
  String _path(String id) =>
      '/learner/me/lists/${Uri.encodeComponent(notebookId(id))}';
  Future<NotebookDetail> detail(String id) async {
    final detail = NotebookDetail.fromJson(
      notebookObject(await api.get(_path(id))),
    );
    if (detail.id != id) {
      throw const FormatException('Notebook selector mismatch');
    }
    return detail;
  }

  Future<void> remove(String id) => api.request('DELETE', _path(id));
  Future<NotebookImportReport> importBatch(String id, String text) async =>
      NotebookImportReport.fromJson(
        notebookObject(
          await api.post('${_path(id)}/import', body: {'text': text}),
        ),
      );
  Future<void> choose(
    String id,
    NotebookWaitingLine line,
    NotebookCandidate choice,
  ) async {
    await api.put(
      '${_path(id)}/lines/${line.id}',
      body: {'entry_id': choice.entryId, 'sense_id': choice.senseId},
    );
  }

  Future<void> dismiss(String id, String line) =>
      api.request('DELETE', '${_path(id)}/lines/${notebookId(line)}');
  Future<void> removeMember(String id, String concept) =>
      api.request('DELETE', '${_path(id)}/words/${notebookId(concept)}');
  Future<List<NotebookTopicGroup>> propose(Set<String> ids) async =>
      NotebookTopicGroup.proposal(
        await api.post(
          '/learner/me/lists/topic-proposals',
          body: {'concept_ids': ids.toList()},
        ),
        ids,
      );
  Future<String> apply(NotebookTopicGroup group) async => notebookId(
    notebookObject(
      await api.post(
        '/learner/me/lists/apply-topic-proposal',
        body: group.toJson(),
      ),
    )['group_id'],
  );
}
