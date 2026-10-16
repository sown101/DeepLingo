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
  'mastery_overall': overall,
});

class _Words implements WordsRepository {
  _Words(this.words);
  List<MyWord> words;
  final List<SaveWordRequest> saved = [];
  final List<String> removed = [];
  final List<(String, String)> searches = [];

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
    expect(find.textContaining('Mastery 80%'), findsOneWidget);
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
}
