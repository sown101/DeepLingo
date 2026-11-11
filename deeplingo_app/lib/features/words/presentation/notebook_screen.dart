import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../shared/learner_scope.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';
import 'notebook_study_screen.dart';

class NotebookScreen extends StatefulWidget {
  const NotebookScreen({required this.notebookId, super.key});
  final String notebookId;
  @override
  State<NotebookScreen> createState() => _NotebookScreenState();
}

class _NotebookScreenState extends State<NotebookScreen>
    with LearnerScope<NotebookScreen>, RevalidateWhenVisible<NotebookScreen> {
  NotebookDetail? _detail;
  bool _failed = false, _busy = false, _importFailed = false;
  String? _error;
  final _text = TextEditingController();
  final _counts = <String, int>{};
  bool _full = false;
  int _done = 0, _total = 0, _loadVersion = 0;
  ReviewStrings get s => ReviewStrings.of(context);
  ApiNotebooksRepository get _repo => context.read<ApiNotebooksRepository>();
  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _load();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    _loadVersion++;
    setState(() {
      _detail = null;
      _failed = false;
      _busy = false;
      _importFailed = false;
      _text.clear();
      _counts.clear();
      _error = null;
      _full = false;
      _done = 0;
      _total = 0;
    });
    if (authenticated) _load();
  }

  @override
  void revalidate() {
    _load();
  }

  Future<void> _load() async {
    final scope = scopeRevision;
    final version = ++_loadVersion;
    try {
      final detail = await _repo.detail(widget.notebookId);
      if (currentScope(scope) && version == _loadVersion) {
        setState(() {
          _detail = detail;
          _failed = false;
        });
      }
    } catch (_) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _failed = true);
      }
    }
  }

  Future<void> _change(Future<void> Function() action, String error) async {
    if (_busy) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
      if (currentScope(scope)) await _load();
    } catch (_) {
      if (currentScope(scope)) setState(() => _error = error);
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  Future<void> _import() async {
    if (_busy || _text.text.trim().isEmpty) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _importFailed = false;
      _counts.clear();
      _done = 0;
      _total = 1;
      _full = false;
    });
    try {
      final batches = splitNotebookImport(_text.text);
      _total = batches.length;
      for (final batch in batches) {
        if (!currentScope(scope)) return;
        final report = await _repo.importBatch(widget.notebookId, batch);
        if (!currentScope(scope)) return;
        setState(() {
          for (final entry in report.counts.entries) {
            _counts.update(
              entry.key,
              (n) => n + entry.value,
              ifAbsent: () => entry.value,
            );
          }
          _done++;
          _full = report.full;
        });
        if (report.full) break;
      }
      if (currentScope(scope)) _text.clear();
    } catch (_) {
      if (currentScope(scope)) setState(() => _importFailed = true);
    } finally {
      if (currentScope(scope)) {
        setState(() => _busy = false);
        await _load();
      }
    }
  }

  Future<void> _delete() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        content: Text(s.t('Delete this notebook? Its words stay in My words.')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(s.t('Cancel')),
          ),
          TextButton(
            key: const Key('delete-notebook-confirm'),
            onPressed: () => Navigator.pop(context, true),
            child: Text(s.t('Delete notebook')),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted || _busy) return;
    final scope = scopeRevision;
    setState(() => _busy = true);
    try {
      await _repo.remove(widget.notebookId);
      if (mounted && currentScope(scope)) context.go(AppRoutes.notebooks);
    } catch (_) {
      if (currentScope(scope)) {
        setState(
          () => _error = 'The notebook could not be deleted. Please try again.',
        );
      }
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  String _stage(int rung) => switch (rung) {
    0 => s.t('Seen'),
    1 => s.t('Recognised'),
    2 => s.t('Recalled'),
    3 => s.t('Used with a hint'),
    4 => s.t('Used on your own'),
    _ => s.t('Durable'),
  };
  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final detail = _detail;
    return Scaffold(
      appBar: AppBar(title: Text(detail?.name ?? s.t('Notebooks'))),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextButton(
              onPressed: () => context.go(AppRoutes.notebooks),
              child: Text(s.t('All notebooks')),
            ),
            if (_failed) ...[
              Text(s.t('The notebook could not be loaded.')),
              TextButton(onPressed: _load, child: Text(s.t('Retry'))),
            ] else if (detail == null)
              Text(s.t('Loading the notebook…')),
            if (detail != null) ...[
              Text(
                s.t('{n} words · up to {max} per notebook', {
                  'n': detail.count,
                  'max': 500,
                }),
              ),
              ElevatedButton(
                key: const Key('review-notebook'),
                onPressed: () => context.go(
                  Uri(
                    path: AppRoutes.review,
                    queryParameters: {'group_id': detail.id},
                  ).toString(),
                ),
                child: Text(s.t('Review this notebook')),
              ),
              Wrap(
                spacing: 8,
                children: [
                  for (final (mode, label) in [
                    (NotebookStudyMode.flashcards, 'Flashcard'),
                    (NotebookStudyMode.practice, 'Learn'),
                    (NotebookStudyMode.writing, 'Writing'),
                  ])
                    OutlinedButton(
                      onPressed: detail.members.isEmpty
                          ? null
                          : () => context.push(
                              AppRoutes.notebookStudyPath(detail.id, mode),
                            ),
                      child: Text(s.t(label)),
                    ),
                ],
              ),
              TextField(
                key: const Key('import-text'),
                controller: _text,
                maxLines: 6,
                enabled: !_busy,
                onChanged: (_) => setState(() {}),
                decoration: InputDecoration(
                  labelText: s.t('Paste words, one per line'),
                ),
              ),
              Text(
                s.t(
                  'Add your own meaning after a comma or tab if you like. Lines starting with # are ignored.',
                ),
              ),
              OutlinedButton(
                key: const Key('import-words'),
                onPressed: _busy || _text.text.trim().isEmpty ? null : _import,
                child: Text(_busy ? s.t('Adding…') : s.t('Add words')),
              ),
              if (_busy)
                Text(
                  s.t('Batch {v1} of {total}…', {
                    'v1': (_done + 1).clamp(1, _total),
                    'total': _total,
                  }),
                ),
              if (_importFailed)
                Text(
                  s.t('Batch {failed} of {total} could not be sent.', {
                    'failed': _done + 1,
                    'total': _total,
                  }),
                  key: const Key('import-error'),
                ),
              if (_importFailed)
                Text(
                  s.t(
                    'Press “Add words” again to continue; words already added are skipped.',
                  ),
                ),
              for (final (key, label) in [
                ('matched', '{n} added'),
                ('ambiguous', '{n} need you to choose a meaning'),
                ('unresolved', '{n} not found in the dictionary'),
                ('already_in_list', '{n} already in the notebook'),
                ('duplicates', '{n} repeated'),
                ('too_long', '{n} too long'),
                ('over_limit', '{n} over the limit'),
                ('above_level', '{n} above your level'),
              ])
                if ((_counts[key] ?? 0) > 0)
                  Text(s.t(label, {'n': _counts[key]!})),
              if (_full)
                Text(s.t('The notebook is full. Remove a word to add more.')),
              if (detail.lines.isNotEmpty)
                Text(
                  s.t('Waiting for you · {length}', {
                    'length': detail.lines.length,
                  }),
                ),
              for (final line in detail.lines)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(line.text),
                        if (line.gloss != null)
                          Text(
                            s.t('Your note: {gloss}', {'gloss': line.gloss!}),
                          ),
                        if (line.resolution == 'unresolved')
                          Text(
                            s.t(
                              'Not found in the dictionary. It was not added as a word.',
                            ),
                          )
                        else
                          Text(s.t('Choose the meaning you want to learn:')),
                        for (final choice in line.candidates)
                          OutlinedButton(
                            key: Key('choose-${line.id}-${choice.senseId}'),
                            onPressed: _busy
                                ? null
                                : () => _change(
                                    () => _repo.choose(detail.id, line, choice),
                                    'That meaning could not be saved. Please try again.',
                                  ),
                            child: Text(choice.text),
                          ),
                        TextButton(
                          key: Key('dismiss-line-${line.id}'),
                          onPressed: _busy
                              ? null
                              : () => _change(
                                  () => _repo.dismiss(detail.id, line.id),
                                  'That line could not be dismissed. Please try again.',
                                ),
                          child: Text(s.t('Dismiss')),
                        ),
                      ],
                    ),
                  ),
                ),
              Text(s.t('Words')),
              if (detail.members.isEmpty)
                Text(s.t('No words in this notebook yet.')),
              for (final word in detail.members)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(word.text),
                        if (word.gloss != null) Text(word.gloss!),
                        if (word.level != null) Text(word.level!),
                        if (word.aboveLevel) Text(s.t('Above your level')),
                        Text(_stage(word.rung)),
                        TextButton(
                          key: Key('remove-member-${word.id}'),
                          onPressed: _busy
                              ? null
                              : () => _change(
                                  () => _repo.removeMember(detail.id, word.id),
                                  'That word could not be removed. Please try again.',
                                ),
                          child: Text(
                            s.t('Remove {word} from this notebook', {
                              'word': word.text,
                            }),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              if (_error != null) Text(s.t(_error!)),
              TextButton(
                key: const Key('delete-notebook'),
                onPressed: _busy ? null : _delete,
                child: Text(s.t('Delete notebook')),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
