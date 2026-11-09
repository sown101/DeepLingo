import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('context conversations and roleplay use exact web translations', () {
    final web = File('../deeplingo_web/src/i18n/vi.ts').readAsStringSync();
    final catalog = {
      for (final m in RegExp(
        r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")',
      ).allMatches(web))
        jsonDecode(m[1]!) as String: jsonDecode(m[2]!) as String,
    };
    for (final file in [
      'lib/features/companion/presentation/roleplay_screen.dart',
      'lib/features/companion/presentation/context_conversation.dart',
    ]) {
      final source = File(file).readAsStringSync();
      final matches = RegExp("s\\.t\\(\\s*(['\"])(.*?)\\1").allMatches(source);
      expect(matches, isNotEmpty);
      for (final m in matches) {
        final key = m[2]!;
        expect(catalog.containsKey(key), isTrue, reason: key);
        expect(reviewVietnamese[key], catalog[key], reason: key);
      }
    }
  });
}
