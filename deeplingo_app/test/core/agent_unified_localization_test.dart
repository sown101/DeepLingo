import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/companion/application/companion_cubit.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final web = File('../deeplingo_web/src/i18n/vi.ts').readAsStringSync();
  final catalog = {
    for (final m in RegExp(
      r'("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")',
    ).allMatches(web))
      jsonDecode(m[1]!) as String: jsonDecode(m[2]!) as String,
  };

  void expectTranslated(Iterable<String> keys) {
    expect(keys, isNotEmpty);
    for (final key in keys) {
      expect(catalog.containsKey(key), isTrue, reason: 'Missing web key: $key');
      expect(reviewVietnamese[key], catalog[key], reason: key);
    }
  }

  for (final file in [
    'lib/features/companion/presentation/companion_screen.dart',
    'lib/features/companion/presentation/agent_screen.dart',
    'lib/features/companion/presentation/agent_dock.dart',
  ]) {
    test('$file has exact web Vietnamese translations and no UI literals', () {
      final source = File(file).readAsStringSync();
      final keys = RegExp(r"\.t\(\s*'([^']+)'")
          .allMatches(source)
          .map((m) => m[1]!)
          .toSet();
      if (file.endsWith('companion_screen.dart')) {
        // Chosen by a condition before it reaches `s.t`.
        keys.addAll(['Leave', 'End conversation']);
      }
      expectTranslated(keys);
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

  test('the conversation messages shown to the learner are in the catalog', () {
    AppFailure failure(String code) => ServerFailure(
      statusCode: 409,
      detail: {
        'detail': {'code': code},
      },
    );
    final messages = {
      for (final code in [
        'no_speech_detected',
        'companion_no_items',
        'companion_video_not_ready',
        'companion_session_invalid',
        'language_profile_required',
        'speaking_rate_limited',
        'companion_turn_unavailable',
        'anything_else',
      ])
        companionFailureMessage(failure(code)),
      companionFailureMessage(const NetworkFailure()),
      'That was very short. Hold on a little longer while you speak.',
    };
    expectTranslated(messages);
  });
}
