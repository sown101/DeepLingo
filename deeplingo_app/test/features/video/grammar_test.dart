import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/grammar_explanation.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'video_fakes.dart';

Map<String, Object?> _explanation({
  String segment = 'segment',
  String scope = 'selection',
  String source = 'ai_unverified',
}) => {
  'segment_id': segment,
  'scope': scope,
  'source_text': 'put it off',
  'support_language_code': 'vi',
  'source': source,
  'explanation': {
    'sentence_structure': {
      'title': 'Sentence structure',
      'text': 'Verb phrase.',
    },
    'grammar': {'title': 'Grammar', 'text': 'A phrasal verb.'},
    'important_words': {'title': 'Important words', 'text': 'off'},
  },
};

void main() {
  group('grammar explanation parsing', () {
    test('accepts the server shape and says whether a model wrote it', () {
      final ai = GrammarExplanation.fromJson(
        _explanation(),
        'segment',
        GrammarScope.selection,
      );
      expect(ai.aiUnverified, isTrue);
      expect(ai.grammar.text, 'A phrasal verb.');
      final prepared = GrammarExplanation.fromJson(
        _explanation(source: 'curriculum_draft'),
        'segment',
        GrammarScope.selection,
      );
      expect(prepared.aiUnverified, isFalse);
    });

    test('refuses an answer for another sentence or scope, an unknown source or empty text', () {
      GrammarExplanation parse(
        Map<String, Object?> json, [
        String segment = 'segment',
        GrammarScope scope = GrammarScope.selection,
      ]) => GrammarExplanation.fromJson(json, segment, scope);
      expect(() => parse(_explanation(), 'other'), throwsFormatException);
      expect(
        () => parse(_explanation(), 'segment', GrammarScope.sentence),
        throwsFormatException,
      );
      expect(() => parse(_explanation(source: 'human')), throwsFormatException);
      final empty = _explanation();
      ((empty['explanation']! as Map)['grammar']! as Map)['text'] = '  ';
      expect(() => parse(empty), throwsFormatException);
      final long = _explanation();
      ((long['explanation']! as Map)['grammar']! as Map)['text'] = 'x' * 1201;
      expect(() => parse(long), throwsFormatException);
    });
  });

  group('Watch screen grammar', () {
    late FakeVideoRepository repository;
    late FakeVideoMedia media;
    late VideoCubit video;
    late WatchWorkspaceCubit workspace;

    setUp(() {
      repository = FakeVideoRepository();
      media = FakeVideoMedia();
      video = VideoCubit(
        repository: repository,
        libraryItemId: 'item',
        mediaFactory: (_) => media,
      );
      workspace = WatchWorkspaceCubit(
        repository: repository,
        libraryItemId: 'item',
        seek: (ms) => video.seekTo(ms),
      );
    });

    Future<void> mount(
      WidgetTester tester, {
      List<TranscriptOccurrence> occurrences = const [],
    }) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      repository.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          TranscriptSegmentView(
            id: '0',
            sequence: 1,
            text: 'I put it off, then put it off again.',
            startMs: 0,
            endMs: 5000,
            learningObjects: occurrences,
          ),
        ],
      );
      await video.load();
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: MultiBlocProvider(
            providers: [
              BlocProvider.value(value: video),
              BlocProvider.value(value: workspace),
            ],
            child: const VideoPlayerView(),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    Future<void> tapCharacter(WidgetTester tester, int offset) async {
      final rich = find
          .descendant(
            of: find.byType(OccurrenceText).first,
            matching: find.byType(RichText),
          )
          .first;
      final paragraph = tester.renderObject<RenderParagraph>(rich);
      final boxes = paragraph.getBoxesForSelection(
        TextSelection(baseOffset: offset, extentOffset: offset + 1),
      );
      await tester.tapAt(paragraph.localToGlobal(boxes.first.toRect().center));
      await tester.pumpAndSettle();
    }

    Future<void> finish(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
      await video.close();
    }

    testWidgets(
      'selecting a word explains its grammar when that is the chosen action',
      (tester) async {
        await mount(tester);
        await tester.tap(find.byKey(const Key('segment-menu-0')));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byKey(const Key('select-grammar')));
        await tester.tap(find.byKey(const Key('select-grammar')));
        await tester.pumpAndSettle();
        await tapCharacter(tester, 3);

        final call = repository.grammarCalls.single;
        expect(call.$1, '0');
        expect(call.$4, GrammarScope.selection);
        expect(call.$3, greaterThan(call.$2));
        expect(find.text('Grammar explanation'), findsWidgets);
        expect(find.text('AI explanation, unverified'), findsOneWidget);
        expect(find.text('Sentence structure'), findsOneWidget);
        expect(find.text('Past tense.'), findsOneWidget);
        // Explaining grammar is not looking a word up.
        expect(repository.lookups, isEmpty);
        expect(repository.recordedLookups, isEmpty);
        expect(media.pauses, greaterThan(0));
        await finish(tester);
      },
    );

    testWidgets('selecting a word looks it up by default', (tester) async {
      await mount(tester);
      await tapCharacter(tester, 3);
      expect(repository.grammarCalls, isEmpty);
      expect(repository.recordedLookups, hasLength(1));
      await finish(tester);
    });

    testWidgets('the whole sentence can be analysed from the row', (
      tester,
    ) async {
      await mount(tester);
      media.update(1000);
      await tester.pumpAndSettle();
      await tester.longPress(find.text('0:00'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('analyse-sentence')));
      await tester.pumpAndSettle();

      final call = repository.grammarCalls.single;
      expect(call.$2, 0);
      expect(call.$3, 'I put it off, then put it off again.'.runes.length);
      expect(call.$4, GrammarScope.sentence);
      // The sheet is already about the whole sentence.
      expect(find.byKey(const Key('grammar-whole-sentence')), findsNothing);
      await finish(tester);
    });

    testWidgets(
      'the sheet can widen a selection to the whole sentence and retry a failure',
      (tester) async {
        await mount(tester);
        await tester.tap(find.byKey(const Key('segment-menu-0')));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byKey(const Key('select-grammar')));
        await tester.tap(find.byKey(const Key('select-grammar')));
        await tester.pumpAndSettle();
        repository.grammarError = Exception('offline');
        await tapCharacter(tester, 3);
        expect(find.byKey(const Key('grammar-failed')), findsOneWidget);

        repository.grammarError = null;
        await tester.tap(find.byKey(const Key('grammar-retry')));
        await tester.pumpAndSettle();
        expect(find.text('Past tense.'), findsOneWidget);

        await tester.tap(find.byKey(const Key('grammar-whole-sentence')));
        await tester.pumpAndSettle();
        expect(repository.grammarCalls.last.$4, GrammarScope.sentence);
        expect(find.byKey(const Key('grammar-whole-sentence')), findsNothing);

        await tester.tap(find.byKey(const Key('grammar-close')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('grammar-sheet')), findsNothing);
        // Closing the sheet never resumes the video.
        expect(media.plays, 0);
        await finish(tester);
      },
    );

    testWidgets(
      'a grammar pattern in the transcript opens its explanation, not a word sheet',
      (tester) async {
        await mount(
          tester,
          occurrences: const [
            TranscriptOccurrence(
              learningObjectId: 'g-1',
              startCodepoint: 2,
              endCodepoint: 12,
              grammarKey: 'phrasal_verbs',
            ),
          ],
        );
        await tapCharacter(tester, 4);
        final call = repository.grammarCalls.single;
        expect((call.$2, call.$3), (2, 12));
        expect(call.$4, GrammarScope.selection);
        await finish(tester);
      },
    );
  });
}
