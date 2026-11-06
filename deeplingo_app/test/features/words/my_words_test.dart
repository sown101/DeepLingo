import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/onboarding/domain/onboarding_repository.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
import 'package:deeplingo_app/features/words/presentation/my_words_screen.dart';
import 'package:deeplingo_app/features/words/presentation/word_actions.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

const _rawWord = {
  'concept_id': 'c1',
  'language_code': 'en',
  'text': 'give up',
  'kind': 'expression',
  'gloss': 'To stop trying.',
  'list': 'saved',
  'saved': true,
  'save_source': 'lookup',
  'added_at': '2026-10-16T00:00:00Z',
  'status': 'active',
  'rung': 0,
  'mastery_state': null,
  'mastery_overall': null,
  'next_review_at': null,
};

MyWord _word({
  String id = 'c1',
  String text = 'give up',
  String list = 'saved',
  double? overall,
}) => MyWord.fromJson({
  ..._rawWord,
  'concept_id': id,
  'text': text,
  'list': list,
  'status': list == 'known' ? 'known' : 'active',
  'rung': list == 'known' ? 3 : 0,
  'mastery_overall': overall,
});

class _Words implements WordsRepository {
  _Words(this.words);
  List<MyWord> words;
  final List<SaveWordRequest> saved = [];
  final List<String> removed = [];
  final List<(String, String)> searches = [];
  List<ExampleSentence> stored = [];
  List<ExampleSentence> written = [];
  final List<String> writes = [];
  bool writeFails = false;

  @override
  Future<List<ExampleSentence>> examples(String conceptId) async => stored;

  @override
  Future<List<ExampleSentence>> writeExample(String conceptId) async {
    writes.add(conceptId);
    if (writeFails) throw const ServerFailure();
    return stored = written;
  }

  @override
  Future<List<MyWord>> list({String? languageCode}) async => words;

  @override
  Future<void> remove(String conceptId) async => removed.add(conceptId);

  @override
  Future<MyWord> save(SaveWordRequest request) async {
    saved.add(request);
    return _word(id: 'c9', text: 'take off');
  }

  @override
  Future<List<DictionaryEntryResult>> search(
    String languageCode,
    String query,
  ) async {
    searches.add((languageCode, query));
    return [
      DictionaryEntryResult.fromJson({
        'entry_id': 'e1',
        'headword': 'take off',
        'level': 'A2',
        'source_name': 'Wiktionary',
        'source_license': 'CC BY-SA 4.0',
        'senses': [
          {
            'sense_id': 's1',
            'text': 'To leave the ground.',
            'part_of_speech': 'verb',
            'meaning': 'cất cánh',
          },
        ],
      }),
    ];
  }
}

class _Onboarding implements OnboardingRepository {
  @override
  Future<LearnerLanguageProfile> loadProfile() async =>
      const LearnerLanguageProfile(
        learningLanguageCode: 'en',
        supportLanguageCode: 'vi',
        isComplete: true,
      );

  @override
  Future<List<SupportedLanguage>> loadSupportedLanguages() async => const [];

  @override
  Future<LearnerLanguageProfile> saveProfile(LanguageSelection selection) =>
      throw UnimplementedError();
}

Widget _app(_Words words, Widget child) => MultiRepositoryProvider(
  providers: [
    RepositoryProvider<WordsRepository>.value(value: words),
    RepositoryProvider<OnboardingRepository>.value(value: _Onboarding()),
  ],
  child: MaterialApp(theme: AppTheme.lightTheme, home: child),
);

void main() {
  test('words parse the server view and reject an unknown list', () {
    expect(_word().list, WordList.saved);
    expect(
      () => MyWord.fromJson({..._rawWord, 'list': 'mastered'}),
      throwsFormatException,
    );
    expect(
      () => MyWord.fromJson({..._rawWord, 'saved': 'yes'}),
      throwsFormatException,
    );
  });

  test('save requests carry selectors only', () {
    const lookup = SaveFromLookup(
      libraryItemId: 'l',
      segmentId: 's',
      start: 2,
      end: 5,
      senseId: 'x',
    );
    expect(lookup.toJson().keys, {
      'source',
      'library_item_id',
      'segment_id',
      'start_codepoint',
      'end_codepoint',
      'sense_id',
    });
    expect(lookup.toJson().containsKey('concept_id'), isFalse);
    expect(lookup.toJson().containsKey('list'), isFalse);
  });

  testWidgets('My words lists, filters, removes and adds by dictionary sense', (
    tester,
  ) async {
    final words = _Words([
      _word(),
      _word(id: 'c2', text: 'airport', list: 'known', overall: .8),
    ]);
    await tester.pumpWidget(_app(words, const MyWordsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('give up'), findsOneWidget);
    expect(find.textContaining('R3 · Used with a hint'), findsOneWidget);
    await tester.tap(find.byKey(const Key('words-filter-known')));
    await tester.pump();
    expect(find.text('give up'), findsNothing);
    expect(find.text('airport'), findsOneWidget);

    await tester.tap(find.byTooltip('Remove airport'));
    await tester.pumpAndSettle();
    expect(words.removed, ['c2']);
    expect(find.text('airport'), findsNothing);

    await tester.tap(find.byKey(const Key('words-filter-all')));
    await tester.enterText(find.byKey(const Key('add-word-query')), 'take off');
    await tester.tap(find.byKey(const Key('add-word-search')));
    await tester.pumpAndSettle();
    expect(words.searches, [('en', 'take off')]);
    expect(
      find.textContaining('cất cánh (To leave the ground.)'),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('add-sense-s1')));
    await tester.pumpAndSettle();
    final request = words.saved.single as SaveFromDictionary;
    expect(
      (request.languageCode, request.entryId, request.senseId),
      ('en', 'e1', 's1'),
    );
    expect(find.textContaining('was added to your words'), findsOneWidget);
  });

  testWidgets('word actions save once and offer the known check', (
    tester,
  ) async {
    final words = _Words([]);
    var checks = 0;
    await tester.pumpWidget(
      _app(
        words,
        Scaffold(
          body: WordActions(
            request: const SaveFromOccurrence(
              libraryItemId: 'l',
              learningObjectId: 'o',
            ),
            onKnownCheck: () => checks++,
          ),
        ),
      ),
    );
    await tester.tap(find.byKey(const Key('save-word')));
    await tester.pumpAndSettle();
    expect(words.saved.single, isA<SaveFromOccurrence>());
    expect(find.text('Saved to my words'), findsOneWidget);
    await tester.tap(find.byKey(const Key('save-word')));
    await tester.pump();
    expect(words.saved, hasLength(1));
    await tester.tap(find.byKey(const Key('known-check')));
    expect(checks, 1);
  });

  test('examples reject an unknown source and keep the AI label flag', () {
    final json = {
      'id': 'x1',
      'text': 'I give up.',
      'source_kind': 'generated',
      'ai_generated': true,
    };
    expect(ExampleSentence.fromJson(json).aiGenerated, isTrue);
    expect(
      () => ExampleSentence.fromJson({...json, 'source_kind': 'web'}),
      throwsFormatException,
    );
    expect(
      () => ExampleSentence.fromJson({...json, 'ai_generated': 'no'}),
      throwsFormatException,
    );
  });

  testWidgets('a dictionary example shows its credit; none is written', (
    tester,
  ) async {
    final words = _Words([_word()])
      ..stored = [
        ExampleSentence.fromJson({
          'id': 'x1',
          'text': 'She will give up smoking.',
          'start_codepoint': 9,
          'end_codepoint': 16,
          'source_kind': 'dictionary',
          'ai_generated': false,
          'source_name': 'Wiktionary',
          'license_name': 'CC BY-SA 4.0',
        }),
      ];
    await tester.pumpWidget(_app(words, const MyWordsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('examples-toggle-c1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('She will give up smoking.'), findsOneWidget);
    expect(find.text('Source: Wiktionary, CC BY-SA 4.0'), findsOneWidget);
    expect(find.text('Example written by AI'), findsNothing);
    expect(find.byKey(const Key('examples-write')), findsNothing);
    // The one-word practice was removed (2026-11-05).
    expect(find.byKey(const Key('practise-c1')), findsNothing);
    expect(words.writes, isEmpty);
  });

  testWidgets('credits a Tatoeba sentence with its author and licence', (
    tester,
  ) async {
    final words = _Words([_word()])
      ..stored = [
        ExampleSentence.fromJson({
          'id': 'x3',
          'text': 'How far away is the airport?',
          'start_codepoint': 20,
          'end_codepoint': 27,
          'source_kind': 'corpus',
          'ai_generated': false,
          'source_name': 'Tatoeba',
          'license_name': 'CC BY 2.0 FR',
          'author': 'langulo',
        }),
      ];
    await tester.pumpWidget(_app(words, const MyWordsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('examples-toggle-c1')));
    await tester.pumpAndSettle();
    expect(
      find.text('Source: Tatoeba, CC BY 2.0 FR, sentence by langulo'),
      findsOneWidget,
    );
    expect(find.text('Example written by AI'), findsNothing);
  });

  testWidgets('asks the server to write an example and labels it as AI', (
    tester,
  ) async {
    final words = _Words([_word()])
      ..written = [
        ExampleSentence.fromJson({
          'id': 'x2',
          'text': 'I give up, it is too hard.',
          'start_codepoint': 2,
          'end_codepoint': 9,
          'translation': 'Tôi bỏ cuộc.',
          'source_kind': 'generated',
          'ai_generated': true,
        }),
      ];
    await tester.pumpWidget(_app(words, const MyWordsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('examples-toggle-c1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('practise-c1')), findsNothing);
    await tester.tap(find.byKey(const Key('examples-write')));
    await tester.pumpAndSettle();
    expect(words.writes, ['c1']);
    expect(find.text('Example written by AI'), findsOneWidget);
    expect(find.text('Tôi bỏ cuộc.'), findsOneWidget);
  });

  testWidgets('says so when an example cannot be written', (tester) async {
    final words = _Words([_word()])..writeFails = true;
    await tester.pumpWidget(_app(words, const MyWordsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('examples-toggle-c1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('examples-write')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('examples-error')), findsOneWidget);
    expect(find.byKey(const Key('examples-write')), findsOneWidget);
  });
}
