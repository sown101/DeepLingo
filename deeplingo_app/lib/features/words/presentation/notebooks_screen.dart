import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../shared/learner_scope.dart';
import '../../review/presentation/screens/grammar_review_screen.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';
import 'notebook_memory_chart.dart';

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
  List<MyWord>? _words;
  bool _wordsFailed = false;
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
      _words = null;
      _wordsFailed = false;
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
      if (_language != null && _language != language) {
        setState(() {
          _words = null;
          _wordsFailed = false;
        });
      }
      _loadWords(language, scope, version);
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

  Future<void> _loadWords(String language, int scope, int version) async {
    final repository = context.read<WordsRepository?>();
    if (repository == null) return;
    try {
      final words = await repository.list(languageCode: language);
      if (currentScope(scope) && version == _loadVersion) {
        setState(() {
          _words = words;
          _wordsFailed = false;
        });
      }
    } catch (_) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _wordsFailed = true);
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
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      appBar: AppBar(
        toolbarHeight: 52,
        title: Text(s.t('Notebooks')),
        actions: [
          PopupMenuButton<String>(
            icon: const AppIcon.named(WebIconName.dots),
            onSelected: (path) => context.push(path),
            itemBuilder: (_) => [
              PopupMenuItem(
                value: AppRoutes.myWords,
                child: Text(s.t('All words')),
              ),
              PopupMenuItem(
                value: AppRoutes.wordSets,
                child: Text(s.t('Ready-made sets')),
              ),
            ],
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Row(
              children: [
                for (final grammar in [false, true])
                  Expanded(
                    child: Semantics(
                      selected: _grammar == grammar,
                      child: TextButton(
                        onPressed: () => setState(() => _grammar = grammar),
                        style: TextButton.styleFrom(
                          minimumSize: const Size(48, 48),
                          backgroundColor: _grammar == grammar
                              ? theme.primaryContainer
                              : theme.surfaceSubtle,
                        ),
                        child: Text(grammar ? s.t('Grammar') : s.t('Notebook')),
                      ),
                    ),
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
                        if (_wordsFailed)
                          AppCard(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(s.t('Your words could not be loaded.')),
                                TextButton(
                                  onPressed: _load,
                                  child: Text(s.t('Retry')),
                                ),
                              ],
                            ),
                          )
                        else if (_words case final words?)
                          NotebookMemoryChart(words: words),
                        const SizedBox(height: 10),
                        AppCard(
                          onTap: () => context.push(
                            '${AppRoutes.agent}?mode=voice&entry=home',
                          ),
                          variant: AppCardVariant.elevated,
                          padding: const EdgeInsets.all(12),
                          child: Row(
                            children: [
                              const AppMascot(
                                state: MascotState.listen,
                                size: 44,
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      s.t('Practise with Tata'),
                                      style: Theme.of(context)
                                          .textTheme
                                          .titleMedium,
                                    ),
                                    Text(s.t('Start speaking')),
                                  ],
                                ),
                              ),
                              const AppIcon.named(WebIconName.chevron),
                            ],
                          ),
                        ),
                        const SizedBox(height: 10),
                        _createForm(),
                        if (_failed) ...[
                          Text(s.t('Your notebooks could not be loaded.')),
                          TextButton(
                            onPressed: _load,
                            child: Text(s.t('Retry')),
                          ),
                        ] else if (_items == null)
                          Text(s.t('Loading your notebooks…')),
                        if (_items?.isEmpty == true)
                          Text(
                            s.t(
                              'No notebooks yet. Create one above to start adding words.',
                            ),
                          ),
                        for (final item in _items ?? <NotebookSummary>[])
                          Padding(
                            padding: const EdgeInsets.only(top: 8),
                            child: AppCard(
                              variant: AppCardVariant.elevated,
                              padding: const EdgeInsets.all(12),
                              onTap: () => context.push(
                                '${AppRoutes.notebooks}/${item.id}',
                              ),
                              child: Row(
                                children: [
                                  const AppIcon.named(WebIconName.notebook),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          item.name,
                                          style: Theme.of(context)
                                              .textTheme
                                              .titleMedium,
                                        ),
                                        Text(
                                          s.t(
                                            item.count == 1
                                                ? '{n} word'
                                                : '{n} words',
                                            {'n': item.count},
                                          ),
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
                                  const AppIcon.named(WebIconName.chevron),
                                ],
                              ),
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

  Widget _createForm() => AppCard(
    variant: AppCardVariant.elevated,
    padding: const EdgeInsets.all(12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: TextField(
                key: const Key('notebook-name'),
                controller: _name,
                maxLength: 60,
                onChanged: (_) => setState(() {}),
                decoration: InputDecoration(
                  labelText: s.t('Notebook name'),
                  counterText: '',
                ),
              ),
            ),
            const SizedBox(width: 8),
            IconButton.filled(
              key: const Key('create-notebook'),
              tooltip: _busy ? s.t('Saving…') : s.t('Create notebook'),
              onPressed: _busy || _language == null || _name.text.trim().isEmpty
                  ? null
                  : _create,
              icon: const AppIcon.named(WebIconName.plus),
            ),
          ],
        ),
        if (_createError case final error?)
          Text(s.t(error), key: const Key('create-notebook-error')),
      ],
    ),
  );
}
