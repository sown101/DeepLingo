import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/privacy/data/account_settings_repository.dart';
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
    'lib/features/words/presentation/my_words_screen.dart',
    'lib/features/words/presentation/notebooks_screen.dart',
    'lib/features/words/presentation/notebook_screen.dart',
    'lib/features/words/presentation/notebook_topic_suggestions.dart',
    'lib/features/privacy/presentation/profile_screen.dart',
    'lib/features/privacy/presentation/profile_settings.dart',
  ]) {
    test('$file has exact web Vietnamese translations and no UI literals', () {
      final source = File(file).readAsStringSync();
      final keys = RegExp(r"\.t\(\s*'([^']+)'")
          .allMatches(source)
          .map((m) => m[1]!)
          .toSet();
      // Fixed error keys are rendered later; report labels interpolate whole messages.
      keys.addAll(
        RegExp(r"'([^'\n]+)'")
            .allMatches(source)
            .map((m) => m[1]!)
            .where((k) => k.contains('could not') || k.startsWith('{n} ')),
      );
      if (file.endsWith('my_words_screen.dart')) {
        keys.addAll([
          'Seen',
          'Recognised',
          'Recalled',
          'Used with a hint',
          'Used on your own',
          'Durable',
        ]);
      }
      if (file.endsWith('profile_settings.dart')) {
        keys.addAll([
          'Interest',
          'Goal',
          'Often mixed up',
          'Speaking pace',
          'Turn length',
        ]);
        for (final code in AgentSignal.allowed.values.expand((v) => v)) {
          final label = code.replaceAll('_', ' ');
          keys.add(label[0].toUpperCase() + label.substring(1));
        }
      }
      keys.addAll(
        RegExp(r"=>\s*'([A-Z][^']*)'").allMatches(source).map((m) => m[1]!),
      );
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
        RegExp(r'[\u00c0-\u024f\u1e00-\u1eff]').hasMatch(source),
        isFalse,
        reason: 'Keep Vietnamese in the catalog.',
      );
      // R0..R5 are identifiers; words, language names and attribution names come from the server.
      final visible = source.replaceAll(r"'R${word.rung}'", "''");
      expect(
        RegExp(
          r'''(?:Text\(|label:|hintText:|labelText:|tooltip:|semanticsLabel:)\s*['"][A-Za-z]''',
        ).hasMatch(visible),
        isFalse,
        reason: 'Visible literals must use the catalog.',
      );
    });
  }
}
