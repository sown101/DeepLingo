import 'dart:typed_data';

import '../../../core/api/api_client.dart';
import '../../../core/audio/speech_recorder.dart';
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
  Future<List<NotebookWordSet>> wordSets() async =>
      notebookRows(await api.get('/learner/me/word-sets'))
          .map(NotebookWordSet.fromJson)
          .toList();

  Future<NotebookWordSetPage> wordSet(String key, int offset) async {
    final page = NotebookWordSetPage.fromJson(
      notebookObject(
        await api.get(
          '/learner/me/word-sets/${Uri.encodeComponent(key)}',
          query: {'offset': '$offset'},
        ),
      ),
    );
    if (page.key != key || page.offset != offset) {
      throw const FormatException('Word set selector mismatch');
    }
    return page;
  }

  Future<NotebookImportReport> addFromSet(
    String notebook,
    Set<String> entries,
  ) async {
    if (entries.isEmpty || entries.length > 50) {
      throw const FormatException('Invalid entry count');
    }
    return NotebookImportReport.fromJson(
      notebookObject(
        await api.post(
          '${_path(notebook)}/from-set',
          body: {'entry_ids': entries.map(notebookId).toList()},
        ),
      ),
    );
  }

  Future<void> rateMemory(String concept, String rating) async {
    await api.post(
      '/learner/me/words/${notebookId(concept)}/memory-rating',
      body: {'rating': rating},
    );
  }

  Future<void> rateUsage(String concept, String rating) async {
    await api.put(
      '/learner/me/words/${notebookId(concept)}/personal',
      body: {'self_usage': rating},
    );
  }

  Future<Uint8List> wordAudio(String language, String text) => api.getBytes(
    '/learner/me/dictionary/audio',
    contentType: 'audio/mpeg',
    query: {'language_code': language, 'text': text},
  );

  Future<({double score, bool passed})> assessWord(
    String language,
    String text,
    Uint8List pcm,
  ) async {
    final raw = notebookObject(
      await api.postMultipart(
        '/learner/me/dictionary/pronunciation',
        fields: {'language_code': language, 'text': text},
        files: [
          MultipartBytes(
            field: 'audio',
            filename: 'word.wav',
            bytes: wavFromPcm16(pcm),
          ),
        ],
        timeout: const Duration(seconds: 45),
      ),
    );
    final score = raw['pronunciation'];
    if (score is! num || !score.isFinite || score < 0 || score > 100) {
      throw const FormatException('Invalid pronunciation score');
    }
    final band = raw['band'];
    if (!['excellent', 'good', 'fair', 'retry'].contains(band)) {
      throw const FormatException('Invalid pronunciation band');
    }
    return (score: score.toDouble(), passed: band != 'retry');
  }

  Future<Map<String, NotebookWordImage>> images(List<String> conceptIds) async {
    if (conceptIds.isEmpty) return const {};
    final requested = conceptIds.take(24).map(notebookId).toSet();
    final rows = notebookRows(
      await api.post(
        '/learner/me/words/images',
        body: {'concept_ids': requested.toList()},
      ),
    );
    return {
      for (final image in rows.map(NotebookWordImage.fromJson))
        if (requested.contains(image.conceptId) &&
            image.url.scheme == 'https' &&
            image.url.hasAuthority)
          image.conceptId: image,
    };
  }

  Future<void> addMember(String id, String concept) async {
    await api.put('${_path(id)}/words/${notebookId(concept)}');
  }

  Future<void> removeMember(String id, String concept) =>
      api.request('DELETE', '${_path(id)}/words/${notebookId(concept)}');
}
