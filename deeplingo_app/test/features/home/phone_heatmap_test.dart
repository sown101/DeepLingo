import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/home_evidence.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:deeplingo_app/features/progress/presentation/activity_charts.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets(
    'Vietnamese Home shows a dense 13-week grid and a single-line today label',
    (tester) async {
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final now = DateTime.now();
      final calendar = ActivityCalendar(
        days: [
          ActivityDay(date: activityDate(now, -1), attempts: 4),
          ActivityDay(date: activityDate(now), attempts: 2),
        ],
        activeDays: 2,
        currentStreakDays: 2,
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.darkTheme,
          locale: const Locale('vi'),
          supportedLocales: const [Locale('vi')],
          localizationsDelegates: const [
            ReviewStrings.delegate,
            ...GlobalMaterialLocalizations.delegates,
          ],
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: const TextScaler.linear(1.3)),
            child: child!,
          ),
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: HomeEvidence(
                calendar: calendar,
                showActivity: true,
                calendarFailed: false,
                dueCounts: const [2, 0, 1, 0, 0, 0, 0],
                showWords: true,
                wordsFailed: false,
                retryActivity: () {},
                retryWords: () {},
                openProgress: () {},
                openReview: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final cells = find.descendant(
        of: find.byType(ActivityHeatmap),
        matching: find.byWidgetPredicate(
          (widget) => widget.key is ValueKey<DateTime>,
        ),
      );
      expect(cells, findsNWidgets(13 * 7));
      expect(tester.getSize(cells.first).width, greaterThanOrEqualTo(13));
      final lastMonth = DateTime(now.year, now.month - 1).month;
      expect(find.text('Th$lastMonth'), findsOneWidget);
      expect(find.textContaining('Chuỗi hiện tại 2 ngày'), findsOneWidget);
      expect(find.textContaining('Dài nhất 2 ngày'), findsOneWidget);
      expect(find.textContaining('Trung bình 3/ngày'), findsOneWidget);
      final today = tester.renderObject<RenderParagraph>(find.text('Hôm nay'));
      expect(
        today.getBoxesForSelection(
          const TextSelection(baseOffset: 0, extentOffset: 7),
        ),
        hasLength(1),
      );
      expect(tester.takeException(), isNull);
    },
  );
}
