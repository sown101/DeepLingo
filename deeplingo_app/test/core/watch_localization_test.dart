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

  test(
    'the study part bar has exact web Vietnamese translations and no UI literals',
    () {
      const file = 'lib/features/video/presentation/watch_region_bar.dart';
      final source = File(file).readAsStringSync();
      final keys = RegExp(
        r"\.t\(\s*'([^']+)'",
      ).allMatches(source).map((m) => m[1]!).toSet()
        // Chosen by a condition, or passed through `note(...)`.
        ..addAll(
          RegExp(r"note\(\s*'([^']+)'").allMatches(source).map((m) => m[1]!),
        )
        ..addAll(['{n} sentence', '{n} sentences']);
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
    },
  );
}
