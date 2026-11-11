import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../shared/learner_scope.dart';
import '../../review/presentation/screens/grammar_review_screen.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';

class NotebooksScreen extends StatefulWidget {
  const NotebooksScreen({super.key});
  @override
  State<NotebooksScreen> createState() => _NotebooksScreenState();
}

class _NotebooksScreenState extends State<NotebooksScreen>
    with LearnerScope<NotebooksScreen>, RevalidateWhenVisible<NotebooksScreen> {
  final _name = TextEditingController();
  String? _language;
  List<NotebookSummary>? _items;
  bool _failed = false, _busy = false;
  int _loadVersion = 0;
  String? _createError;
  bool _grammar = false;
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
      _language = null;
      _items = null;
      _name.clear();
      _failed = false;
      _busy = false;
      _createError = null;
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
      final profile = await context.read<OnboardingRepository>().loadProfile();
      if (!currentScope(scope) || version != _loadVersion) return;
      final language = profile.learningLanguageCode;
      if (language == null) throw const FormatException('Missing language');
      final items = await _repo.list(language);
      if (!currentScope(scope) || version != _loadVersion) return;
      setState(() {
        if (_language != null && _language != language) {
          _name.clear();
          _createError = null;
        }
        _language = language;
        _items = items;
        _failed = false;
      });
    } catch (_) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _failed = true);
      }
    }
  }

  Future<void> _create() async {
    if (_busy || _language == null || _name.text.trim().isEmpty) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _createError = null;
    });
    try {
      final notebook = await _repo.create(_language!, _name.text);
      if (mounted && currentScope(scope)) {
        context.push('${AppRoutes.notebooks}/${notebook.id}');
      }
    } catch (error) {
      if (currentScope(scope)) {
        setState(
          () => _createError = switch (ApiNotebooksRepository.errorCode(
            error,
          )) {
            'list_name_taken' => 'You already have a notebook with that name.',
            'too_many_lists' =>
              'You have reached the limit of notebooks. Delete one first.',
            'language_not_learned' =>
              'Choose the language you are learning first.',
            _ => 'The notebook could not be created. Please try again.',
          },
        );
      }
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(s.t('Notebooks'))),
    body: Column(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Wrap(
            spacing: 8,
            children: [
              ChoiceChip(
                label: Text(s.t('Notebook')),
                selected: !_grammar,
                onSelected: (_) => setState(() => _grammar = false),
              ),
              ChoiceChip(
                label: Text(s.t('Grammar')),
                selected: _grammar,
                onSelected: (_) => setState(() => _grammar = true),
              ),
            ],
          ),
        ),
        Expanded(
          child: _grammar
              ? GrammarReviewScreen(
                  vocabularyLocation: AppRoutes.notebooks,
                  onVocabulary: () => setState(() => _grammar = false),
                )
              : SingleChildScrollView(
                  padding: tabBarScrollPadding(
                    context,
                    const EdgeInsets.all(16),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        s.t(
                          'Group words by topic or exam, then paste many at once. A word can belong to more than one notebook. The app finds each word in the dictionary and asks you only when a word has more than one meaning.',
                        ),
                      ),
                      TextButton(
                        onPressed: () => context.go(AppRoutes.myWords),
                        child: Text(s.t('Back to my words')),
                      ),
                      TextButton(
                        onPressed: () => context.push(AppRoutes.wordSets),
                        child: Text(s.t('Ready-made sets')),
                      ),
                      TextField(
                        key: const Key('notebook-name'),
                        controller: _name,
                        maxLength: 60,
                        onChanged: (_) => setState(() {}),
                        decoration: InputDecoration(
                          labelText: s.t('Notebook name'),
                          hintText: s.t('New notebook, e.g. “Travel”'),
                        ),
                      ),
                      ElevatedButton(
                        key: const Key('create-notebook'),
                        onPressed:
                            _busy ||
                                _language == null ||
                                _name.text.trim().isEmpty
                            ? null
                            : _create,
                        child: Text(
                          _busy ? s.t('Saving…') : s.t('Create notebook'),
                        ),
                      ),
                      if (_createError != null)
                        Text(
                          s.t(_createError!),
                          key: const Key('create-notebook-error'),
                        ),
                      if (_failed) ...[
                        Text(s.t('Your notebooks could not be loaded.')),
                        TextButton(onPressed: _load, child: Text(s.t('Retry'))),
                      ] else if (_items == null)
                        Text(s.t('Loading your notebooks…')),
                      if (_items?.isEmpty == true)
                        Text(
                          s.t(
                            'No notebooks yet. Create one above to start adding words.',
                          ),
                        ),
                      for (final item in _items ?? <NotebookSummary>[])
                        AppCard(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              TextButton(
                                onPressed: () => context.push(
                                  '${AppRoutes.notebooks}/${item.id}',
                                ),
                                child: Text(item.name),
                              ),
                              Text(
                                item.count == 1
                                    ? s.t('{n} word', {'n': item.count})
                                    : s.t('{n} words', {'n': item.count}),
                              ),
                              if (item.waiting > 0)
                                Text(
                                  s.t('Waiting for you · {length}', {
                                    'length': item.waiting,
                                  }),
                                ),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
        ),
      ],
    ),
  );
}
