import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';

Map<String, Object?> segmentJson(String text, Object? annotations) => {
  'segment_id': 'segment',
  'sequence': 1,
  'text': text,
  'start_ms': 0,
  'end_ms': 1000,
  'translation': null,
  'romanizations': <Object>[],
  'learning_objects': annotations,
};

void main() {
  test('no, repeated, overlapping and malformed annotations decode safely', () {
    final text = 'I put it off, then put it off again.';
    final annotations = [
      {
        'learning_object_id': 'second',
        'start_codepoint': 19,
        'end_codepoint': 29,
      },
      {
        'learning_object_id': 'first',
        'start_codepoint': 2,
        'end_codepoint': 12,
      },
      {'learning_object_id': 'bad', 'start_codepoint': -1, 'end_codepoint': 2},
      {
        'learning_object_id': 'past-end',
        'start_codepoint': 2,
        'end_codepoint': 999,
      },
      'not an object',
    ];
    final segment = TranscriptSegmentView.fromJson(
      segmentJson(text, annotations),
    );
    expect(segment.learningObjects.map((item) => item.learningObjectId), [
      'first',
      'second',
    ]);
    expect(
      TranscriptSegmentView.fromJson(segmentJson(text, null)).learningObjects,
      isEmpty,
    );
    final overlap = TranscriptSegmentView.fromJson(
      segmentJson('take care of', [
        {
          'learning_object_id': 'outer',
          'start_codepoint': 0,
          'end_codepoint': 12,
        },
        {
          'learning_object_id': 'inner',
          'start_codepoint': 5,
          'end_codepoint': 12,
        },
      ]),
    );
    expect(overlap.learningObjects.length, 2);
  });

  testWidgets(
    'same-Concept repeated occurrences stay separate in typed model',
    (tester) async {
      const source = 'I put it off, then put it off again.';
      final segment = TranscriptSegmentView.fromJson(
        segmentJson(source, [
          {
            'learning_object_id': 'lo-1',
            'start_codepoint': 2,
            'end_codepoint': 12,
          },
          {
            'learning_object_id': 'lo-2',
            'start_codepoint': 19,
            'end_codepoint': 29,
          },
        ]),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: OccurrenceText(
              text: segment.text,
              occurrences: segment.learningObjects,
              style: const TextStyle(fontSize: 18),
              accent: Colors.teal,
            ),
          ),
        ),
      );
      final rendered = tester.widget<Text>(
        find.descendant(
          of: find.byType(OccurrenceText),
          matching: find.byType(Text),
        ),
      );
      final children = (rendered.textSpan! as TextSpan).children!
          .cast<TextSpan>();
      expect(children.map((part) => part.text).join(), source);
      expect(
        children
            .where((part) => part.style?.decoration == TextDecoration.underline)
            .map((part) => part.text),
        ['put it off', 'put it off'],
      );
      expect(segment.learningObjects.map((item) => item.learningObjectId), [
        'lo-1',
        'lo-2',
      ]);
    },
  );

  testWidgets('overlapping spans visually merge but keep both IDs', (
    tester,
  ) async {
    final segment = TranscriptSegmentView.fromJson(
      segmentJson('take care of', [
        {
          'learning_object_id': 'outer',
          'start_codepoint': 0,
          'end_codepoint': 12,
        },
        {
          'learning_object_id': 'inner',
          'start_codepoint': 5,
          'end_codepoint': 12,
        },
      ]),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: OccurrenceText(
            text: segment.text,
            occurrences: segment.learningObjects,
            style: const TextStyle(),
            accent: Colors.teal,
          ),
        ),
      ),
    );
    final rendered = tester.widget<Text>(
      find.descendant(
        of: find.byType(OccurrenceText),
        matching: find.byType(Text),
      ),
    );
    final children = (rendered.textSpan! as TextSpan).children!
        .cast<TextSpan>();
    expect(children.map((part) => part.text).join(), 'take care of');
    expect(
      children.every(
        (part) => part.style?.decoration == TextDecoration.underline,
      ),
      isTrue,
    );
    expect(segment.learningObjects.length, 2);
  });

  testWidgets('shared Python/Dart Unicode offsets render exact source slices', (
    tester,
  ) async {
    final fixture = jsonDecode(
      File('../backend/tests/content/fixtures/occurrence_unicode_v6a4.json')
          .readAsStringSync(),
    ) as Map<String, dynamic>;
    final source = fixture['source_text'] as String;
    final raw = fixture['occurrences'] as List<dynamic>;
    final annotations = <Map<String, Object?>>[];
    for (var i = 0; i < raw.length; i++) {
      final item = raw[i] as Map<String, dynamic>;
      final start = item['start_codepoint'] as int;
      final end = item['end_codepoint'] as int;
      expect(
        String.fromCharCodes(source.runes.skip(start).take(end - start)),
        item['text'],
      );
      annotations.add({
        'learning_object_id': 'lo-$i',
        'start_codepoint': start,
        'end_codepoint': end,
      });
    }
    expect(source.runes.length, 17);
    expect(source.length, 20); // Dart UTF-16 code units, not contract offsets.
    final segment = TranscriptSegmentView.fromJson(
      segmentJson(source, annotations),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: OccurrenceText(
            text: source,
            occurrences: segment.learningObjects,
            style: const TextStyle(),
            accent: Colors.teal,
          ),
        ),
      ),
    );
    final rendered = tester.widget<Text>(
      find.descendant(
        of: find.byType(OccurrenceText),
        matching: find.byType(Text),
      ),
    );
    final children = (rendered.textSpan! as TextSpan).children!
        .cast<TextSpan>();
    expect(children.map((part) => part.text).join(), source);
    expect(
      children
          .where((part) => part.style?.decoration == TextDecoration.underline)
          .map((part) => part.text),
      ['café', 'é', '日本語', '👨‍👩‍👧'],
    );
  });
}
