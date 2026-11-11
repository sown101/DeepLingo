import 'words.dart';

final notebookUuid = RegExp(
  r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  caseSensitive: false,
);
Map<String, Object?> notebookObject(Object? value) {
  if (value is! Map) throw const FormatException('Invalid notebook response');
  return Map<String, Object?>.from(value);
}

String notebookText(Object? value) {
  if (value is! String) throw const FormatException('Expected text');
  return value;
}

String notebookId(Object? value) {
  final id = notebookText(value);
  if (!notebookUuid.hasMatch(id)) {
    throw const FormatException('Invalid selector');
  }
  return id;
}

int notebookCount(Object? value) {
  if (value is! int || value < 0) throw const FormatException('Invalid count');
  return value;
}

List<Map<String, Object?>> notebookRows(Object? value) {
  if (value is! List) throw const FormatException('Expected rows');
  return value.map(notebookObject).toList();
}

class NotebookSummary {
  NotebookSummary.fromJson(Map<String, Object?> r)
    : id = notebookId(r['id']),
      language = notebookText(r['language_code']),
      name = notebookText(r['name']),
      count = notebookCount(r['word_count']),
      waiting = notebookCount(r['waiting_count']),
      createdAt = r['created_at'] is String
          ? DateTime.tryParse(r['created_at'] as String)
          : null;
  final String id, language, name;
  final int count, waiting;
  final DateTime? createdAt;
}

class NotebookMember {
  NotebookMember.fromWord(MyWord word)
    : id = word.conceptId,
      text = word.text,
      gloss = word.gloss,
      status = word.status,
      rung = word.rung,
      level = word.levelLabel,
      aboveLevel = word.aboveLevel,
      reading = word.reading,
      traditional = word.traditional;

  NotebookMember.fromJson(Map<String, Object?> r)
    : id = notebookId(r['concept_id']),
      text = notebookText(r['text']),
      gloss = r['gloss'] == null ? null : notebookText(r['gloss']),
      rung = notebookCount(r['rung']),
      status = notebookText(r['status']),
      level = r['level_label'] == null ? null : notebookText(r['level_label']),
      reading = r['reading'] as String?,
      traditional = r['traditional'] as String?,
      aboveLevel = r['above_level'] == true {
    if (rung > 5 ||
        !['backlog', 'active', 'suspended', 'known'].contains(status)) {
      throw const FormatException('Invalid word state');
    }
  }
  final String id, text, status;
  final String? gloss, level, reading, traditional;
  final int rung;
  final bool aboveLevel;
}

class NotebookWordImage {
  NotebookWordImage.fromJson(Map<String, Object?> raw)
    : conceptId = notebookId(raw['concept_id']),
      url = Uri.parse(notebookText(raw['thumbnail_url'] ?? raw['image_url'])),
      creator = raw['creator'] as String?,
      license = raw['license'] as String?;

  final String conceptId;
  final Uri url;
  final String? creator, license;
}

class NotebookCandidate {
  NotebookCandidate.fromJson(Map<String, Object?> r)
    : entryId = notebookId(r['entry_id']),
      senseId = notebookText(r['sense_id']),
      text = notebookText(r['text']);
  final String entryId, senseId, text;
}

class NotebookWaitingLine {
  NotebookWaitingLine.fromJson(Map<String, Object?> r)
    : id = notebookId(r['id']),
      text = notebookText(r['text']),
      gloss = r['gloss'] == null ? null : notebookText(r['gloss']),
      resolution = notebookText(r['resolution']),
      candidates = notebookRows(r['candidates'] ?? [])
          .map(NotebookCandidate.fromJson)
          .toList() {
    if (!['ambiguous', 'unresolved'].contains(resolution)) {
      throw const FormatException('Invalid resolution');
    }
  }
  final String id, text, resolution;
  final String? gloss;
  final List<NotebookCandidate> candidates;
}

class NotebookDetail extends NotebookSummary {
  NotebookDetail.fromJson(super.r)
    : members = notebookRows(r['words']).map(NotebookMember.fromJson).toList(),
      lines = notebookRows(r['waiting'])
          .map(NotebookWaitingLine.fromJson)
          .toList(),
      super.fromJson();
  final List<NotebookMember> members;
  final List<NotebookWaitingLine> lines;
}

class NotebookImportReport {
  NotebookImportReport.fromJson(Map<String, Object?> r)
    : counts = {
        for (final key in [
          'matched',
          'ambiguous',
          'unresolved',
          'already_in_list',
          'duplicates',
          'too_long',
          'over_limit',
          'above_level',
        ])
          key: notebookCount(r[key] ?? 0),
      },
      full = r['list_full'] == true {
    if (r['list_full'] is! bool) {
      throw const FormatException('Invalid import report');
    }
  }
  final Map<String, int> counts;
  final bool full;
}

List<String> splitNotebookImport(String text) {
  final result = <String>[];
  var lines = <String>[];
  var length = 0;
  for (final line
      in text.split(RegExp(r'\r?\n')).where((l) => l.trim().isNotEmpty)) {
    if (line.length > 8000) {
      throw const FormatException('Import line exceeds request limit');
    }
    if (lines.length == 50 ||
        length + line.length + (lines.isEmpty ? 0 : 1) > 8000) {
      result.add(lines.join('\n'));
      lines = [];
      length = 0;
    }
    length += line.length + (lines.isEmpty ? 0 : 1);
    lines.add(line);
  }
  if (lines.isNotEmpty) result.add(lines.join('\n'));
  return result;
}

class NotebookWordSet {
  NotebookWordSet.fromJson(Map<String, Object?> row)
    : key = notebookText(row['key']),
      language = notebookText(row['language_code']),
      name = notebookText(row['name']),
      count = notebookCount(row['word_count']);

  final String key, language, name;
  final int count;
}

class NotebookWordSetPage extends NotebookWordSet {
  NotebookWordSetPage.fromJson(super.row)
    : offset = notebookCount(row['offset']),
      words = [
        for (final word in notebookRows(row['words']))
          (
            id: notebookId(word['entry_id']),
            text: notebookText(word['text']),
            reading: word['reading'] as String?,
            meaning: notebookText(word['meaning']),
          ),
      ],
      super.fromJson();

  final int offset;
  final List<({String id, String text, String? reading, String meaning})> words;
}
