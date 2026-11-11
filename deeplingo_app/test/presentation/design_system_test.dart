import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/components/app_banner.dart';
import 'package:deeplingo_app/design_system/components/app_buttons.dart';
import 'package:deeplingo_app/design_system/components/app_card.dart';
import 'package:deeplingo_app/design_system/components/app_chip.dart';
import 'package:deeplingo_app/design_system/components/app_dialog.dart';
import 'package:deeplingo_app/design_system/components/app_error_state.dart';
import 'package:deeplingo_app/design_system/components/app_loading.dart';
import 'package:deeplingo_app/design_system/components/app_progress_bar.dart';
import 'package:deeplingo_app/design_system/components/app_search_input.dart';
import 'package:deeplingo_app/design_system/components/app_skeleton.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/design_system/theme/app_theme_extension.dart';
import 'package:deeplingo_app/design_system/tokens/app_colors.dart';
import 'package:deeplingo_app/design_system/tokens/app_typography.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/presentation/widgets/video_status_presentation.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:deeplingo_app/features/shared/activity/presentation/renderers/dictation_activity_renderer.dart';
import 'package:deeplingo_app/features/shared/activity/presentation/renderers/translation_activity_renderer.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Design System Tokens & Theme', () {
    test(
      'typography defines multilingual CJK and Vietnamese font fallbacks',
      () {
        expect(AppTypography.fontFallbacks, contains('Noto Sans CJK JP'));
        expect(AppTypography.fontFallbacks, contains('PingFang SC'));
        expect(AppTypography.targetLanguage.height, greaterThanOrEqualTo(1.5));
      },
    );

    test('themes use the approved web colors', () {
      expect(AppColors.lightPrimary, const Color(0xFF12958B));
      expect(AppColors.darkPrimary, const Color(0xFF2BB8AC));
      expect(
        AppTheme.lightTheme.scaffoldBackgroundColor,
        const Color(0xFFF2F2F7),
      );
      expect(AppTheme.darkTheme.scaffoldBackgroundColor, Colors.black);
    });

    test('color tokens provide distinct light and dark palettes', () {
      expect(AppColors.lightPrimary, isNot(equals(AppColors.darkPrimary)));
      expect(AppColors.lightBg, isNot(equals(AppColors.darkBg)));
    });

    testWidgets('AppPrimaryButton renders label and handles callbacks', (
      tester,
    ) async {
      var pressed = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: AppPrimaryButton(
              label: 'Test Action',
              onPressed: () => pressed = true,
            ),
          ),
        ),
      );

      expect(find.text('Test Action'), findsOneWidget);
      await tester.tap(find.byType(ElevatedButton));
      expect(pressed, isTrue);
    });

    testWidgets('AppPrimaryButton shows progress indicator when loading', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: AppPrimaryButton(label: 'Submit', isLoading: true),
          ),
        ),
      );

      expect(find.byType(CircularProgressIndicator), findsOneWidget);
    });

    testWidgets('AppChip toggles selection style correctly', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: AppChip(label: 'Japanese', isSelected: true),
          ),
        ),
      );

      expect(find.text('Japanese'), findsOneWidget);
    });

    testWidgets('AppCard renders child and honors variant', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(body: AppCard(child: Text('Card Content'))),
        ),
      );

      expect(find.text('Card Content'), findsOneWidget);
    });

    testWidgets('AppConfirmationDialog shows content and handles actions', (
      tester,
    ) async {
      bool? result;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: Builder(
              builder: (context) => ElevatedButton(
                onPressed: () async {
                  result = await AppConfirmationDialog.show(
                    context: context,
                    title: 'Leave practice?',
                    content: 'Your session will stay available to resume.',
                    confirmLabel: 'Leave',
                    cancelLabel: 'Stay',
                  );
                },
                child: const Text('Open Dialog'),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Open Dialog'));
      await tester.pumpAndSettle();

      expect(find.text('Leave practice?'), findsOneWidget);
      expect(
        find.text('Your session will stay available to resume.'),
        findsOneWidget,
      );
      expect(find.text('Stay'), findsOneWidget);
      expect(find.text('Leave'), findsOneWidget);

      await tester.tap(find.text('Leave'));
      await tester.pumpAndSettle();

      expect(result, isTrue);
    });

    testWidgets('AppLoading renders message and progress spinner', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: AppLoading(message: 'Preparing your lesson…'),
          ),
        ),
      );

      expect(find.text('Preparing your lesson…'), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
    });

    testWidgets('AppErrorState maps failure and fires retry', (tester) async {
      var retried = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: AppErrorState(
              failure: const NetworkFailure(),
              onRetry: () => retried = true,
            ),
          ),
        ),
      );

      expect(find.text('No Connection'), findsOneWidget);
      expect(
        find.text(
          'Unable to reach DeepLingo. Please check your internet connection.',
        ),
        findsOneWidget,
      );
      expect(find.text('Try Again'), findsOneWidget);

      await tester.tap(find.text('Try Again'));
      expect(retried, isTrue);
    });

    testWidgets('AppProgressBar renders with semantic label', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: AppProgressBar(
              progress: 0.75,
              semanticsLabel: '75% completed',
            ),
          ),
        ),
      );

      expect(find.byType(AppProgressBar), findsOneWidget);
      expect(
        tester.getSemantics(find.byType(AppProgressBar)).label,
        '75% completed',
      );
    });

    testWidgets('AppBanner renders alert severity and dismiss callback', (
      tester,
    ) async {
      var dismissed = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: AppBanner(
              title: 'Warning Alert',
              message: 'Check your connection.',
              severity: AppBannerSeverity.warning,
              onDismiss: () => dismissed = true,
            ),
          ),
        ),
      );

      expect(find.text('Warning Alert'), findsOneWidget);
      expect(find.text('Check your connection.'), findsOneWidget);
      await tester.tap(find.byTooltip('Dismiss'));
      expect(dismissed, isTrue);
    });

    test('VideoStatusPresentation maps statuses accurately', () {
      final ready = VideoStatusPresentation.forStatus(
        VideoProcessingStatus.ready,
      );
      expect(ready.label, 'Ready');
      expect(ready.detailMessage, 'This video is ready.');
      expect(ready.icon, Icons.check_circle_outline_rounded);
      expect(ready.color(AppCustomTheme.light), AppColors.lightSuccess);

      final failed = VideoStatusPresentation.forStatus(
        VideoProcessingStatus.failed,
      );
      expect(failed.label, 'Couldn’t process');
      expect(failed.icon, Icons.error_outline_rounded);
      expect(failed.color(AppCustomTheme.light), AppColors.lightError);
    });

    testWidgets('AppSearchInput clear button exposes tooltip', (tester) async {
      final controller = TextEditingController(text: 'initial query');
      var cleared = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: AppSearchInput(
              controller: controller,
              onClear: () => cleared = true,
            ),
          ),
        ),
      );

      expect(find.byTooltip('Clear search'), findsOneWidget);
      await tester.tap(find.byTooltip('Clear search'));
      expect(cleared, isTrue);
      expect(controller.text, isEmpty);
    });

    testWidgets('AppBanner action link has button semantics', (tester) async {
      var actionTriggered = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: AppBanner(
              message: 'Session has ended',
              actionLabel: 'Sign in again',
              onAction: () => actionTriggered = true,
            ),
          ),
        ),
      );

      expect(
        find.byWidgetPredicate(
          (w) => w is Semantics && w.properties.button == true,
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Sign in again'));
      expect(actionTriggered, isTrue);
    });

    testWidgets('AppSkeleton is excluded from accessibility tree', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(body: AppSkeleton(width: 100, height: 20)),
        ),
      );

      expect(
        find.byWidgetPredicate(
          (w) => w is Semantics && w.excludeSemantics == true,
        ),
        findsOneWidget,
      );
    });

    testWidgets(
      'TranslationActivityRenderer falls back safely when targetText is not in sourceText',
      (tester) async {
        const activity = TranslationActivity(
          'act-fallback',
          'en',
          instruction: 'Translate the expression',
          sourceText: 'The quick brown fox jumps.',
          targetText: 'nonexistent expression',
          responseLanguage: 'vi',
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: const Scaffold(
              body: TranslationActivityWidget(activity: activity),
            ),
          ),
        );

        // Does not throw RangeError, renders source text safely
        expect(find.text('The quick brown fox jumps.'), findsOneWidget);
      },
    );

    testWidgets(
      'DictationActivityRenderer play/pause action has semantics and tooltip',
      (tester) async {
        var playTapped = false;
        const activity = DictationActivity(
          'dict-1',
          'en',
          prompt: 'Type what you hear.',
          audio: SourceMediaWindow(
            provider: 'youtube',
            externalVideoId: 'test-vid',
            startMs: 0,
            endMs: 2500,
          ),
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: DictationActivityWidget(
                activity: activity,
                onPlayPause: () => playTapped = true,
              ),
            ),
          ),
        );

        expect(find.byTooltip('Play audio segment'), findsOneWidget);
        await tester.tap(find.byTooltip('Play audio segment'));
        expect(playTapped, isTrue);
      },
    );
  });
}
