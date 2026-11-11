import 'package:deeplingo_app/features/review/domain/grammar_review.dart';
import 'package:deeplingo_app/features/review/presentation/screens/grammar_shelf.dart';
import 'package:deeplingo_app/features/words/domain/notebooks.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
import 'package:deeplingo_app/features/words/presentation/notebook_practice_questions.dart';
import 'package:deeplingo_app/features/words/presentation/notebook_stroke_guide.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Future<void> _open(WidgetTester tester, Widget child) =>
    tester.pumpWidget(MaterialApp(home: Scaffold(body: child)));

NotebookMember _word(int id, String text, String gloss) =>
    NotebookMember.fromJson({
      'concept_id': '00000000-0000-0000-0000-00000000000$id',
      'text': text,
      'gloss': gloss,
      'rung': 0,
      'status': 'active',
    });

void main() {
  testWidgets('matching lets the learner recover from a wrong pair', (
    tester,
  ) async {
    await _open(
      tester,
      NotebookMatchQuestion(
        words: [
          _word(1, 'cat', 'feline; other gloss'),
          _word(2, 'dog', 'canine'),
          _word(3, 'kitten', 'feline'),
        ],
      ),
    );
    expect(find.text('kitten'), findsNothing);
    await tester.tap(find.text('cat'));
    await tester.pump();
    await tester.tap(find.text('canine'));
    await tester.pump();
    expect(find.text('Those two do not match. Try again.'), findsOneWidget);
    await tester.tap(find.text('cat'));
    await tester.pump();
    await tester.tap(find.text('feline'));
    await tester.pump();
    await tester.tap(find.text('dog'));
    await tester.pump();
    await tester.tap(find.text('canine'));
    await tester.pump();
    expect(find.text('Correct'), findsOneWidget);
  });

  testWidgets('sentence order handles punctuation and repeated chips', (
    tester,
  ) async {
    await _open(
      tester,
      NotebookOrderQuestion(
        language: 'en',
        load: () async => const [
          ExampleSentence(
            id: 'example',
            text: 'Go, go, go, home!',
            translation: 'Example translation',
            sourceKind: 'dictionary',
            aiGenerated: false,
            sourceName: 'Fixture dictionary',
          ),
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Example translation'), findsOneWidget);
    expect(find.text('Fixture dictionary'), findsOneWidget);
    final bank = find.byKey(const Key('notebook-order-bank'));
    for (final chip in ['Go', 'go', 'go', 'home']) {
      await tester.tap(
        find.descendant(of: bank, matching: find.text(chip)).first,
      );
      await tester.pump();
    }
    expect(find.text('Correct'), findsOneWidget);
    await tester.tap(
      find.descendant(
        of: find.byKey(const Key('notebook-order-picked')),
        matching: find.text('home'),
      ),
    );
    await tester.pump();
    expect(find.text('Correct'), findsNothing);
    expect(
      find.descendant(of: bank, matching: find.text('home')),
      findsOneWidget,
    );
  });

  testWidgets('stroke order reads only the selected Han character on demand', (
    tester,
  ) async {
    final requested = <String>[];
    await _open(
      tester,
      NotebookStrokeGuide(
        text: '你好!',
        load: (character) async {
          requested.add(character);
          return decodeNotebookStrokes({
            'medians': [
              [
                [200, 600],
                [200, 400],
              ],
            ],
          });
        },
      ),
    );
    expect(requested, isEmpty);
    expect(find.text('!'), findsNothing);
    await tester.tap(find.text('好'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Show stroke order'));
    await tester.pumpAndSettle();
    expect(requested, ['好']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('grammar shelf shows lesson data and selects the same point', (
    tester,
  ) async {
    final point = GrammarPoint.parse({
      'key': 'zh.hsk1.negation',
      'title': 'Negation',
      'topic_key': 'syntax',
      'correct_count': 1,
      'incorrect_count': 0,
      'lesson': {
        'summary': 'Negate the predicate.',
        'rules': ['Put 不 before the verb.'],
        'examples': [
          {'text': '我不去。', 'meaning': 'I am not going.'},
        ],
        'mistakes': [
          {'wrong': '我去不。', 'right': '我不去。', 'why': 'Word order'},
        ],
      },
    });
    GrammarPoint? selection;
    await _open(
      tester,
      SingleChildScrollView(
        child: GrammarShelf(
          catalog: GrammarCatalog(
            'zh',
            'vi',
            ['HSK1'],
            'a' * 64,
            const [GrammarTopic('syntax', 'Syntax')],
            [point],
            const [],
          ),
          level: 'HSK1',
          busy: false,
          failed: false,
          onLevel: (_) {},
          onPractise: (point) => selection = point,
        ),
      ),
    );
    await tester.tap(find.text('Negation'));
    await tester.pumpAndSettle();
    expect(find.text('Negate the predicate.'), findsOneWidget);
    expect(find.text('Put 不 before the verb.'), findsOneWidget);
    expect(find.text('I am not going.'), findsOneWidget);
    expect(find.textContaining('Word order'), findsOneWidget);
    final practise = find.byKey(const Key('grammar-practise-point'));
    await tester.ensureVisible(practise);
    await tester.tap(practise);
    expect(selection, same(point));
  });
}
