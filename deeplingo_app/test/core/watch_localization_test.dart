import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final web = File('../deeplingo_web/src/i18n/vi.ts').readAsStringSync();
  final catalog = {
    for (final m in RegExp(
      r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")',
    ).allMatches(web))
      jsonDecode(m[1]!) as String: jsonDecode(m[2]!) as String,
  };

  for (final file in [
    'lib/features/video/presentation/watch_region_bar.dart',
    'lib/features/video/presentation/region_questions_panel.dart',
    'lib/features/video/presentation/grammar_sheet.dart',
  ]) {
    test('$file has exact web Vietnamese translations and no UI literals', () {
      final source = File(file).readAsStringSync();
      final keys =
          RegExp(r"\.t\(\s*'([^']+)'")
              .allMatches(source)
              .map((m) => m[1]!)
              .toSet()
            // Chosen by a condition, or passed through `note(...)`.
            ..addAll(
              RegExp(r"note\(\s*'([^']+)'")
                  .allMatches(source)
                  .map((m) => m[1]!),
            )
            ..addAll(['{n} sentence', '{n} sentences']);
      if (file.endsWith('region_questions_panel.dart')) {
        // The note for each state of the questions is chosen before it reaches `s.t`.
        keys.addAll([
          'Choose a study part in the transcript to get a few questions about it.',
          'Questions come once this part is prepared. You can still watch and practise.',
          'Questions for this part are being prepared…',
          'There are no questions for this part. Try Dictation or Shadowing instead.',
          'Questions are not available for this part right now.',
        ]);
        // The web leaves this template untranslated, so it shows in English on both clients.
        keys.remove('Not quite. The answer is “{answer}”.');
      }
      expect(keys, isNotEmpty);
      for (final key in keys) {
        expect(
          catalog.containsKey(key),
          isTrue,
          reason: 'Missing web key: $key',
        );
        expect(reviewVietnamese[key], catalog[key], reason: key);
      }
      expect(
        RegExp(r'[À-ɏḀ-ỿ]').hasMatch(source),
        isFalse,
        reason: 'Keep Vietnamese in the catalog.',
      );
      expect(
        RegExp(
          r'''(?:Text\(|label:|hintText:|labelText:|tooltip:|semanticsLabel:)\s*['"][A-Za-z]''',
        ).hasMatch(source),
        isFalse,
        reason: 'Visible literals must use the catalog.',
      );
    });
  }
}
