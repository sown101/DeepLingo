import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final sources = [
    'lib/app/app_shell.dart',
    'lib/features/home/presentation/screens/home_screen.dart',
    'lib/features/progress/presentation/progress_screen.dart',
  ];
  for (final file in sources) {
    final source = File(file).readAsStringSync();
    final keys = RegExp(r"s\.t\(\s*'([^']+)'")
        .allMatches(source)
        .map((m) => m[1]!)
        .toSet();
    if (file.contains('home_screen')) {
      keys.add('This suggestion could not be dismissed. Please try again.');
    }
    test('$file uses the exact Vietnamese web catalog', () {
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
      // R is a language-neutral rung identifier; the stage name is translated.
      final visibleSource = source.replaceAll(
        r"'R$rung · ${_stage(rung)}'",
        "''",
      );
      expect(
        RegExp(r'''(?:Text\(|label:|tooltip:|semanticsLabel:)\s*['"][A-Za-z]''')
            .hasMatch(visibleSource),
        isFalse,
        reason: 'Visible literals must go through the catalog.',
      );
    });
  }
}
