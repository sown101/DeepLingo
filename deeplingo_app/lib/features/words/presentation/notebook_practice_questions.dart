import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';

const missingPracticeMaterial =
    'These words have nothing to practise this way yet. An example sentence or a meaning is missing.';

String notebookShortGloss(NotebookMember word) =>
    word.gloss?.split(';').first.trim() ?? '';

List<NotebookMember> notebookMatchPairs(Iterable<NotebookMember> words) {
  final terms = <String>{};
  final meanings = <String>{};
  final pairs = <NotebookMember>[];
  for (final word in words) {
    final gloss = notebookShortGloss(word);
    if (gloss.isEmpty || terms.contains(word.text) || !meanings.add(gloss)) {
      continue;
    }
    terms.add(word.text);
    pairs.add(word);
    if (pairs.length == 4) break;
  }
  return pairs;
}

class NotebookMatchQuestion extends StatefulWidget {
  const NotebookMatchQuestion({
    required this.words,
    this.onAnswer,
    this.locked = false,
    super.key,
  });

  final List<NotebookMember> words;
  final ValueChanged<bool?>? onAnswer;
  final bool locked;

  @override
  State<NotebookMatchQuestion> createState() => _NotebookMatchQuestionState();
}

class _NotebookMatchQuestionState extends State<NotebookMatchQuestion> {
  late final _words = notebookMatchPairs(widget.words);
  late final _meanings = [..._words]..shuffle();
  final _matched = <String>{};
  String? _selected;
  bool _wrong = false, _missed = false;

  void _match(String id) {
    setState(() {
      _wrong = id != _selected;
      if (_wrong) {
        _missed = true;
      } else {
        _matched.add(id);
      }
      _selected = null;
    });
    if (_matched.length == _words.length) widget.onAnswer?.call(!_missed);
  }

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
                          onPressed: widget.locked || _matched.contains(word.id)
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
                            widget.locked ||
                                _selected == null ||
                                _matched.contains(word.id)
                            ? null
                            : () => _match(word.id),
                        child: Text(notebookShortGloss(word)),
                      ),
                  ],
                ),
              ),
            ],
          ),
          if (_wrong) Text(s.t('Those two do not match. Try again.')),
          if (_matched.length == _words.length && widget.onAnswer == null)
            Text(s.t('Correct')),
        ],
      ),
    );
  }
}

bool? notebookTypedAnswer(String typed, NotebookMember word) {
  String normalize(String input) => input
      .trim()
      .toLowerCase()
      .replaceAll(RegExp(r'\p{P}+$', unicode: true), '')
      .replaceAll(RegExp(r'\s+'), ' ');
  final answer = normalize(typed);
  if (answer.isEmpty) return null;
  return answer == normalize(word.text) ||
      (word.traditional != null && answer == normalize(word.traditional!));
}

typedef NotebookOrderExample = (ExampleSentence, List<String>);

NotebookOrderExample? notebookOrderExample(
  List<ExampleSentence> examples,
  String language,
) {
  final candidates =
      [
            for (final example in examples)
              (example, _parts(example.text, language)),
          ]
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

List<String> _parts(String sentence, String language) {
  if (language.startsWith('zh')) {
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

  Future<NotebookOrderExample?> _read() async =>
      notebookOrderExample(await widget.load(), widget.language);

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
        return NotebookOrderBank(example: question.$1, answer: question.$2);
      },
    );
  }
}

class NotebookOrderBank extends StatefulWidget {
  const NotebookOrderBank({
    required this.example,
    required this.answer,
    this.onAnswer,
    this.locked = false,
    super.key,
  });
  final ExampleSentence example;
  final List<String> answer;
  final ValueChanged<bool?>? onAnswer;
  final bool locked;

  @override
  State<NotebookOrderBank> createState() => _OrderBankState();
}

class _OrderBankState extends State<NotebookOrderBank> {
  late final _bank = _shuffle();
  final _picked = <int>[];

  bool? get _answer => _picked.length != _bank.length
      ? null
      : _picked.indexed.every(
          (entry) => widget.answer[entry.$1] == widget.answer[entry.$2],
        );

  void _pick(int index, {required bool remove}) {
    setState(() {
      if (remove) {
        _picked.remove(index);
      } else {
        _picked.add(index);
      }
    });
    widget.onAnswer?.call(_answer);
  }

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
                  onPressed: widget.locked
                      ? null
                      : () => _pick(index, remove: true),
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
                  onPressed: widget.locked
                      ? null
                      : () => _pick(index, remove: false),
                  child: Text(widget.answer[index]),
                ),
            ],
          ),
          if (widget.onAnswer == null && _answer != null)
            Text(s.t(_answer! ? 'Correct' : 'Not quite')),
          if (widget.example.sourceName case final source?)
            Text([source, ?widget.example.licenseName].join(' · ')),
        ],
      ),
    );
  }
}
