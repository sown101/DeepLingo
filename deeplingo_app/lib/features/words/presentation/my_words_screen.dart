import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../domain/notebook_review.dart';
import '../domain/notebooks.dart';
import 'notebook_review_setup.dart';
import '../../../core/errors/app_failure.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../shared/learner_scope.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_chip.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../../design_system/components/app_empty_state.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../domain/words.dart';

enum _Filter { all, saved, known, paused }

/// My words: saved words (practised first) and words proved known in a quick
/// check (left out of new practice). Adding by hand picks one dictionary sense; the
/// server resolves the Concept. Removing a known word offers it in practice again.
class MyWordsScreen extends StatefulWidget {
  const MyWordsScreen({this.level, super.key});

  final int? level;

  @override
  State<MyWordsScreen> createState() => _MyWordsScreenState();
}

class _MyWordsScreenState extends State<MyWordsScreen>
    with LearnerScope<MyWordsScreen>, RevalidateWhenVisible<MyWordsScreen> {
  ReviewStrings get s => ReviewStrings.of(context);
  int _loadVersion = 0;
  bool _needsLevel = false;
  @override
  void revalidate() {
    _load();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    _loadVersion++;
    setState(() {
      _words = null;
      _language = null;
      _filter = _Filter.all;
      _failure = null;
      _removing.clear();
      _loading = true;
      _needsLevel = false;
    });
    if (authenticated) _load();
  }

  _Filter _filter = _Filter.all;
  String? _language;
  List<MyWord>? _words;
  AppFailure? _failure;
  bool _loading = true;
  final Set<String> _removing = {};

  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _load();
  }

  Future<void> _load() async {
    final scope = scopeRevision;
    final version = ++_loadVersion;
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final profile = await context.read<OnboardingRepository>().loadProfile();
      final language = profile.learningLanguageCode;
      if (!mounted || !currentScope(scope) || version != _loadVersion) return;
      final words = await context.read<WordsRepository>().list(
        languageCode: language,
      );
      if (!mounted || !currentScope(scope) || version != _loadVersion) return;
      setState(() {
        _language = language;
        _needsLevel = profile.declaredLevel == null;
        _words = words;
      });
    } on AppFailure catch (failure) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _failure = failure);
      }
    } catch (_) {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _failure = const UnknownFailure());
      }
    } finally {
      if (currentScope(scope) && version == _loadVersion) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _remove(MyWord word) async {
    final scope = scopeRevision;
    setState(() => _removing.add(word.conceptId));
    try {
      await context.read<WordsRepository>().remove(word.conceptId);
      if (!currentScope(scope)) return;
      setState(
        () => _words = [
          for (final item in _words ?? const <MyWord>[])
            if (item.conceptId != word.conceptId) item,
        ],
      );
    } catch (_) {
      if (mounted && currentScope(scope)) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              s.t('That word could not be removed. Please try again.'),
            ),
          ),
        );
      }
    } finally {
      if (mounted && currentScope(scope)) {
        setState(() => _removing.remove(word.conceptId));
      }
    }
  }

  Future<void> _setStatus(MyWord word) async {
    final repo = context.read<WordsRepository>();
    if (repo is! WordStatusRepository || _removing.contains(word.conceptId)) {
      return;
    }
    final scope = scopeRevision;
    setState(() => _removing.add(word.conceptId));
    try {
      final updated = await (repo as WordStatusRepository).setStatus(
        word.conceptId,
        word.status == 'suspended' ? 'active' : 'suspended',
      );
      if (mounted && currentScope(scope)) {
        setState(
          () => _words = [
            for (final item in _words ?? <MyWord>[])
              if (item.conceptId == word.conceptId) updated else item,
          ],
        );
      }
    } catch (_) {
      if (mounted && currentScope(scope)) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              s.t('That change could not be saved. Please try again.'),
            ),
          ),
        );
      }
    } finally {
      if (mounted && currentScope(scope)) {
        setState(() => _removing.remove(word.conceptId));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final words = _words ?? const <MyWord>[];
    final level = widget.level;
    final all = level == null
        ? words
        : [
            for (final word in words)
              if (word.saved && matchesNotebookReviewLevel(word.rung, level))
                word,
          ];
    final shown = switch (_filter) {
      _Filter.all => all,
      _Filter.saved => [
        for (final w in all)
          if (w.status == 'active' || w.status == 'backlog') w,
      ],
      _Filter.paused => [
        for (final w in all)
          if (w.status == 'suspended') w,
      ],
      _Filter.known => [
        for (final w in all)
          if (w.status == 'known') w,
      ],
    };
    int count(WordList list) => all.where((w) => w.list == list).length;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(
        title: Text(
          level == null
              ? s.t('My words')
              : s.t('Level: {name}', {
                  'name': s.t(notebookReviewLevels[level]),
                }),
        ),
        actions: [
          PopupMenuButton<int>(
            icon: const AppIcon.named(WebIconName.dots),
            tooltip: s.t('Level'),
            initialValue: level ?? -1,
            onSelected: (index) => context.go(
              index < 0
                  ? AppRoutes.myWords
                  : '${AppRoutes.myWords}?level=$index',
            ),
            itemBuilder: (_) => [
              PopupMenuItem(value: -1, child: Text(s.t('All words'))),
              for (final (index, label) in notebookReviewLevels.indexed)
                PopupMenuItem(value: index, child: Text(s.t(label))),
            ],
          ),
          IconButton(
            key: const Key('learn-all-words'),
            tooltip: s.t('Review'),
            onPressed: _words == null
                ? null
                : () => openNotebookReviewSetup(
                    context,
                    scope: level == null ? 'all' : 'level-$level',
                    words: all
                        .where((word) => word.saved)
                        .map(NotebookMember.fromWord)
                        .toList(),
                  ),
            icon: const AppIcon(Icons.play_circle_outline),
          ),
          IconButton(
            key: const Key('familiarize-all-words'),
            tooltip: s.t('Familiarize'),
            onPressed: () =>
                context.push('${AppRoutes.review}?mode=familiarize'),
            icon: const AppIcon(Icons.style_outlined),
          ),
        ],
      ),
      body: SafeArea(
        child: _loading && _words == null
            ? AppLoading(message: s.t('Loading your words…'))
            : _failure != null && _words == null
            ? Padding(
                padding: AppSpacing.screenPadding,
                child: Column(
                  children: [
                    Text(s.t('Your words could not be loaded.')),
                    TextButton(onPressed: _load, child: Text(s.t('Retry'))),
                  ],
                ),
              )
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView(
                  padding: tabBarScrollPadding(
                    context,
                    AppSpacing.screenPadding,
                  ),
                  children: [
                    Text(
                      s.t(
                        'Saved words are ready for review right away. Pause a word when you want a break. A quick check is the only way to mark a word known.',
                      ),
                      style: AppTypography.bodySmall.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    TextButton(
                      key: const Key('open-notebooks'),
                      onPressed: () => context.push(AppRoutes.notebooks),
                      child: Text(s.t('Notebooks')),
                    ),
                    if (_needsLevel)
                      TextButton(
                        onPressed: () => context.go(AppRoutes.profile),
                        child: Text(s.t('Set your level in Profile')),
                      ),
                    if (_language case final language?)
                      _AddWord(
                        key: ValueKey('$_language-$scopeRevision'),
                        languageCode: language,
                        onAdded: (word) => setState(
                          () => _words = [
                            word,
                            for (final item in words)
                              if (item.conceptId != word.conceptId) item,
                          ],
                        ),
                      ),
                    const SizedBox(height: AppSpacing.md),
                    Wrap(
                      spacing: AppSpacing.sm,
                      children: [
                        AppChip(
                          key: const Key('words-filter-all'),
                          label: '${s.t('All')} · ${all.length}',
                          isSelected: _filter == _Filter.all,
                          onTap: () => setState(() => _filter = _Filter.all),
                        ),
                        AppChip(
                          key: const Key('words-filter-saved'),
                          label:
                              '${s.t('Learning')} · ${all.where((w) => w.status == 'active' || w.status == 'backlog').length}',
                          isSelected: _filter == _Filter.saved,
                          onTap: () => setState(() => _filter = _Filter.saved),
                        ),
                        AppChip(
                          key: const Key('words-filter-paused'),
                          label: s.t('Paused'),
                          isSelected: _filter == _Filter.paused,
                          onTap: () => setState(() => _filter = _Filter.paused),
                        ),
                        AppChip(
                          key: const Key('words-filter-known'),
                          label: '${s.t('Known')} · ${count(WordList.known)}',
                          isSelected: _filter == _Filter.known,
                          onTap: () => setState(() => _filter = _Filter.known),
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.md),
                    if (shown.isEmpty)
                      AppEmptyState(
                        icon: Icons.bookmark_border_rounded,
                        title: s.t('No words here.'),
                        message: _filter == _Filter.known
                            ? s.t(
                                'No known words yet. Tap a highlighted word while watching and choose “I know this”.',
                              )
                            : _filter == _Filter.all
                            ? s.t(
                                'No words yet. Tap any word in a transcript and choose “Add to my words”, or add one above.',
                              )
                            : '',
                      ),
                    for (final word in shown) ...[
                      _WordCard(
                        word: word,
                        busy: _removing.contains(word.conceptId),
                        onRemove: () => _remove(word),
                        onToggle:
                            context.read<WordsRepository>()
                                    is WordStatusRepository &&
                                word.saved &&
                                word.status != 'known'
                            ? () => _setStatus(word)
                            : null,
                      ),
                      const SizedBox(height: AppSpacing.sm),
                    ],
                  ],
                ),
              ),
      ),
    );
  }
}

class _WordCard extends StatelessWidget {
  const _WordCard({
    required this.word,
    required this.busy,
    required this.onRemove,
    this.onToggle,
  });
  final MyWord word;
  final bool busy;
  final VoidCallback onRemove;
  final VoidCallback? onToggle;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final known = word.list == WordList.known;
    final s = ReviewStrings.of(context);
    final stage = s.t(switch (word.rung) {
      0 => 'Seen',
      1 => 'Recognised',
      2 => 'Recalled',
      3 => 'Used with a hint',
      4 => 'Used on your own',
      _ => 'Durable',
    });
    final details = [
      'R${word.rung} · $stage',
      if (word.nextReviewAt case final due?) due.toLocal().toString(),
    ].join(' · ');
    return AppCard(
      key: Key('word-${word.conceptId}'),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.sm,
                  runSpacing: AppSpacing.xs,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      word.text,
                      style: AppTypography.titleMedium.copyWith(
                        color: theme.textPrimary,
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.sm,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: known
                            ? theme.success.withValues(alpha: .12)
                            : theme.primaryContainer,
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Text(
                        known
                            ? s.t('Known')
                            : word.status == 'suspended'
                            ? s.t('Paused')
                            : s.t('Learning'),
                        style: AppTypography.caption.copyWith(
                          color: known ? theme.success : theme.primary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
                if (word.gloss case final gloss?)
                  Text(
                    gloss,
                    style: AppTypography.bodySmall.copyWith(
                      color: theme.textSecondary,
                    ),
                  ),
                Text(
                  details,
                  key: Key('word-stage-${word.conceptId}'),
                  style: AppTypography.caption.copyWith(
                    color: theme.textTertiary,
                  ),
                ),
                if (word.levelLabel != null) Text(word.levelLabel!),
                if (word.aboveLevel) Text(s.t('Above your level')),
                if (onToggle != null)
                  TextButton(
                    key: Key(
                      '${word.status == "suspended" ? "resume" : "pause"}-${word.conceptId}',
                    ),
                    onPressed: busy ? null : onToggle,
                    child: Text(
                      word.status == 'suspended' ? s.t('Resume') : s.t('Pause'),
                    ),
                  ),
                if (word.saved) _WordExamples(word: word),
              ],
            ),
          ),
          IconButton(
            tooltip: s.t('Remove {word}', {'word': word.text}),
            onPressed: busy ? null : onRemove,
            icon: const AppIcon(Icons.delete_outline_rounded),
          ),
        ],
      ),
    );
  }
}

class _AddWord extends StatefulWidget {
  const _AddWord({
    required this.languageCode,
    required this.onAdded,
    super.key,
  });
  final String languageCode;
  final ValueChanged<MyWord> onAdded;

  @override
  State<_AddWord> createState() => _AddWordState();
}

class _AddWordState extends State<_AddWord> {
  ({
    DictionaryEntryResult entry,
    DictionarySense sense,
    String? level,
    String? declared,
  })?
  _aboveLevel;
  final _query = TextEditingController();
  List<DictionaryEntryResult>? _results;
  bool _searching = false;
  String? _message;
  String? _addedWord;
  String? _savingSense;

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    final text = _query.text.trim();
    if (text.isEmpty) return;
    setState(() {
      _searching = true;
      _message = null;
      _addedWord = null;
      _aboveLevel = null;
    });
    try {
      final results = await context.read<WordsRepository>().search(
        widget.languageCode,
        text,
      );
      if (mounted) setState(() => _results = results);
    } on AppFailure catch (failure) {
      if (mounted) {
        setState(
          () => _message = failure.statusCode == 429
              ? 'Too many requests. Please wait a moment.'
              : 'The dictionary could not be searched. Please try again.',
        );
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _message =
              'The dictionary could not be searched. Please try again.',
        );
      }
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  Future<void> _add(
    DictionaryEntryResult entry,
    DictionarySense sense, [
    bool acknowledged = false,
  ]) async {
    if (_savingSense != null) return;
    setState(() => _savingSense = sense.senseId);
    try {
      final word = await context.read<WordsRepository>().save(
        SaveFromDictionary(
          languageCode: widget.languageCode,
          entryId: entry.entryId,
          senseId: sense.senseId,
          acknowledgeAboveLevel: acknowledged,
        ),
      );
      if (!mounted) return;
      widget.onAdded(word);
      _aboveLevel = null;
      setState(() {
        _addedWord = word.text;
        _message = null;
      });
    } on AppFailure catch (failure) {
      if (!mounted) return;
      final raw = failure.detail;
      final detail = raw is Map ? raw['detail'] : null;
      if (failure.statusCode == 409 &&
          detail is Map &&
          detail['code'] == 'above_level') {
        String? level(Object? value) =>
            value is String &&
                declaredWordLevels.values.expand((v) => v).contains(value)
            ? value
            : null;
        setState(() {
          _aboveLevel = (
            entry: entry,
            sense: sense,
            level: level(detail['level']),
            declared: level(detail['declared_level']),
          );
          _message = null;
        });
      } else {
        setState(
          () => _message = 'That word could not be added. Please try again.',
        );
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _message = 'That word could not be added. Please try again.',
        );
      }
    } finally {
      if (mounted) setState(() => _savingSense = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final largeText = MediaQuery.textScalerOf(context).scale(15) > 15 * 1.3;
    final pending = _aboveLevel;
    final field = TextField(
      key: const Key('add-word-query'),
      controller: _query,
      maxLength: 80,
      textInputAction: TextInputAction.search,
      onSubmitted: (_) => _search(),
      decoration: InputDecoration(
        hintText: s.t('Add a word, e.g. “take off”'),
        counterText: '',
        border: OutlineInputBorder(),
        isDense: true,
      ),
    );
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (largeText)
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                field,
                OutlinedButton(
                  key: const Key('add-word-search'),
                  onPressed: _searching ? null : _search,
                  child: Text(_searching ? s.t('Searching…') : s.t('Search')),
                ),
              ],
            )
          else
            Row(
              children: [
                Expanded(child: field),
                const SizedBox(width: AppSpacing.sm),
                AppSecondaryButton(
                  key: const Key('add-word-search'),
                  label: s.t('Search'),
                  fullWidth: false,
                  isLoading: _searching,
                  onPressed: _searching ? null : _search,
                ),
              ],
            ),
          if (pending != null) ...[
            Text(
              [
                pending.level == null
                    ? s.t('This word is above level')
                    : s.t('This word is {level} level', {
                        'level': pending.level!,
                      }),
                if (pending.declared != null)
                  s.t(', higher than the {declared} you set', {
                    'declared': pending.declared!,
                  }),
                s.t('. It may be hard for now.'),
              ].join(),
            ),
            ElevatedButton(
              key: const Key('above-level-add'),
              onPressed: _savingSense != null
                  ? null
                  : () => _add(pending.entry, pending.sense, true),
              child: Text(s.t('Add anyway')),
            ),
            TextButton(
              key: const Key('above-level-cancel'),
              onPressed: _savingSense != null
                  ? null
                  : () => setState(() => _aboveLevel = null),
              child: Text(s.t('Cancel')),
            ),
          ],
          if (_message != null || _addedWord != null) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(
              _addedWord != null
                  ? s.t('“{added}” was added to your words.', {
                      'added': _addedWord!,
                    })
                  : s.t(_message!),
              key: const Key('add-word-message'),
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
          ],
          if (_results case final results?) ...[
            if (results.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: AppSpacing.sm),
                child: Text(
                  s.t('This word is not in the dictionary yet.'),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ),
            for (final entry in results) ...[
              const SizedBox(height: AppSpacing.md),
              Text(
                [
                  entry.headword,
                  if (entry.level != null) entry.level!,
                ].join('  '),
                style: AppTypography.titleSmall.copyWith(
                  color: theme.textPrimary,
                ),
              ),
              Text(
                s.t('Choose the meaning you want to learn:'),
                style: AppTypography.caption.copyWith(
                  color: theme.textTertiary,
                ),
              ),
              for (final sense in entry.senses)
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        [
                          if (sense.partOfSpeech != null)
                            '(${sense.partOfSpeech})',
                          if (sense.reading != null) '[${sense.reading}]',
                          if (sense.meaning case final meaning?)
                            '$meaning (${sense.text})'
                          else
                            sense.text,
                        ].join(' '),
                        style: AppTypography.bodyMedium.copyWith(
                          color: theme.textPrimary,
                        ),
                      ),
                    ),
                    TextButton(
                      key: Key('add-sense-${sense.senseId}'),
                      onPressed: _savingSense == null
                          ? () => _add(entry, sense)
                          : null,
                      child: Text(s.t('Add')),
                    ),
                  ],
                ),
              if (entry.sourceName != null)
                Text(
                  '${s.t('Source:')} ${entry.sourceName}'
                  '${entry.sourceLicense == null ? '' : ', ${entry.sourceLicense}'}',
                  style: AppTypography.caption.copyWith(
                    color: theme.textTertiary,
                  ),
                ),
            ],
          ],
        ],
      ),
    );
  }
}

/// The dictionary's example when it has one, otherwise a sentence the
/// server has AI write and check. The learner sends no content; AI sentences are labelled.
class _WordExamples extends StatefulWidget {
  const _WordExamples({required this.word});
  final MyWord word;

  @override
  State<_WordExamples> createState() => _WordExamplesState();
}

class _WordExamplesState extends State<_WordExamples> {
  bool _open = false;
  bool _loading = false;
  bool _writing = false;
  String? _error;
  List<ExampleSentence>? _items;

  Future<void> _toggle() async {
    setState(() => _open = !_open);
    if (!_open || _items != null || _loading) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final items = await context.read<WordsRepository>().examples(
        widget.word.conceptId,
      );
      if (mounted) setState(() => _items = items);
    } catch (_) {
      if (mounted) setState(() => _error = 'Examples could not be loaded.');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _write() async {
    setState(() {
      _writing = true;
      _error = null;
    });
    try {
      final items = await context.read<WordsRepository>().writeExample(
        widget.word.conceptId,
      );
      if (mounted) setState(() => _items = items);
    } catch (_) {
      if (mounted) {
        setState(
          () => _error = 'An example could not be found right now. Please try again later.',
        );
      }
    } finally {
      if (mounted) setState(() => _writing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final items = _items;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TextButton(
          key: Key('examples-toggle-${widget.word.conceptId}'),
          onPressed: _toggle,
          child: Text(_open ? s.t('Hide examples') : s.t('Examples')),
        ),
        if (_open && _loading)
          Text(
            s.t('Loading examples…'),
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
          ),
        if (_open && _error != null)
          Text(
            s.t(_error!),
            key: const Key('examples-error'),
            style: AppTypography.bodySmall.copyWith(color: theme.error),
          ),
        if (_open && items != null) ...[
          for (final item in items) _ExampleView(example: item),
          if (items.isEmpty) ...[
            Text(
              s.t('This word has no example yet.'),
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
            TextButton(
              key: const Key('examples-write'),
              onPressed: _writing ? null : _write,
              child: Text(_writing ? s.t('Looking…') : s.t('Find an example')),
            ),
          ],
        ],
      ],
    );
  }
}

class _ExampleView extends StatelessWidget {
  const _ExampleView({required this.example});
  final ExampleSentence example;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final chars = example.text.runes.toList();
    final start = example.startCodepoint;
    final end = example.endCodepoint;
    final marked =
        start != null && end != null && start < end && end <= chars.length;
    final base = AppTypography.bodyMedium.copyWith(color: theme.textPrimary);
    String part(int from, int to) =>
        String.fromCharCodes(chars.sublist(from, to));
    final credit = example.aiGenerated
        ? s.t('Example written by AI')
        : [
            if (example.sourceName case final name?) '${s.t('Source:')} $name',
            ?example.licenseName,
            if (example.sourceKind == 'corpus')
              s.t('sentence by {author}', {
                'author': example.author ?? 'Tatoeba contributors',
              }),
          ].join(', ');
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          marked
              ? Text.rich(
                  TextSpan(
                    style: base,
                    children: [
                      TextSpan(text: part(0, start)),
                      TextSpan(
                        text: part(start, end),
                        style: base.copyWith(
                          fontWeight: FontWeight.w700,
                          decoration: TextDecoration.underline,
                        ),
                      ),
                      TextSpan(text: part(end, chars.length)),
                    ],
                  ),
                )
              : Text(example.text, style: base),
          if (example.translation case final translation?)
            Text(
              translation,
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
          if (credit.isNotEmpty)
            Text(
              credit,
              key: Key('example-credit-${example.id}'),
              style: AppTypography.caption.copyWith(color: theme.textTertiary),
            ),
        ],
      ),
    );
  }
}
