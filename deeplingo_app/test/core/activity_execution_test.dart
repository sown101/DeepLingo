import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';

Map<String, dynamic> result(String type, Map<String, dynamic> execution) => {
  'status': 'ready',
  'metadata': {'expected_answer': 'never expose'},
  'activity': {
    'session_activity_id': 'activity-id',
    'language_code': 'en',
    'activity_type': type,
    'execution': execution,
    'expected_response_payload': {'correct_option': 2},
  },
};

void main() {
  test('decodes MCQ and CLOZE product execution only', () {
    final mcq = ActivityExecution.fromResultJson(
      result('mcq', {
        'question': 'What does it mean?',
        'options': ['a', 'b', 'c', 'd'],
      }),
    );
    expect(mcq, isA<McqActivity>());
    expect((mcq as McqActivity).options, ['a', 'b', 'c', 'd']);
    final cloze = ActivityExecution.fromResultJson(
      result('cloze', {'cloze_text': 'Fill the ___'}),
    );
    expect((cloze as ClozeActivity).clozeText, 'Fill the ___');
  });

  test('decodes trusted DICTATION playback window, not answer authority', () {
    final activity = ActivityExecution.fromResultJson(
      result('dictation', {
        'prompt': 'Type what you hear.',
        'audio': {
          'kind': 'source_media_window',
          'provider': 'youtube',
          'external_video_id': 'video-1',
          'start_ms': 1200,
          'end_ms': 2400,
          'watch_url': 'https://example.invalid/watch',
        },
      }),
    ) as DictationActivity;
    expect(activity.audio.startMs, 1200);
    expect(activity.audio.endMs, 2400);
    expect(activity.audio.externalVideoId, 'video-1');
  });

  test('decodes learner-safe target-focused TRANSLATION execution', () {
    final activity = ActivityExecution.fromResultJson(
      result('translation', {
        'instruction':
            'Translate the highlighted expression as it is used here.',
        'source_text': 'I kept putting it off.',
        'target_text': 'putting it off',
        'response_language': 'vi',
        'semantic_target': 'must never be decoded',
      }),
    ) as TranslationActivity;

    expect(activity.sourceText, 'I kept putting it off.');
    expect(activity.targetText, 'putting it off');
    expect(activity.responseLanguage, 'vi');
  });

  test('decodes learner-safe SENTENCE_BUILD execution only', () {
    final activity = ActivityExecution.fromResultJson(
      result('sentence_build', {
        'instruction': 'Write your own sentence using the expression below.',
        'target_expression': 'put something off',
        'meaning_hint': 'to delay doing something',
        'response_language': 'en',
        'source_occurrence': 'must never be decoded',
        'semantic_target': {'rubric': 'must never be decoded'},
      }),
    ) as SentenceBuildActivity;

    expect(activity.targetExpression, 'put something off');
    expect(activity.meaningHint, 'to delay doing something');
    expect(activity.responseLanguage, 'en');
  });

  test(
    'unknown or malformed types fail safely without inspecting metadata',
    () {
      expect(
        ActivityExecution.fromResultJson(result('translation', {'secret': 1})),
        isA<UnknownActivity>(),
      );
      expect(
        ActivityExecution.fromResultJson(
          result('translation', {
            'instruction': 'Translate this.',
            'source_text': 'Safe source.',
            'target_text': 'missing span',
            'response_language': 'vi',
          }),
        ),
        isA<UnknownActivity>(),
      );
      expect(
        ActivityExecution.fromResultJson(result('mcq', {'options': []})),
        isA<UnknownActivity>(),
      );
      expect(
        ActivityExecution.fromResultJson(
          result('sentence_build', {
            'instruction': 'Write a sentence.',
            'target_expression': '   ',
            'meaning_hint': 'to delay',
            'response_language': 'en',
          }),
        ),
        isA<UnknownActivity>(),
      );
      expect(
        () => ActivityExecution.fromResultJson({'status': 'unavailable'}),
        throwsA(isA<ActivityUnavailable>()),
      );
    },
  );
}
