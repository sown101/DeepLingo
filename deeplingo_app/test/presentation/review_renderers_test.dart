import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/review/domain/activity_execution.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/presentation/renderers/cloze_activity_renderer.dart';
import 'package:deeplingo_app/features/review/presentation/renderers/dictation_activity_renderer.dart';
import 'package:deeplingo_app/features/review/presentation/renderers/mcq_activity_renderer.dart';
import 'package:deeplingo_app/features/review/presentation/renderers/sentence_build_activity_renderer.dart';
import 'package:deeplingo_app/features/review/presentation/renderers/translation_activity_renderer.dart';
import 'package:deeplingo_app/features/review/presentation/review_activity_shell.dart';
import 'package:deeplingo_app/features/shared/activity/presentation/composite_activity_renderer.dart'
    as shared;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Review Activity Renderers', () {
    testWidgets(
      'McqActivityRenderer renders question and 4 selectable options',
      (tester) async {
        int? selected;
        const activity = McqActivity(
          'act-1',
          'ja',
          'Select the meaning of 食べる (taberu):',
          ['To sleep', 'To eat', 'To drink', 'To speak'],
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: McqActivityWidget(
                activity: activity,
                selectedIndex: 1,
                onSelect: (index) => selected = index,
              ),
            ),
          ),
        );

        expect(
          find.text('Select the meaning of 食べる (taberu):'),
          findsOneWidget,
        );
        expect(find.text('To eat'), findsOneWidget);
        expect(find.text('To sleep'), findsOneWidget);

        await tester.tap(find.text('To sleep'));
        expect(selected, 0);
      },
    );

    testWidgets(
      'ClozeActivityRenderer displays sentence with blank slot and input',
      (tester) async {
        const activity = ClozeActivity(
          'act-2',
          'en',
          'She went to the ______ to buy groceries.',
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(body: ClozeActivityWidget(activity: activity)),
          ),
        );

        expect(find.text('Fill in the missing word'), findsOneWidget);
        expect(find.byType(TextField), findsOneWidget);
        final sentence = tester
            .widgetList<RichText>(find.byType(RichText))
            .firstWhere(
              (widget) => widget.text.toPlainText().contains('She went to the'),
            );
        final spans = (sentence.text as TextSpan).children!;
        expect(spans.whereType<WidgetSpan>(), hasLength(1));
        expect((spans.first as TextSpan).text, 'She went to the ');
        expect((spans.last as TextSpan).text, ' to buy groceries.');
      },
    );

    testWidgets(
      'shared registry dispatches Review and practice CLOZE/DICTATION',
      (tester) async {
        final renderer = const shared.CompositeActivityRenderer();
        const cloze = ClozeActivity('shared-cloze', 'en', 'I ______ it off.');
        const dictation = DictationActivity(
          'shared-dictation',
          'en',
          prompt: 'Type what you hear.',
          audio: SourceMediaWindow(
            provider: 'youtube',
            externalVideoId: 'video-1',
            startMs: 1000,
            endMs: 3000,
          ),
        );
        late Widget rendered;

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Builder(
              builder: (context) {
                rendered = renderer.build(context, cloze);
                return Scaffold(body: rendered);
              },
            ),
          ),
        );
        expect(rendered, isA<ClozeActivityWidget>());
        expect(find.byType(TextField), findsOneWidget);

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Builder(
              builder: (context) {
                rendered = renderer.build(context, dictation);
                return Scaffold(body: rendered);
              },
            ),
          ),
        );
        expect(rendered, isA<DictationActivityWidget>());
        expect(find.text('Type what you hear.'), findsOneWidget);
      },
    );

    testWidgets(
      'DictationActivityRenderer displays playback controls and transcript field',
      (tester) async {
        var playPressed = false;
        const activity = DictationActivity(
          'act-3',
          'ja',
          prompt: 'Type what you hear.',
          audio: SourceMediaWindow(
            provider: 'youtube',
            externalVideoId: 'vid-123',
            startMs: 1000,
            endMs: 3500,
            watchUrl: 'https://youtube.com/watch?v=vid-123',
          ),
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: DictationActivityWidget(
                activity: activity,
                onPlayPause: () => playPressed = true,
              ),
            ),
          ),
        );

        expect(find.text('Type what you hear.'), findsOneWidget);
        expect(find.text('Segment: 2.5s'), findsOneWidget);
        expect(find.byIcon(Icons.play_arrow_rounded), findsOneWidget);
        expect(find.byIcon(Icons.replay_rounded), findsOneWidget);

        await tester.tap(find.byIcon(Icons.play_arrow_rounded));
        expect(playPressed, isTrue);
      },
    );

    testWidgets(
      'TranslationActivityRenderer highlights trusted target and accepts multiline text',
      (tester) async {
        final controller = TextEditingController();
        const activity = TranslationActivity(
          'act-4',
          'en',
          instruction:
              'Translate the highlighted expression as it is used here.',
          sourceText: 'I kept putting it off.',
          targetText: 'putting it off',
          responseLanguage: 'vi',
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: TranslationActivityWidget(
                activity: activity,
                controller: controller,
              ),
            ),
          ),
        );

        expect(find.text(activity.instruction), findsOneWidget);
        expect(find.text('Answer in Vietnamese'), findsOneWidget);
        final richText = tester
            .widgetList<RichText>(find.byType(RichText))
            .firstWhere(
              (widget) => widget.text.toPlainText() == activity.sourceText,
            );
        final spans = (richText.text as TextSpan).children!;
        expect((spans[1] as TextSpan).text, activity.targetText);
        final field = tester.widget<TextField>(find.byType(TextField));
        expect(field.keyboardType, TextInputType.multiline);
        expect(field.maxLines, 6);
        await tester.enterText(find.byType(TextField), 'dòng một\ndòng hai');
        expect(controller.text, contains('\n'));
      },
    );

    testWidgets('TranslationActivityRenderer disables input after submission', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: TranslationActivityWidget(
              activity: TranslationActivity(
                'act-4',
                'en',
                instruction: 'Translate in context.',
                sourceText: 'I kept putting it off.',
                targetText: 'putting it off',
                responseLanguage: 'vi',
              ),
              isSubmitted: true,
            ),
          ),
        ),
      );

      expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
    });

    testWidgets(
      'SentenceBuildActivityRenderer shows trusted prompt fields and multiline input',
      (tester) async {
        final controller = TextEditingController();
        const activity = SentenceBuildActivity(
          'act-5',
          'en',
          instruction: 'Write your own sentence using the expression below.',
          targetExpression: 'put something off',
          meaningHint: 'to delay doing something',
          responseLanguage: 'en',
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: SentenceBuildActivityWidget(
                activity: activity,
                controller: controller,
              ),
            ),
          ),
        );

        expect(find.text(activity.instruction), findsOneWidget);
        expect(find.text(activity.targetExpression), findsOneWidget);
        expect(find.text(activity.meaningHint), findsOneWidget);
        expect(find.text('Write your sentence in English'), findsOneWidget);
        final field = tester.widget<TextField>(find.byType(TextField));
        expect(field.keyboardType, TextInputType.multiline);
        expect(field.maxLines, 6);
        await tester.enterText(find.byType(TextField), 'I put the task off.');
        expect(controller.text, 'I put the task off.');
      },
    );

    testWidgets(
      'SentenceBuildActivityRenderer disables input while submitted',
      (tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: const Scaffold(
              body: SentenceBuildActivityWidget(
                activity: SentenceBuildActivity(
                  'act-5',
                  'en',
                  instruction: 'Write your own sentence.',
                  targetExpression: 'put something off',
                  meaningHint: 'to delay doing something',
                  responseLanguage: 'en',
                ),
                isSubmitted: true,
              ),
            ),
          ),
        );

        expect(
          tester.widget<TextField>(find.byType(TextField)).enabled,
          isFalse,
        );
      },
    );

    testWidgets(
      'ReviewActivityShell integrates progress bar and feedback sheet',
      (tester) async {
        var nextPressed = false;
        const activity = McqActivity('act-1', 'ja', 'Sample Question', [
          'Option 1',
          'Option 2',
          'Option 3',
          'Option 4',
        ]);

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: ReviewActivityShell(
              activity: activity,
              progress: 0.5,
              currentStep: 2,
              totalSteps: 4,
              onClose: () {},
              onSubmit: () {},
              showFeedback: true,
              isCorrect: true,
              feedbackExplanation: 'Detailed explanation text',
              onNext: () => nextPressed = true,
            ),
          ),
        );

        expect(find.text('2 / 4'), findsOneWidget);
        expect(find.text('Correct'), findsOneWidget);
        expect(find.text('Detailed explanation text'), findsOneWidget);

        await tester.tap(find.text('Continue'));
        expect(nextPressed, isTrue);
      },
    );

    testWidgets(
      'ReviewActivityShell presents partial semantic feedback neutrally',
      (tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme,
            home: ReviewActivityShell(
              activity: const TranslationActivity(
                'act-4',
                'en',
                instruction: 'Translate in context.',
                sourceText: 'I kept putting it off.',
                targetText: 'putting it off',
                responseLanguage: 'vi',
              ),
              progress: 0.5,
              onClose: () {},
              onSubmit: () {},
              showFeedback: true,
              feedbackOutcome: ReviewAssessmentOutcome.partial,
              feedbackExplanation: 'Partly correct.',
            ),
          ),
        );

        expect(find.text('Partly correct'), findsOneWidget);
        expect(find.text('Incorrect'), findsNothing);
      },
    );
  });
}
