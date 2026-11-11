import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/words/domain/notebook_review.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/web_vietnamese_catalog.dart';

void main() {
  test('review setup and practice labels match the composed web catalog', () {
    final catalog = loadWebVietnameseCatalog();
    final translated = RegExp(r"\.t\(\s*'([^']+)'");
    final keys = {...notebookReviewLevels};
    for (final path in [
      'words/presentation/notebook_review_setup.dart',
      'words/presentation/notebook_practice_run.dart',
      'review/presentation/screens/quick_review_screen.dart',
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
