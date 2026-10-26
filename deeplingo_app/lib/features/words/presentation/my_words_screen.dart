import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/errors/app_failure.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_chip.dart';
import '../../../design_system/components/app_empty_state.dart';
import '../../../design_system/components/app_error_state.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../domain/words.dart';

enum _Filter { all, saved, known }

/// ADR-020 My words: saved words (practised first) and words proved known in a quick
/// check (left out of new practice). Adding by hand picks one dictionary sense; the
/// server resolves the Concept. Removing a known word offers it in practice again.
class MyWordsScreen extends StatefulWidget {
  const MyWordsScreen({super.key});

  @override
  State<MyWordsScreen> createState() => _MyWordsScreenState();
}

class _MyWordsScreenState extends State<MyWordsScreen> {
  _Filter _filter = _Filter.all;
  String? _language;
  List<MyWord>? _words;
  AppFailure? _failure;
  bool _loading = true;
  final Set<String> _removing = {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final profile = await context.read<OnboardingRepository>().loadProfile();
      final language = profile.learningLanguageCode;
      if (!mounted) return;
      final words = await context.read<WordsRepository>().list(
        languageCode: language,
      );
      if (!mounted) return;
      setState(() {
        _language = language;
        _words = words;
      });
    } on AppFailure catch (failure) {
      if (mounted) setState(() => _failure = failure);
    } catch (_) {
      if (mounted) setState(() => _failure = const UnknownFailure());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _remove(MyWord word) async {
    setState(() => _removing.add(word.conceptId));
    try {
      await context.read<WordsRepository>().remove(word.conceptId);
      if (!mounted) return;
      setState(
        () => _words = [
          for (final item in _words ?? const <MyWord>[])
            if (item.conceptId != word.conceptId) item,
        ],
      );
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('That word could not be removed. Please try again.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _removing.remove(word.conceptId));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final all = _words ?? const <MyWord>[];
    final shown = switch (_filter) {
      _Filter.all => all,
      _Filter.saved => [
        for (final w in all)
          if (w.list == WordList.saved) w,
      ],
      _Filter.known => [
        for (final w in all)
          if (w.list == WordList.known) w,
      ],
    };
    int count(WordList list) => all.where((w) => w.list == list).length;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('My words')),
      body: SafeArea(
        child: _loading && _words == null
            ? const AppLoading(message: 'Loading your words…')
            : _failure != null && _words == null
            ? Padding(
                padding: AppSpacing.screenPadding,
                child: AppErrorState(failure: _failure!, onRetry: _load),
              )
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView(
                  padding: AppSpacing.screenPadding,
                  children: [
                    Text(
                      'Saved words come first in your practice. Words you '
                      'proved you know are left out of new practice and only '
                      'come back in spaced reviews.',
                      style: AppTypography.bodySmall.copyWith(
                        color: theme.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    if (_language case final language?)
                      _AddWord(
                        languageCode: language,
                        onAdded: (word) => setState(
                          () => _words = [
                            word,
                            for (final item in all)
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
                          label: 'All · ${all.length}',
                          isSelected: _filter == _Filter.all,
                          onTap: () => setState(() => _filter = _Filter.all),
                        ),
                        AppChip(
                          key: const Key('words-filter-saved'),
                          label: 'Saved · ${count(WordList.saved)}',
                          isSelected: _filter == _Filter.saved,
                          onTap: () => setState(() => _filter = _Filter.saved),
                        ),
                        AppChip(
                          key: const Key('words-filter-known'),
                          label: 'Known · ${count(WordList.known)}',
                          isSelected: _filter == _Filter.known,
                          onTap: () => setState(() => _filter = _Filter.known),
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.md),
                    if (shown.isEmpty)
                      AppEmptyState(
                        icon: Icons.bookmark_border_rounded,
                        title: _filter == _Filter.known
                            ? 'No known words yet'
                            : 'No saved words yet',
                        message: _filter == _Filter.known
                            ? 'Tap a highlighted word while watching and '
                                  'choose “I know this”.'
                            : 'Tap any word in a transcript and choose '
                                  '“Add to my words”, or add one above.',
                      ),
                    for (final word in shown) ...[
                      _WordCard(
                        word: word,
                        busy: _removing.contains(word.conceptId),
                        onRemove: () => _remove(word),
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
  });
  final MyWord word;
  final bool busy;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final known = word.list == WordList.known;
    final details = [
      word.masteryOverall == null
          ? 'Not practised yet'
          : 'Mastery ${(word.masteryOverall! * 100).round()}%',
      if (word.nextReviewAt case final due?)
        'next review ${due.toLocal().day}/${due.toLocal().month}',
    ].join(' · ');
    return AppCard(
      key: Key('word-${word.conceptId}'),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        word.text,
                        style: AppTypography.titleMedium.copyWith(
                          color: theme.textPrimary,
                        ),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.sm),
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
                        known ? 'Known' : 'Saved',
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
                  style: AppTypography.caption.copyWith(
                    color: theme.textTertiary,
                  ),
                ),
                if (word.saved) _WordExamples(word: word),
              ],
            ),
          ),
          IconButton(
            tooltip: 'Remove ${word.text}',
            onPressed: busy ? null : onRemove,
            icon: const Icon(Icons.delete_outline_rounded),
          ),
        ],
      ),
    );
  }
}

class _AddWord extends StatefulWidget {
  const _AddWord({required this.languageCode, required this.onAdded});
  final String languageCode;
  final ValueChanged<MyWord> onAdded;

  @override
  State<_AddWord> createState() => _AddWordState();
}

class _AddWordState extends State<_AddWord> {
  final _query = TextEditingController();
  List<DictionaryEntryResult>? _results;
  bool _searching = false;
  String? _message;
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
              ? 'Too many lookups. Please wait a moment.'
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

  Future<void> _add(DictionaryEntryResult entry, DictionarySense sense) async {
    setState(() => _savingSense = sense.senseId);
    try {
      final word = await context.read<WordsRepository>().save(
        SaveFromDictionary(
          languageCode: widget.languageCode,
          entryId: entry.entryId,
          senseId: sense.senseId,
        ),
      );
      if (!mounted) return;
      widget.onAdded(word);
      setState(() => _message = '“${word.text}” was added to your words.');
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
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: TextField(
                  key: const Key('add-word-query'),
                  controller: _query,
                  maxLength: 80,
                  textInputAction: TextInputAction.search,
                  onSubmitted: (_) => _search(),
                  decoration: const InputDecoration(
                    hintText: 'Add a word, e.g. “take off”',
                    counterText: '',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: AppSpacing.sm),
              AppSecondaryButton(
                key: const Key('add-word-search'),
                label: 'Search',
                fullWidth: false,
                isLoading: _searching,
                onPressed: _searching ? null : _search,
              ),
            ],
          ),
          if (_message case final message?) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(
              message,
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
                  'This word is not in the dictionary yet.',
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
                'Choose the meaning you want to learn:',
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
                      child: const Text('Add'),
                    ),
                  ],
                ),
              if (entry.sourceName != null)
                Text(
                  'Source: ${entry.sourceName}'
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

/// ADR-020 section 4: the dictionary's example when it has one, otherwise a sentence the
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
        setState(() => _error = 'An example could not be found right now.');
      }
    } finally {
      if (mounted) setState(() => _writing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final items = _items;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TextButton(
          key: Key('examples-toggle-${widget.word.conceptId}'),
          onPressed: _toggle,
          child: Text(_open ? 'Hide examples' : 'Examples'),
        ),
        if (_open && _loading)
          Text(
            'Loading examples…',
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
          ),
        if (_open && _error != null)
          Text(
            _error!,
            key: const Key('examples-error'),
            style: AppTypography.bodySmall.copyWith(color: theme.error),
          ),
        if (_open && items != null) ...[
          for (final item in items) _ExampleView(example: item),
          if (items.isNotEmpty)
            TextButton(
              key: Key('practise-${widget.word.conceptId}'),
              onPressed: () => context.push(
                AppRoutes.examplePracticePath(widget.word.conceptId),
              ),
              child: const Text('Practise this word'),
            ),
          if (items.isEmpty) ...[
            Text(
              'This word has no example yet.',
              style: AppTypography.bodySmall.copyWith(
                color: theme.textSecondary,
              ),
            ),
            TextButton(
              key: const Key('examples-write'),
              onPressed: _writing ? null : _write,
              child: Text(_writing ? 'Looking…' : 'Find an example'),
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
    final chars = example.text.runes.toList();
    final start = example.startCodepoint;
    final end = example.endCodepoint;
    final marked =
        start != null && end != null && start < end && end <= chars.length;
    final base = AppTypography.bodyMedium.copyWith(color: theme.textPrimary);
    String part(int from, int to) =>
        String.fromCharCodes(chars.sublist(from, to));
    final credit = example.aiGenerated
        ? 'Example written by AI'
        : [
            if (example.sourceName case final name?) 'Source: $name',
            ?example.licenseName,
            if (example.sourceKind == 'corpus')
              'sentence by ${example.author ?? 'Tatoeba contributors'}',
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
