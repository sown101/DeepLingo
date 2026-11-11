import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../data/api_notebooks_repository.dart';
import '../data/api_words_repository.dart';
import '../domain/notebook_review.dart';
import '../domain/notebooks.dart';
import '../domain/words.dart';
import 'notebook_practice_questions.dart';

typedef _Question = ({
  NotebookReviewType type,
  NotebookMember word,
  List<NotebookMember>? pairs,
  NotebookOrderExample? order,
});

class NotebookPracticeRun extends StatefulWidget {
  const NotebookPracticeRun({
    required this.plan,
    required this.words,
    required this.language,
    required this.pronounce,
    super.key,
  });

  final NotebookReviewPlan plan;
  final List<NotebookMember> words;
  final String language;
  final Future<bool?> Function(NotebookMember) pronounce;

  @override
  State<NotebookPracticeRun> createState() => _NotebookPracticeRunState();
}

class _NotebookPracticeRunState extends State<NotebookPracticeRun> {
  late Future<List<_Question>> _questions = _prepare();
  final _typed = TextEditingController();
  final _missed = <String, String>{};
  int _index = 0, _correct = 0, _graded = 0;
  bool? _answer;
  bool _checked = false;
  Future<Map<String, NotebookWordImage>>? _images;

  Future<List<_Question>> _prepare() async {
    final words = widget.words;
    final types = widget.plan.extras;
    final wanted = widget.plan.conceptIds.toSet();
    final shuffled = words.where((word) => wanted.contains(word.id)).toList()
      ..shuffle();
    final pool = shuffled.take(maxNotebookPracticeQuestions).toList();
    if (pool.isEmpty || types.isEmpty) return [];
    final examples = <String, NotebookOrderExample?>{};
    if (types.contains(NotebookReviewType.order)) {
      final repo = context.read<WordsRepository>();
      await Future.wait(
        pool.map((word) async {
          try {
            final rows = await (repo is ApiWordsRepository
                ? repo.practiceExamples(word.id)
                : repo.examples(word.id));
            examples[word.id] = notebookOrderExample(rows, widget.language);
          } catch (_) {
            // A missing example leaves the other selected types available.
          }
        }),
      );
    }
    final count = (pool.length < types.length ? types.length : pool.length)
        .clamp(0, maxNotebookPracticeQuestions);
    final questions = <_Question>[];
    final alternatives = [
      ...pool,
      ...([...words]..shuffle()),
    ];
    for (var position = 0; position < count; position++) {
      final word = pool[position % pool.length];
      for (var offset = 0; offset < types.length; offset++) {
        final type = types[(position + offset) % types.length];
        final pairs = type == NotebookReviewType.match
            ? notebookMatchPairs([word, ...alternatives])
            : null;
        final order = type == NotebookReviewType.order
            ? examples[word.id]
            : null;
        final available = switch (type) {
          NotebookReviewType.match =>
            notebookShortGloss(word).isNotEmpty && pairs!.length >= 2,
          NotebookReviewType.order => order != null,
          NotebookReviewType.write => notebookShortGloss(word).isNotEmpty,
          NotebookReviewType.speak => true,
          _ => false,
        };
        if (available) {
          questions.add((type: type, word: word, pairs: pairs, order: order));
          break;
        }
      }
    }
    return questions;
  }

  void _again() => setState(() {
    _index = 0;
    _correct = 0;
    _graded = 0;
    _missed.clear();
    _answer = null;
    _checked = false;
    _typed.clear();
    _images = null;
    _questions = _prepare();
  });

  void _next(NotebookMember word) => setState(() {
    if (_checked) {
      _graded++;
      if (_answer == true) {
        _correct++;
      } else {
        _missed[word.id] = word.text;
      }
    }
    _index++;
    _answer = null;
    _checked = false;
    _typed.clear();
  });

  void _back() {
    if (context.canPop()) {
      context.pop();
      return;
    }
    final scope = widget.plan.scope;
    context.go(
      isNotebookReviewGroup(scope)
          ? '${AppRoutes.notebooks}/${Uri.encodeComponent(scope)}'
          : AppRoutes.myWords,
    );
  }

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return FutureBuilder<List<_Question>>(
      future: _questions,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return Center(child: Text(s.t('Getting your questions ready…')));
        }
        final questions = snapshot.data ?? const <_Question>[];
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (_index >= questions.length)
              AppCard(child: _summary(s, questions.isEmpty))
            else
              _questionCard(s, questions),
          ],
        );
      },
    );
  }

  Widget _summary(ReviewStrings s, bool empty) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (empty)
        Text(s.t(missingPracticeMaterial))
      else ...[
        Text(
          '$_correct/$_graded',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        Text(s.t('You finished this practice.')),
        Text(
          s.t(
            'Extra practice does not change your review schedule or word levels.',
          ),
        ),
        if (_missed.isNotEmpty) ...[
          Text(s.t('Worth another look')),
          Wrap(
            spacing: 6,
            children: [
              for (final word in _missed.values) Chip(label: Text(word)),
            ],
          ),
        ],
      ],
      TextButton(onPressed: _back, child: Text(s.t('Back to notebook'))),
      if (!empty)
        TextButton(onPressed: _again, child: Text(s.t('Practise again'))),
      if (widget.plan.reviewHref case final review?)
        FilledButton(
          onPressed: () => context.go(review.toString(), extra: true),
          child: Text(s.t('Continue to scheduled review')),
        ),
    ],
  );

  Widget _questionCard(ReviewStrings s, List<_Question> questions) {
    final question = questions[_index];
    final word = question.word;
    final speak = question.type == NotebookReviewType.speak;
    final imageIds = {
      for (final item in questions)
        if (item.type == NotebookReviewType.write ||
            item.type == NotebookReviewType.speak)
          item.word.id,
    };
    final showImage =
        widget.plan.images &&
        (speak || question.type == NotebookReviewType.write);
    void answer(bool? value) => setState(() => _answer = value);
    final correctText = switch (question.type) {
      NotebookReviewType.order => question.order!.$2.join(
        widget.language.startsWith('zh') ? '' : ' ',
      ),
      NotebookReviewType.write => '${word.text} — ${notebookShortGloss(word)}',
      _ => null,
    };
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LinearProgressIndicator(value: _index / questions.length),
          Text('${_index + 1}/${questions.length}'),
          if (showImage)
            FutureBuilder<Map<String, NotebookWordImage>>(
              future: _images ??= context.read<ApiNotebooksRepository>().images(
                imageIds.toList(),
              ),
              builder: (context, snapshot) {
                final image = snapshot.data?[word.id];
                if (image == null) return const SizedBox.shrink();
                final credit = [?image.creator, ?image.license].join(' · ');
                return Column(
                  children: [
                    Image.network(
                      image.url.toString(),
                      height: 120,
                      errorBuilder: (_, _, _) => const SizedBox.shrink(),
                    ),
                    if (credit.isNotEmpty) Text(credit),
                  ],
                );
              },
            ),
          switch (question.type) {
            NotebookReviewType.match => NotebookMatchQuestion(
              key: ValueKey(_index),
              words: question.pairs!,
              onAnswer: answer,
              locked: _checked,
            ),
            NotebookReviewType.order => NotebookOrderBank(
              key: ValueKey(_index),
              example: question.order!.$1,
              answer: question.order!.$2,
              onAnswer: answer,
              locked: _checked,
            ),
            NotebookReviewType.write => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(s.t('Write the word with this meaning')),
                Text(notebookShortGloss(word)),
                TextField(
                  controller: _typed,
                  enabled: !_checked,
                  decoration: InputDecoration(labelText: s.t('Type the word')),
                  onChanged: (typed) =>
                      answer(notebookTypedAnswer(typed, word)),
                ),
              ],
            ),
            NotebookReviewType.speak => Column(
              children: [
                Text(s.t('Say this word out loud')),
                Text(word.text),
                if (widget.plan.reading && word.reading != null)
                  Text(word.reading!),
                TextButton(
                  onPressed: () async {
                    final result = await widget.pronounce(word);
                    if (mounted && result != null) {
                      setState(() {
                        _answer = _answer == true || result;
                        _checked = true;
                      });
                    }
                  },
                  child: Text(s.t('Pronunciation practice')),
                ),
              ],
            ),
            _ => const SizedBox.shrink(),
          },
          if (_checked)
            Text(
              _answer == true
                  ? s.t('Correct')
                  : widget.plan.showAnswer && correctText != null
                  ? s.t('Not quite · Answer: {answer}', {'answer': correctText})
                  : s.t('Not quite'),
            ),
          FilledButton(
            onPressed: _checked || speak
                ? () => _next(word)
                : _answer == null
                ? null
                : () => setState(() => _checked = true),
            child: Text(
              _checked
                  ? s.t('Continue')
                  : speak
                  ? s.t('Skip')
                  : s.t('Check'),
            ),
          ),
        ],
      ),
    );
  }
}
