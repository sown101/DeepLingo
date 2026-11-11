import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';

class WordSetsScreen extends StatefulWidget {
  const WordSetsScreen({this.setKey, super.key});

  final String? setKey;

  @override
  State<WordSetsScreen> createState() => _WordSetsScreenState();
}

class _WordSetsScreenState extends State<WordSetsScreen> {
  late final _repo = context.read<ApiNotebooksRepository>();
  late Future<Object> _source = _read();
  final _chosen = <String>{};
  int _offset = 0;
  bool _saving = false;
  bool _failed = false;
  String? _target;
  NotebookImportReport? _report;

  Future<Object> _read() => switch (widget.setKey) {
    final key? => _repo.wordSet(key, _offset),
    _ => _repo.wordSets(),
  };

  void _page(int offset) => setState(() {
    _offset = offset;
    _chosen.clear();
    _source = _read();
  });

  Future<void> _add(NotebookWordSetPage page) async {
    if (_chosen.isEmpty || _saving) return;
    final s = ReviewStrings.of(context);
    final session = context.read<SessionManager?>();
    final principal = session?.principalId;
    setState(() {
      _saving = true;
      _failed = false;
    });
    try {
      final notebooks = await _repo.list(page.language);
      if (!mounted || principal != session?.principalId) return;
      final target = await showDialog<NotebookSummary>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(s.t('Choose a notebook')),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (notebooks.isEmpty)
                  Text(s.t('No notebooks in this language yet.')),
                for (final notebook in notebooks)
                  ListTile(
                    title: Text(notebook.name),
                    onTap: () => Navigator.pop(context, notebook),
                  ),
              ],
            ),
          ),
          actions: [
            AppTextButton(
              label: s.t('Cancel'),
              onPressed: () => Navigator.pop(context),
            ),
          ],
        ),
      );
      if (target == null || !mounted || principal != session?.principalId) {
        return;
      }
      final report = await _repo.addFromSet(target.id, Set.of(_chosen));
      if (mounted && principal == session?.principalId) {
        setState(() {
          _report = report;
          _target = target.name;
          _chosen.clear();
        });
      }
    } catch (_) {
      if (mounted && principal == session?.principalId) {
        setState(() => _failed = true);
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(s.t('Ready-made sets'))),
      body: FutureBuilder<Object>(
        future: _source,
        builder: (context, snapshot) {
          final result = snapshot.data;
          if (snapshot.connectionState == ConnectionState.waiting) {
            return Center(child: Text(s.t('Loading…')));
          }
          if (snapshot.hasError || result == null) {
            return Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    s.t(
                      widget.setKey == null
                          ? 'The ready-made sets could not be loaded.'
                          : 'This set could not be loaded.',
                    ),
                  ),
                  AppTextButton(
                    label: s.t('Retry'),
                    onPressed: () => _page(_offset),
                  ),
                ],
              ),
            );
          }
          if (result is List<NotebookWordSet>) {
            return ListView(
              padding: const EdgeInsets.all(16),
              children: [
                for (final set in result)
                  ListTile(
                    title: Text(set.name),
                    subtitle: Text(s.t('{n} words', {'n': set.count})),
                    onTap: () => context.push(
                      '${AppRoutes.wordSets}/${Uri.encodeComponent(set.key)}',
                    ),
                  ),
              ],
            );
          }
          final page = result as NotebookWordSetPage;
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Text(page.name, style: Theme.of(context).textTheme.headlineSmall),
              Text(s.t('{n} words', {'n': page.count})),
              if (_failed)
                Text(s.t('The words could not be added. Please try again.')),
              if (_report case final report?) ...[
                Text(
                  s.t('{n} added to “{name}”', {
                    'n': report.counts['matched'] ?? 0,
                    'name': _target!,
                  }),
                ),
                if (report.full)
                  Text(s.t('The notebook is full. Remove a word to add more.')),
              ],
              if (page.words.isEmpty) Text(s.t('This set has no words yet.')),
              Wrap(
                spacing: 8,
                children: [
                  AppTextButton(
                    label: s.t('Select all'),
                    onPressed: _saving || page.words.isEmpty
                        ? null
                        : () => setState(
                            () => _chosen.addAll(
                              page.words.map((word) => word.id),
                            ),
                          ),
                  ),
                  AppPrimaryButton(
                    label: s.t('Add to notebook'),
                    fullWidth: false,
                    onPressed: _saving || _chosen.isEmpty
                        ? null
                        : () => _add(page),
                  ),
                ],
              ),
              for (final word in page.words)
                CheckboxListTile(
                  value: _chosen.contains(word.id),
                  title: Text([word.text, ?word.reading].join(' · ')),
                  subtitle: Text(word.meaning),
                  onChanged: _saving
                      ? null
                      : (on) => setState(() {
                          if (on == true) {
                            _chosen.add(word.id);
                          } else {
                            _chosen.remove(word.id);
                          }
                        }),
                ),
              Wrap(
                spacing: 8,
                children: [
                  AppTextButton(
                    label: s.t('Previous'),
                    onPressed: _saving || _offset == 0
                        ? null
                        : () => _page(_offset - 50),
                  ),
                  AppTextButton(
                    label: s.t('Next'),
                    onPressed:
                        _saving || _offset + page.words.length >= page.count
                        ? null
                        : () => _page(_offset + 50),
                  ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}
