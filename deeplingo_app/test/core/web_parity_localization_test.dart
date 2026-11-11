import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/words/presentation/notebook_practice_questions.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/web_vietnamese_catalog.dart';

void main() {
  test('new parity screens use the composed Vietnamese catalog', () {
    final catalog = loadWebVietnameseCatalog();
    final translated = RegExp(r"\.t\(\s*'([^']+)'");
    final keys = {missingPracticeMaterial};
    for (final path in [
      'home/presentation/home_evidence.dart',
      'privacy/presentation/appearance_card.dart',
      'privacy/presentation/transcripts_card.dart',
      'progress/presentation/activity_charts.dart',
      'review/presentation/screens/grammar_shelf.dart',
      'words/presentation/notebook_practice_questions.dart',
      'words/presentation/notebook_stroke_guide.dart',
      'words/presentation/notebook_study_screen.dart',
      'words/presentation/word_sets_screen.dart',
    ]) {
      final source = File('lib/features/$path').readAsStringSync();
      keys.addAll(translated.allMatches(source).map((match) => match[1]!));
    }
    for (final key in keys) {
      expect(catalog, contains(key), reason: key);
      expect(reviewVietnamese[key], catalog[key], reason: key);
    }
  });
}
