import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:deeplingo_app/features/progress/presentation/activity_charts.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('heatmap starts on Monday and leaves future cells blank', () {
    final today = DateTime(2026, 11, 11);
    final calendar = ActivityCalendar(
      days: [
        ActivityDay(date: DateTime(2026, 11, 9), attempts: 4),
        ActivityDay(date: today, attempts: 2),
      ],
      activeDays: 2,
      currentStreakDays: 1,
    );
    expect(activityWeeks(calendar, today, 2), [
      [0, 0, 0, 0, 0, 0, 0],
      [4, 0, 2, null, null, null, null],
    ]);
  });

  test(
    'review chart counts only active saved words, with overdue words today',
    () {
      MyWord word(int day, {bool saved = true, String status = 'active'}) =>
          MyWord(
            conceptId: 'fixture',
            languageCode: 'en',
            text: 'test',
            kind: 'word',
            list: WordList.saved,
            saved: saved,
            status: status,
            nextReviewAt: DateTime(2026, 11, day, 12),
          );
      expect(
        dueWordCounts([
          word(9),
          word(11),
          word(12),
          word(12, saved: false),
          word(13, status: 'suspended'),
          word(18),
        ], DateTime(2026, 11, 11)),
        [2, 1, 0, 0, 0, 0, 0],
      );
    },
  );

  test(
    'daily Azure scores retain missing metrics and keep each score distinct',
    () {
      final days = decodePronunciationProgress({
        'days': [
          {
            'date': '2026-11-10',
            'sessions': 2,
            'pronunciation': 82.5,
            'accuracy': 78,
            'fluency': 90,
            'completeness': 96,
            'prosody': null,
          },
          {
            'date': '2026-11-11',
            'sessions': 1,
            'pronunciation': 95,
            'prosody': 92,
          },
        ],
      });
      expect(days.first.sessions, 2);
      expect(days.first.scores[PronunciationMetric.pronunciation], 82.5);
      expect(days.first.scores[PronunciationMetric.accuracy], 78);
      expect(days.first.scores[PronunciationMetric.fluency], 90);
      expect(days.first.scores[PronunciationMetric.completeness], 96);
      expect(
        days.first.scores.containsKey(PronunciationMetric.prosody),
        isFalse,
      );
      expect(days.last.scores[PronunciationMetric.prosody], 92);
    },
  );
}
