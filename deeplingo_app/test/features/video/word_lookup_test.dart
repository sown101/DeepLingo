import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/domain/word_lookup.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/word_lookup_sheet.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const _segment = 'She finally gave up smoking.';

Map<String, Object?> _giveUp() => {
  'segment_id': '22222222-2222-2222-2222-222222222222',
  'selection_start': 17,
  'selection_end': 19,
  'unit_start': 12,
  'unit_end': 19,
  'unit_text': 'gave up',
  'unit_kind': 'phrase',
  'selection_is_part': true,
  'headword': 'give up',
  'reading': null,
  'part_of_speech': 'verb',
  'dictionary_gloss': 'To stop or quit (an activity, etc.).',
  'sense_id': 'enwikt:giveup1',
  'meaning': 'từ bỏ',
  'note': 'Thường dùng cho một thói quen.',
  'meaning_provenance': 'translated_from_sense',
  'level': null,
  'source': {
    'name': 'Wiktionary',
    'license_name': 'CC BY-SA 4.0',
    'license_url': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'entry_url': 'https://en.wiktionary.org/wiki/give_up',
  },
};

void main() {
  testWidgets(
    'phrase shows the server structure, example and adjacent context',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: WordLookupSheet(
              selected: 'up',
              load: () async => WordLookup.fromJson({
                ..._giveUp(),
                'pattern': ['give up', 'verb-ing'],
                'pattern_explanation': 'Use a gerund.',
                'examples': [
                  {'text': 'Give up worrying.', 'translation': 'Đừng lo nữa.'},
                ],
                'context_before': 'She made a decision.',
                'context_after': 'She felt better.',
              }, _segment),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final card = find.byKey(const Key('lookup-grammar-pattern'));
      expect(card, findsOneWidget);
      for (final part in ['give up', 'verb-ing']) {
        expect(
          find.descendant(of: card, matching: find.text(part)),
          findsOneWidget,
        );
      }
      expect(find.text('Use a gerund.'), findsOneWidget);
      expect(find.text('Give up worrying.'), findsOneWidget);
      expect(
        find.textContaining('She made a decision.', findRichText: true),
        findsOneWidget,
      );
      expect(
        find.textContaining('She felt better.', findRichText: true),
        findsOneWidget,
      );
    },
  );

  test('the decoder accepts a phrase containing the selection', () {
    final lookup = WordLookup.fromJson(_giveUp(), _segment);
    expect(lookup.isPhrase, isTrue);
    expect(lookup.selectionIsPart, isTrue);
    expect(lookup.fromDictionary, isTrue);
    expect(lookup.source!.name, 'Wiktionary');
  });

  test(
    'the decoder rejects foreign text, credits without text and insecure links',
    () {
      expect(
        () => WordLookup.fromJson({
          ..._giveUp(),
          'unit_text': 'give up',
        }, _segment),
        throwsFormatException,
      );
      expect(
        () => WordLookup.fromJson({
          ..._giveUp(),
          'unit_end': 18,
          'unit_text': 'gave u',
        }, _segment),
        throwsFormatException,
      );
      expect(
        () => WordLookup.fromJson({
          ..._giveUp(),
          'dictionary_gloss': null,
        }, _segment),
        throwsFormatException,
      );
      final insecure = _giveUp();
      insecure['source'] = {
        ...(insecure['source']! as Map<String, Object?>),
        'entry_url': 'http://x.example',
      };
      expect(
        () => WordLookup.fromJson(insecure, _segment),
        throwsFormatException,
      );
      expect(
        () => WordLookup.fromJson({..._giveUp(), 'meaning': null}, _segment),
        throwsFormatException,
      );
    },
  );

  TextSpan? spanWithText(WidgetTester tester, String text) {
    TextSpan? found;
    final rich = tester.widget<RichText>(find.byType(RichText).first);
    rich.text.visitChildren((span) {
      if (span is TextSpan && span.text == text) found = span;
      return found == null;
    });
    return found;
  }

  Future<void> pumpText(
    WidgetTester tester,
    String text, {
    bool unspaced = false,
    required void Function(int, int) onWordTap,
  }) => tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: OccurrenceText(
          text: text,
          occurrences: const [],
          style: const TextStyle(),
          accent: Colors.orange,
          unspaced: unspaced,
          onWordTap: onWordTap,
        ),
      ),
    ),
  );

  testWidgets('every word is tappable with its code-point span', (
    tester,
  ) async {
    final taps = <(int, int)>[];
    await pumpText(
      tester,
      '😀 I gave up.',
      onWordTap: (s, e) => taps.add((s, e)),
    );
    (spanWithText(tester, 'up')!.recognizer! as TapGestureRecognizer).onTap!();
    (spanWithText(tester, 'gave')!.recognizer! as TapGestureRecognizer)
        .onTap!();
    expect(taps, [(9, 11), (4, 8)]);
    expect(spanWithText(tester, '.')?.recognizer, isNull);
  });

  testWidgets('every Chinese character is tappable on its own', (tester) async {
    final taps = <(int, int)>[];
    await pumpText(
      tester,
      '我起床。',
      unspaced: true,
      onWordTap: (s, e) => taps.add((s, e)),
    );
    (spanWithText(tester, '床')!.recognizer! as TapGestureRecognizer).onTap!();
    expect(taps, [(2, 3)]);
    expect(spanWithText(tester, '。')?.recognizer, isNull);
  });

  testWidgets(
    'the sheet explains a partial selection and credits the dictionary',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: WordLookupSheet(
              selected: 'up',
              load: () async => WordLookup.fromJson(_giveUp(), _segment),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('“up” is part of the phrase “gave up” (give up).'),
        findsOneWidget,
      );
      expect(find.text('từ bỏ'), findsOneWidget);
      expect(find.text('From the dictionary'), findsOneWidget);
      expect(find.byKey(const Key('word-lookup-credit')), findsOneWidget);
    },
  );
}
