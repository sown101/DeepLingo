import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/companion/domain/realtime_models.dart';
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
    'lib/features/companion/presentation/realtime_screen.dart',
    'lib/features/companion/presentation/agent_preflight.dart',
    'lib/features/companion/presentation/session_report.dart',
  ]) {
    test('$file has exact web Vietnamese translations and no UI literals', () {
      final source = File(file).readAsStringSync();
      final keys = RegExp(r"\.t\(\s*'([^']+)'")
          .allMatches(source)
          .map((m) => m[1]!)
          .toSet();
      if (file.endsWith('realtime_screen.dart')) {
        // The controls pass their label to `s.t(label)`.
        keys.addAll([
          'Hint',
          'More help',
          'Show a full example',
          'Ideas',
          'Explain',
          'Sound natural',
        ]);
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

  test(
    'the messages the screen translates at render time are in the catalog',
    () {
      // "No microphone is available on this device." has no web key yet (the web says "in this
      // browser"), so it shows in English until the owner approves adding it to vi.ts.
      const codes = [
        'realtime_not_available',
        'realtime_limit',
        'authentication_required',
        'voice_consent_required',
        'companion_topic_not_found',
        'companion_video_not_found',
        'companion_video_not_ready',
        'companion_no_items',
        'language_profile_required',
        'microphone_denied',
        'realtime_unavailable',
      ];
      expectTranslated({
        for (final code in codes) realtimeFailureMessage(code),
      });
      expectTranslated({
        for (final reason in [
          'learner_ended',
          'time_limit',
          'policy',
          'provider_closed',
          'invalid_audio',
          'anything_else',
        ])
          realtimeEndMessage(reason),
      });
    },
  );
}
