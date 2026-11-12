import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/design_system/theme/app_theme_extension.dart';
import 'package:deeplingo_app/features/auth/application/auth_bloc.dart';
import 'package:deeplingo_app/features/auth/presentation/screens/auth_screen.dart';
import 'package:deeplingo_app/features/progress/domain/learner_stats.dart';
import 'package:deeplingo_app/features/progress/presentation/activity_charts.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import '../features/auth/fakes.dart';
import '../support/app_locale_fixture.dart';

Widget vietnamese(Widget child) => MaterialApp(
  theme: AppTheme.darkTheme,
  locale: const Locale('vi'),
  supportedLocales: const [Locale('vi')],
  localizationsDelegates: const [
    ReviewStrings.delegate,
    ...GlobalMaterialLocalizations.delegates,
  ],
  home: child,
);

void main() {
  testWidgets('empty heatmap cells have a visible fill in dark mode', (
    tester,
  ) async {
    final now = DateTime.now();
    await tester.pumpWidget(
      vietnamese(
        Scaffold(
          body: ActivityHeatmap(
            maxWeeks: 13,
            calendar: ActivityCalendar(
              days: [ActivityDay(date: activityDate(now), attempts: 2)],
              activeDays: 1,
              currentStreakDays: 1,
            ),
          ),
        ),
      ),
    );
    final heatmap = tester.element(find.byType(ActivityHeatmap));
    final theme = heatmap.appTheme;
    final empty = tester.widget<Container>(
      find.byKey(ValueKey(activityDate(now, -1))),
    );
    final filled = tester.widget<Container>(
      find.byKey(ValueKey(activityDate(now))),
    );
    expect(
      (empty.decoration as BoxDecoration).color,
      isNot(anyOf(isNull, theme.bg, theme.surface, theme.surfaceElevated)),
    );
    expect(
      (empty.decoration as BoxDecoration).color,
      isNot((filled.decoration as BoxDecoration).color),
    );
    if (now.weekday < DateTime.sunday) {
      final future = tester.widget<Container>(
        find.byKey(ValueKey(activityDate(now, 1))),
      );
      expect((future.decoration as BoxDecoration).color, isNotNull);
    }
  });

  testWidgets('Progress translates all three date ranges in Vietnamese', (
    tester,
  ) async {
    final fixture = AppLocaleFixture()..support = 'vi';
    await fixture.pump(tester);
    addTearDown(() => fixture.dispose(tester));
    fixture.router.go('/progress');
    await tester.pumpAndSettle();
    for (final label in ['1 tháng', '3 tháng', '1 năm']) {
      expect(find.text(label), findsOneWidget);
    }
  });

  testWidgets('auth localizes all three views in Vietnamese', (tester) async {
    final bloc = AuthBloc(repository: FakeAuthRepository());
    addTearDown(bloc.close);
    await tester.pumpWidget(
      vietnamese(BlocProvider.value(value: bloc, child: const AuthScreen())),
    );
    await tester.pumpAndSettle();
    expect(find.text('Học từ những video bạn đã yêu thích.'), findsOneWidget);
    expect(find.text('Đăng nhập'), findsOneWidget);
    await tester.ensureVisible(find.text('Tạo tài khoản'));
    await tester.tap(find.text('Tạo tài khoản'));
    await tester.pumpAndSettle();
    expect(find.text('Xác nhận mật khẩu'), findsOneWidget);
    await tester.ensureVisible(find.text('Đăng nhập'));
    await tester.tap(find.text('Đăng nhập'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Quên mật khẩu?'));
    await tester.pumpAndSettle();
    expect(find.text('Gửi liên kết đặt lại'), findsOneWidget);
  });
}
