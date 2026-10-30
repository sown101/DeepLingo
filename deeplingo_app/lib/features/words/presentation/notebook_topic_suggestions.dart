import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../shared/learner_scope.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';

class NotebookTopicSuggestions extends StatefulWidget {
  const NotebookTopicSuggestions({required this.language, super.key});
  final String language;
  @override
  State<NotebookTopicSuggestions> createState() =>
      _NotebookTopicSuggestionsState();
}

class _NotebookTopicSuggestionsState extends State<NotebookTopicSuggestions>
    with LearnerScope<NotebookTopicSuggestions> {
  List<MyWord>? _words;
  final _selected = <String>{};
  List<NotebookTopicGroup>? _groups;
  final _confirmed = <String, String>{};
  bool _busy = false,
      _failed = false,
      _proposalFailed = false,
      _applyFailed = false;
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
    setState(() {
      _words = null;
      _selected.clear();
      _groups = null;
      _confirmed.clear();
      _busy = false;
      _failed = false;
      _proposalFailed = false;
      _applyFailed = false;
    });
    if (authenticated) _load();
  }

  Future<void> _load() async {
    final scope = scopeRevision;
    try {
      final words = await context.read<WordsRepository>().list(
        languageCode: widget.language,
      );
      if (currentScope(scope)) {
        setState(() {
          _words = words
              .where((w) => w.saved && w.languageCode == widget.language)
              .toList();
          _failed = false;
        });
      }
    } catch (_) {
      if (currentScope(scope)) setState(() => _failed = true);
    }
  }

  Future<void> _propose() async {
    if (_busy || _selected.isEmpty) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _proposalFailed = false;
    });
    try {
      final groups = await _repo.propose(Set.of(_selected));
      if (currentScope(scope)) {
        setState(() {
          _groups = groups;
          _confirmed.clear();
        });
      }
    } catch (_) {
      if (currentScope(scope)) setState(() => _proposalFailed = true);
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  Future<void> _apply(NotebookTopicGroup group) async {
    if (_busy || _confirmed.containsKey(group.name)) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _applyFailed = false;
    });
    try {
      final id = await _repo.apply(group);
      if (currentScope(scope)) setState(() => _confirmed[group.name] = id);
    } catch (_) {
      if (currentScope(scope)) setState(() => _applyFailed = true);
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(s.t('Agent proposes word groups')),
      Text(
        s.t(
          'Choose up to 50 saved words. The agent only proposes; confirm each group to create or add to a notebook of the same name.',
        ),
      ),
      if (_failed) ...[
        Text(s.t('The words could not be loaded.')),
        TextButton(onPressed: _load, child: Text(s.t('Retry'))),
      ] else if (_words == null)
        Text(s.t('Loading saved words…')),
      if (_groups == null) ...[
        Text(s.t('Choose saved words ({n}/50)', {'n': _selected.length})),
        for (final word in _words ?? <MyWord>[])
          CheckboxListTile(
            key: Key('topic-word-${word.conceptId}'),
            title: Text(word.text),
            subtitle: word.gloss == null ? null : Text(word.gloss!),
            value: _selected.contains(word.conceptId),
            onChanged:
                _busy ||
                    (!_selected.contains(word.conceptId) &&
                        _selected.length >= 50)
                ? null
                : (_) => setState(() {
                    _selected.contains(word.conceptId)
                        ? _selected.remove(word.conceptId)
                        : _selected.add(word.conceptId);
                  }),
          ),
        if (_words?.isEmpty == true)
          Text(s.t('You have no saved words for this language yet.')),
        ElevatedButton(
          key: const Key('propose-groups'),
          onPressed: _busy || _selected.isEmpty ? null : _propose,
          child: Text(s.t('Propose groups')),
        ),
        if (_proposalFailed)
          Text(
            s.t('No valid proposal yet. You can try again.'),
            key: const Key('proposal-error'),
          ),
      ] else ...[
        for (final (index, group) in _groups!.indexed)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(group.name),
                  for (final id in group.ids)
                    Text(_words!.firstWhere((w) => w.conceptId == id).text),
                  if (_confirmed[group.name] case final id?)
                    TextButton(
                      onPressed: () =>
                          context.push('${AppRoutes.notebooks}/$id'),
                      child: Text(
                        s.t('Open notebook {name}', {'name': group.name}),
                      ),
                    )
                  else
                    ElevatedButton(
                      key: Key('confirm-group-$index'),
                      onPressed: _busy ? null : () => _apply(group),
                      child: Text(
                        s.t('Confirm group {name}', {'name': group.name}),
                      ),
                    ),
                ],
              ),
            ),
          ),
        if (_applyFailed)
          Text(
            s.t(
              'The result could not be confirmed. Press confirm again for the same group to retry.',
            ),
          ),
        TextButton(
          key: const Key('discard-proposal'),
          onPressed: _busy
              ? null
              : () => setState(() {
                  _groups = null;
                  _applyFailed = false;
                  _proposalFailed = false;
                }),
          child: Text(s.t('Discard proposal / choose again')),
        ),
      ],
    ],
  );
}
