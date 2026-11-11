import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';

const missingPracticeMaterial =
    'These words have nothing to practise this way yet. An example sentence or a meaning is missing.';

String _gloss(NotebookMember word) => word.gloss?.split(';').first.trim() ?? '';

class NotebookMatchQuestion extends StatefulWidget {
  const NotebookMatchQuestion({required this.words, super.key});

  final List<NotebookMember> words;

  @override
  State<NotebookMatchQuestion> createState() => _NotebookMatchQuestionState();
}

class _NotebookMatchQuestionState extends State<NotebookMatchQuestion> {
  late final _words = _distinctPairs();
  late final _meanings = [..._words]..shuffle();
  final _matched = <String>{};
  String? _selected;
  bool _wrong = false;

  List<NotebookMember> _distinctPairs() {
    final terms = <String>{};
    final meanings = <String>{};
    return [
      for (final word in widget.words)
        if (_gloss(word).isNotEmpty &&
            !terms.contains(word.text) &&
            !meanings.contains(_gloss(word)) &&
            terms.add(word.text) &&
            meanings.add(_gloss(word)))
          word,
    ].take(4).toList();
  }

  void _match(String id) => setState(() {
    _wrong = id != _selected;
    if (!_wrong) _matched.add(id);
    _selected = null;
  });

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    if (_words.length < 2) return Text(s.t(missingPracticeMaterial));
    final theme = context.appTheme;
    ButtonStyle pairStyle(String id) => OutlinedButton.styleFrom(
      backgroundColor: _selected == id ? theme.primaryContainer : null,
      disabledBackgroundColor: _matched.contains(id)
          ? theme.successContainer
          : null,
      disabledForegroundColor: _matched.contains(id) ? theme.onSuccess : null,
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
    );
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(s.t('Match each word with its meaning')),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final word in _words)
                      Semantics(
                        selected: _selected == word.id,
                        child: OutlinedButton(
                          style: pairStyle(word.id),
                          onPressed: _matched.contains(word.id)
                              ? null
                              : () => setState(() {
                                  _selected = word.id;
                                  _wrong = false;
                                }),
                          child: Text(word.text),
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final word in _meanings)
                      OutlinedButton(
                        style: pairStyle(word.id),
                        onPressed:
                            _selected == null || _matched.contains(word.id)
                            ? null
                            : () => _match(word.id),
                        child: Text(_gloss(word)),
                      ),
                  ],
                ),
              ),
            ],
          ),
          if (_wrong) Text(s.t('Those two do not match. Try again.')),
          if (_matched.length == _words.length) Text(s.t('Correct')),
        ],
      ),
    );
  }
}

class NotebookOrderQuestion extends StatefulWidget {
  const NotebookOrderQuestion({
    required this.language,
    required this.load,
    super.key,
  });

  final String language;
  final Future<List<ExampleSentence>> Function() load;

  @override
  State<NotebookOrderQuestion> createState() => _NotebookOrderQuestionState();
}

class _NotebookOrderQuestionState extends State<NotebookOrderQuestion> {
  late Future<(ExampleSentence, List<String>)?> _question = _read();

  Future<(ExampleSentence, List<String>)?> _read() async {
    final examples = await widget.load();
    final candidates =
        [for (final example in examples) (example, _parts(example.text))]
            .where(
              (item) =>
                  item.$2.length >= 3 &&
                  item.$2.length <= 12 &&
                  item.$2.toSet().length > 1,
            )
            .toList()
          ..sort((left, right) => left.$2.length.compareTo(right.$2.length));
    return candidates.firstOrNull;
  }

  List<String> _parts(String sentence) {
    if (widget.language.startsWith('zh')) {
      return sentence
          .replaceAll(RegExp(r'[\p{P}\p{S}\s]', unicode: true), '')
          .characters
          .toList();
    }
    return sentence
        .trim()
        .split(RegExp(r'\s+'))
        .map(
          (part) =>
              part.replaceAll(RegExp(r'^\p{P}+|\p{P}+$', unicode: true), ''),
        )
        .where((part) => part.isNotEmpty)
        .toList();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return FutureBuilder(
      future: _question,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return Text(s.t('Loading…'));
        }
        if (snapshot.hasError) {
          return TextButton(
            onPressed: () => setState(() => _question = _read()),
            child: Text(s.t('Retry')),
          );
        }
        final question = snapshot.data;
        if (question == null) return Text(s.t(missingPracticeMaterial));
        return _OrderBank(example: question.$1, answer: question.$2);
      },
    );
  }
}

class _OrderBank extends StatefulWidget {
  const _OrderBank({required this.example, required this.answer});
  final ExampleSentence example;
  final List<String> answer;

  @override
  State<_OrderBank> createState() => _OrderBankState();
}

class _OrderBankState extends State<_OrderBank> {
  late final _bank = _shuffle();
  final _picked = <int>[];

  List<int> _shuffle() {
    final bank = List.generate(widget.answer.length, (i) => i)..shuffle();
    if (bank.indexed.every(
      (entry) => widget.answer[entry.$1] == widget.answer[entry.$2],
    )) {
      final different = bank.indexWhere(
        (id) => widget.answer[id] != widget.answer[bank.first],
      );
      final first = bank[0];
      bank[0] = bank[different];
      bank[different] = first;
    }
    return bank;
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final chipStyle = OutlinedButton.styleFrom(
      minimumSize: const Size(44, 44),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    );
    final complete = _picked.length == _bank.length;
    final correct =
        complete &&
        _picked.indexed.every(
          (entry) => widget.answer[entry.$1] == widget.answer[entry.$2],
        );
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s.t('Put the sentence in order')),
          if (widget.example.translation case final translation?)
            Text(translation),
          const Divider(),
          Wrap(
            key: const Key('notebook-order-picked'),
            spacing: 6,
            children: [
              for (final index in _picked)
                OutlinedButton(
                  style: chipStyle,
                  onPressed: () => setState(() => _picked.remove(index)),
                  child: Text(widget.answer[index]),
                ),
            ],
          ),
          const Divider(),
          Wrap(
            key: const Key('notebook-order-bank'),
            spacing: 6,
            children: [
              for (final index in _bank.where((i) => !_picked.contains(i)))
                OutlinedButton(
                  style: chipStyle,
                  onPressed: () => setState(() => _picked.add(index)),
                  child: Text(widget.answer[index]),
                ),
            ],
          ),
          if (complete) Text(s.t(correct ? 'Correct' : 'Not quite')),
          if (widget.example.sourceName case final source?)
            Text([source, ?widget.example.licenseName].join(' · ')),
        ],
      ),
    );
  }
}
