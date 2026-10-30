import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('grammar labels follow the existing support-language delegate', () {
    expect(
      const ReviewStrings(Locale('vi')).t('Grammar review'),
      'Ôn tập ngữ pháp',
    );
    expect(
      const ReviewStrings(Locale('en')).t('Grammar review'),
      'Grammar review',
    );
    expect(
      const ReviewStrings(Locale('vi'))
          .t('Content for your language is being prepared.'),
      'Nội dung cho ngôn ngữ của bạn đang được chuẩn bị.',
    );
  });
  test('grammar screen strings exactly match the Vietnamese web catalog and contain no hardcoded Vietnamese', () {
    final source = File(
      'lib/features/review/presentation/screens/grammar_review_screen.dart',
    ).readAsStringSync();
    final keys = RegExp(r"s\.t\(\s*'([^']+)'")
        .allMatches(source)
        .map((m) => m[1]!)
        .toSet();
    final web = File('../deeplingo_web/src/i18n/vi.ts').readAsStringSync();
    final pairs = RegExp(r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")')
        .allMatches(web);
    final catalog = {
      for (final pair in pairs)
        jsonDecode(pair[1]!) as String: jsonDecode(pair[2]!) as String,
    };
    expect(keys, isNotEmpty);
    expect(keys.where((k) => !reviewVietnamese.containsKey(k)), isEmpty);
    for (final key in keys) {
      expect(reviewVietnamese[key], catalog[key], reason: key);
    }
    expect(RegExp(r'[\u00c0-\u024f\u1e00-\u1eff]').hasMatch(source), isFalse);
    expect(RegExp(r'''Text\(\s*['"][A-Za-z]''').hasMatch(source), isFalse);
  });
}
