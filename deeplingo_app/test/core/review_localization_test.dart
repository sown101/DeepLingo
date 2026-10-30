import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final source = File(
    'lib/features/review/presentation/screens/quick_review_screen.dart',
  ).readAsStringSync();
  final keys = RegExp(r"s\.t\(\s*'([^']+)'")
      .allMatches(source)
      .map((m) => m[1]!)
      .toSet();
  test('every migrated UI string has the exact Vietnamese web translation', () {
    final web = File('../deeplingo_web/src/i18n/vi.ts').readAsStringSync();
    final pairs = RegExp(r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")')
        .allMatches(web);
    final catalog = {
      for (final pair in pairs)
        jsonDecode(pair[1]!) as String: jsonDecode(pair[2]!) as String,
    };
    final used = keys;
    expect(used, isNotEmpty);
    expect(
      used.where((key) => !reviewVietnamese.containsKey(key)),
      isEmpty,
      reason: 'Add missing translations before introducing UI text.',
    );
    for (final key in used) {
      expect(reviewVietnamese[key], catalog[key], reason: key);
    }
    expect(
      RegExp(r'[\u00c0-\u024f\u1e00-\u1eff]').hasMatch(source),
      isFalse,
      reason: 'Keep Vietnamese text in the catalog, not widgets.',
    );
    expect(
      RegExp(r'''Text\(\s*['"][A-Za-z]''').hasMatch(source),
      isFalse,
      reason: 'Visible literals must go through the catalog.',
    );
  });
  test(
    'support language selects the catalog and interpolates the whole message',
    () {
      expect(const ReviewStrings(Locale('vi')).t('Familiarize'), 'Làm quen');
      expect(const ReviewStrings(Locale('en')).t('Familiarize'), 'Familiarize');
      expect(const ReviewStrings(Locale('zh')).t('Familiarize'), 'Familiarize');
      expect(
        const ReviewStrings(Locale('vi'))
            .t('Add {word} back to Quick review', {'word': 'tea'}),
        'Thêm tea trở lại Ôn nhanh',
      );
    },
  );
}
