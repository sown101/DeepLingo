import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../shared/learner_scope.dart';
import '../../review/presentation/screens/grammar_review_screen.dart';
import '../data/api_notebooks_repository.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';
import 'notebook_memory_chart.dart';

// The phone mockup gives the create card a longer label than the web action.
const _createNotebookLabel = 'Create a new notebook';

class NotebooksScreen extends StatefulWidget {
  const NotebooksScreen({super.key});
  @override
  State<NotebooksScreen> createState() => _NotebooksScreenState();
}

class _NotebooksScreenState extends State<NotebooksScreen>
    with LearnerScope<NotebooksScreen>, RevalidateWhenVisible<NotebooksScreen> {
  String? _language;
  List<NotebookSummary>? _items;
  List<MyWord>? _words;
  bool _wordsFailed = false;
  bool _failed = false;
  int _loadVersion = 0;
  List<NotebookWordSet>? _sets;
  bool _setsFailed = false;
  bool _searching = false;
  String _query = '';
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
      _failed = false;
      _sets = null;
      _setsFailed = false;
      _query = '';
      _searching = false;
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
      _loadSets(scope, version);
      final items = await _repo.list(language);
      if (!currentScope(scope) || version != _loadVersion) return;
      setState(() {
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

  Future<void> _loadSets(int scope, int version) async {
    try {
      final sets = await _repo.wordSets();
      if (currentScope(scope) && version == _loadVersion) {
        setState(() {
          _sets = sets;
          _setsFailed = false;
        });
      }
    } catch (_) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _setsFailed = true);
      }
    }
  }

  Future<void> _openCreate() async {
    final language = _language;
    if (language == null) return;
    final repository = _repo;
    final scope = scopeRevision;
    final notebook = await showModalBottomSheet<NotebookSummary>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _CreateNotebookSheet(
        create: (name) => currentScope(scope) && _language == language
            ? repository.create(language, name)
            : Future.error(StateError('Notebook scope changed')),
      ),
    );
    if (notebook != null &&
        mounted &&
        currentScope(scope) &&
        _language == language) {
      context.push('${AppRoutes.notebooks}/${notebook.id}');
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          children: [
            const SizedBox(height: 8),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Row(
                children: [
                  Expanded(
                    child: AppCard(
                      padding: const EdgeInsets.all(3),
                      borderRadius: BorderRadius.circular(28),
                      child: Row(
                        children: [
                          for (final grammar in [false, true])
                            Expanded(
                              child: Semantics(
                                selected: _grammar == grammar,
                                child: TextButton(
                                  onPressed: () =>
                                      setState(() => _grammar = grammar),
                                  style: TextButton.styleFrom(
                                    minimumSize: const Size(48, 48),
                                    backgroundColor: _grammar == grammar
                                        ? theme.primaryContainer
                                        : Colors.transparent,
                                  ),
                                  child: Text(
                                    s.t(grammar ? 'Grammar' : 'Notebook'),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  if (!_grammar)
                    IconButton(
                      tooltip: s.t('Search notebooks'),
                      icon: AppIcon.named(
                        _searching ? WebIconName.close : WebIconName.search,
                      ),
                      onPressed: () => setState(() {
                        _searching = !_searching;
                        _query = '';
                      }),
                    ),
                ],
              ),
            ),
            if (!_grammar && _searching)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                child: TextField(
                  autofocus: true,
                  decoration: InputDecoration(
                    labelText: s.t('Search notebooks'),
                  ),
                  onChanged: (value) =>
                      setState(() => _query = value.trim().toLowerCase()),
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
                            variant: AppCardVariant.elevated,
                            backgroundColor: Color.lerp(
                              theme.surfaceElevated,
                              theme.primaryContainer,
                              .65,
                            ),
                            padding: const EdgeInsets.all(12),
                            child: Row(
                              children: [
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        s.t('Practise with Tata'),
                                        style: AppTypography.titleMedium,
                                      ),
                                      const SizedBox(height: 6),
                                      FilledButton(
                                        onPressed: () => context.push(
                                          '${AppRoutes.agent}?mode=voice&entry=home',
                                        ),
                                        child: Text(s.t('Start speaking')),
                                      ),
                                    ],
                                  ),
                                ),
                                const AppMascot(
                                  state: MascotState.listen,
                                  size: 76,
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: 12),
                          _section(
                            s.t('Personal'),
                            _items == null ? null : _openPersonal,
                          ),
                          if (_failed) ...[
                            Text(s.t('Your notebooks could not be loaded.')),
                            TextButton(
                              onPressed: _load,
                              child: Text(s.t('Retry')),
                            ),
                          ] else if (_items == null)
                            Text(s.t('Loading your notebooks…')),
                          if (_items != null) _personalCards(),
                          const SizedBox(height: 12),
                          _section(
                            s.t('Ready-made sets'),
                            () => context.push(AppRoutes.wordSets),
                          ),
                          if (_setsFailed)
                            TextButton(
                              onPressed: () =>
                                  _loadSets(scopeRevision, _loadVersion),
                              child: Text(
                                s.t('The ready-made sets could not be loaded.'),
                              ),
                            )
                          else if (_sets case final sets?)
                            if (sets.isNotEmpty)
                              _cardRow([
                                for (final set in sets)
                                  _shelfCard(
                                    title: set.name,
                                    count: set.count,
                                    icon: WebIconName.cards,
                                    onTap: () => context.push(
                                      '${AppRoutes.wordSets}/${Uri.encodeComponent(set.key)}',
                                    ),
                                  ),
                              ]),
                        ],
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Iterable<NotebookSummary> get _visibleNotebooks =>
      (_items ?? const <NotebookSummary>[]).where(
        (item) => item.name.toLowerCase().contains(_query),
      );

  Widget _section(String title, VoidCallback? onTap) => Align(
    alignment: Alignment.centerLeft,
    child: TextButton(
      style: TextButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: EdgeInsets.zero,
        foregroundColor: context.appTheme.textPrimary,
      ),
      onPressed: onTap,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(
            child: Text(title, style: Theme.of(context).textTheme.titleMedium),
          ),
          const AppIcon.named(WebIconName.chevron, size: 16),
        ],
      ),
    ),
  );

  void _openNotebook(NotebookSummary item) =>
      context.push('${AppRoutes.notebooks}/${item.id}');

  Future<void> _openPersonal() async {
    final scope = scopeRevision;
    final item = await showModalBottomSheet<NotebookSummary>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          children: [
            for (final item in _visibleNotebooks)
              ListTile(
                title: Text(item.name),
                subtitle: Text(s.t('{n} words', {'n': item.count})),
                onTap: () => Navigator.pop(sheet, item),
              ),
            ListTile(
              leading: const AppIcon.named(WebIconName.plus),
              title: Text(s.t('Create notebook')),
              onTap: () {
                Navigator.pop(sheet);
                if (currentScope(scope)) _openCreate();
              },
            ),
          ],
        ),
      ),
    );
    if (item != null && currentScope(scope)) _openNotebook(item);
  }

  Widget _personalCards() => _cardRow([
    if (_query.isEmpty)
      _shelfCard(
        title: s.t('All words'),
        count: _words?.where((word) => word.saved).length,
        icon: WebIconName.book,
        onTap: () => context.push(AppRoutes.myWords),
      ),
    for (final item in _visibleNotebooks)
      _shelfCard(
        title: item.name,
        count: item.count,
        date: item.createdAt,
        waiting: item.waiting,
        icon: WebIconName.notebook,
        onTap: () => _openNotebook(item),
        menu: PopupMenuButton<bool>(
          tooltip: s.t('Options for {name}', {'name': item.name}),
          icon: const AppIcon.named(WebIconName.dots, size: 18),
          onSelected: (_) => _openNotebook(item),
          itemBuilder: (_) => [
            PopupMenuItem(
              value: true,
              child: Text(s.t('Open notebook {name}', {'name': item.name})),
            ),
          ],
        ),
      ),
    _shelfCard(
      key: const Key('new-notebook-card'),
      title: s.t(_createNotebookLabel),
      icon: WebIconName.plus,
      onTap: _language == null ? null : _openCreate,
    ),
  ]);

  Widget _cardRow(List<Widget> cards) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    child: Row(
      children: [
        for (final card in cards)
          Padding(padding: const EdgeInsets.only(right: 8), child: card),
      ],
    ),
  );

  Widget _shelfCard({
    Key? key,
    required String title,
    required WebIconName icon,
    required VoidCallback? onTap,
    int? count,
    int waiting = 0,
    DateTime? date,
    Widget? menu,
  }) {
    final theme = context.appTheme;
    return SizedBox(
      key: key,
      width: 144,
      height: 162,
      child: AppCard(
        onTap: onTap,
        padding: const EdgeInsets.fromLTRB(12, 4, 6, 8),
        child: MediaQuery.withClampedTextScaling(
          maxScaleFactor: 1.3,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(
                height: 46,
                child: Row(
                  children: [
                    AppIcon.named(icon, size: 24, color: theme.primary),
                    const Spacer(),
                    ?menu,
                  ],
                ),
              ),
              Text(
                title,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.titleSmall,
              ),
              if (count != null)
                Text(
                  s.t('{n} words', {'n': count}),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              if (date != null)
                Text(
                  MaterialLocalizations.of(context)
                      .formatCompactDate(date.toLocal()),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              if (waiting > 0)
                Text(
                  s.t('Waiting for you · {length}', {'length': waiting}),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.bodySmall,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _CreateNotebookSheet extends StatefulWidget {
  const _CreateNotebookSheet({required this.create});
  final Future<NotebookSummary> Function(String) create;

  @override
  State<_CreateNotebookSheet> createState() => _CreateNotebookSheetState();
}

class _CreateNotebookSheetState extends State<_CreateNotebookSheet> {
  final _name = TextEditingController();
  bool _busy = false;
  String? _error;

  Future<void> _submit() async {
    if (_busy || _name.text.trim().isEmpty) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final created = await widget.create(_name.text);
      if (mounted) Navigator.pop(context, created);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = switch (ApiNotebooksRepository.errorCode(error)) {
          'list_name_taken' => 'You already have a notebook with that name.',
          'too_many_lists' =>
            'You have reached the limit of notebooks. Delete one first.',
          'language_not_learned' =>
            'Choose the language you are learning first.',
          _ => 'The notebook could not be created. Please try again.',
        };
      });
    }
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return SafeArea(
      top: false,
      child: Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.viewInsetsOf(context).bottom,
        ),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                s.t(_createNotebookLabel),
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 12),
              TextField(
                key: const Key('notebook-name'),
                controller: _name,
                maxLength: 60,
                enabled: !_busy,
                onChanged: (_) => setState(() {}),
                onSubmitted: (_) => _submit(),
                decoration: InputDecoration(
                  labelText: s.t('Notebook name'),
                  counterText: '',
                  errorText: _error == null ? null : s.t(_error!),
                  errorMaxLines: 3,
                ),
              ),
              const SizedBox(height: 12),
              AppPrimaryButton(
                key: const Key('create-notebook'),
                label: s.t('Create notebook'),
                isLoading: _busy,
                onPressed: _busy || _name.text.trim().isEmpty ? null : _submit,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
