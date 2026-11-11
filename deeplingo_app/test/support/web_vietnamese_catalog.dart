import 'dart:convert';
import 'dart:io';

Map<String, String> loadWebVietnameseCatalog() {
  final entries = RegExp(r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")');
  // Keep the same precedence as the object spreads in vi.ts.
  return {
    for (final file in [
      'vi.shelf.ts',
      'vi.notebook.ts',
      'vi.study.ts',
      'vi.ts',
    ])
      for (final pair in entries.allMatches(
        File('../deeplingo_web/src/i18n/$file').readAsStringSync(),
      ))
        jsonDecode(pair[1]!) as String: jsonDecode(pair[2]!) as String,
  };
}
