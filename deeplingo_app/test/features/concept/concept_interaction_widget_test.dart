import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/concept/domain/concept_detail.dart';
import 'package:deeplingo_app/features/concept/domain/concept_repository.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/presentation/occurrence_text.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../video/video_fakes.dart';

class _Concepts implements ConceptRepository {
  final details = <String, ConceptDetail>{};
  final requests = <String>[];
  Object? error;

  @override
  Future<ConceptDetail> loadConceptForLearningObject(
    String libraryItemId,
    String learningObjectId,
  ) async {
    requests.add('$libraryItemId/$learningObjectId');
    if (error case final failure?) throw failure;
    return details[learningObjectId] ?? (throw const UnknownFailure());
  }
}

class _PauseAwareMedia extends FakeVideoMedia {
  @override
  Future<void> pause() async {
    await super.pause();
    update(snapshot.position.inMilliseconds, VideoMediaStatus.paused);
  }
}

ConceptDetail _detail(
  String id,
  String source,
  String occurrence,
  int start,
  String meaning, {
  String? explanation = 'It has this meaning in the selected sentence.',
}) => ConceptDetail(
  libraryItemId: 'item',
  learningObjectId: id,
  expression: occurrence,
  occurrenceText: occurrence,
  sourceSegmentText: source,
  startCodepoint: start,
  endCodepoint: start + occurrence.runes.length,
  learningLanguageCode: 'en',
  supportLanguageCode: 'vi',
  contextualMeaning: meaning,
  explanation: explanation,
);

TranscriptSegmentView _segment(
  String source,
  List<TranscriptOccurrence> occurrences,
) => TranscriptSegmentView(
  id: 'segment',
  sequence: 1,
  text: source,
  startMs: 1000,
  endMs: 6000,
  translation: 'Context translation',
  romanization: 'Context reading',
  learningObjects: occurrences,
);

Future<void> _tapCharacter(WidgetTester tester, int utf16Offset) async {
  final rich = find
      .descendant(
        of: find.byType(OccurrenceText).first,
        matching: find.byType(RichText),
      )
      .first;
  final paragraph = tester.renderObject<RenderParagraph>(rich);
  final boxes = paragraph.getBoxesForSelection(
    TextSelection(baseOffset: utf16Offset, extentOffset: utf16Offset + 1),
  );
  expect(boxes, isNotEmpty);
  await tester.tapAt(paragraph.localToGlobal(boxes.first.toRect().center));
  await tester.pumpAndSettle();
}

void main() {
  late FakeVideoRepository videos;
  late _Concepts concepts;
  late _PauseAwareMedia media;
  late VideoCubit video;
  late WatchWorkspaceCubit workspace;

  setUp(() {
    videos = FakeVideoRepository();
    concepts = _Concepts();
    media = _PauseAwareMedia();
    video = VideoCubit(
      repository: videos,
      libraryItemId: 'item',
      mediaFactory: (_) => media,
    );
    workspace = WatchWorkspaceCubit(
      repository: videos,
      libraryItemId: 'item',
      seek: (ms) => video.seekTo(ms),
    );
  });
  tearDown(() async {
    if (!video.isClosed) await video.close();
    if (!workspace.isClosed) await workspace.close();
  });

  Future<void> mount(WidgetTester tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await video.load();
    await tester.pumpWidget(
      RepositoryProvider<ConceptRepository>.value(
        value: concepts,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: MultiBlocProvider(
            providers: [
              BlocProvider.value(value: video),
              BlocProvider.value(value: workspace),
            ],
            child: const VideoPlayerView(),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets(
    'trusted occurrence pauses, requests exact ID, and closes without resume or seek',
    (tester) async {
      const source = 'I put it off, then put it off again.';
      videos.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          _segment(source, const [
            TranscriptOccurrence(
              learningObjectId: 'lo-1',
              startCodepoint: 2,
              endCodepoint: 12,
            ),
          ]),
        ],
      );
      concepts.details['lo-1'] = _detail(
        'lo-1',
        source,
        'put it off',
        2,
        'to delay',
      );
      await mount(tester);
      media.update(1800);
      await tester.pump();
      await _tapCharacter(tester, 5);
      expect(concepts.requests, ['item/lo-1']);
      expect(find.byKey(const Key('concept-loaded')), findsOneWidget);
      expect(find.text('to delay'), findsOneWidget);
      expect(media.pauses, greaterThanOrEqualTo(1));
      expect(media.sought, isNull);
      await tester.tap(find.byTooltip('Close explanation'));
      await tester.pumpAndSettle();
      expect(media.snapshot.status, VideoMediaStatus.paused);
      expect(media.snapshot.position, const Duration(milliseconds: 1800));
      expect(media.plays, 0);
      expect(media.closes, 0);
      expect(find.text('Context translation'), findsOneWidget);
      await tester.tap(find.byKey(const Key('segment-menu-0')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('transcript-translation')));
      await tester.pumpAndSettle();
      expect(find.text('Context translation'), findsNothing);
      await tester.tap(find.byKey(const Key('segment-menu-0')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('transcript-romanization')));
      await tester.pumpAndSettle();
      expect(find.text('Context reading'), findsOneWidget);
    },
  );

  testWidgets('sheet labels AI meanings and credits dictionary senses', (
    tester,
  ) async {
    const source = 'I put it off, then put it off again.';
    videos.transcript = VideoTranscript(
      libraryItemId: 'item',
      segments: [
        _segment(source, const [
          TranscriptOccurrence(
            learningObjectId: 'lo-1',
            startCodepoint: 2,
            endCodepoint: 12,
          ),
          TranscriptOccurrence(
            learningObjectId: 'lo-2',
            startCodepoint: 19,
            endCodepoint: 29,
          ),
        ]),
      ],
    );
    concepts.details['lo-1'] = _detail(
      'lo-1',
      source,
      'put it off',
      2,
      'hoãn lại',
    );
    final dictionary = _detail('lo-2', source, 'put it off', 19, 'trì hoãn');
    concepts.details['lo-2'] = ConceptDetail(
      libraryItemId: dictionary.libraryItemId,
      learningObjectId: dictionary.learningObjectId,
      expression: dictionary.expression,
      occurrenceText: dictionary.occurrenceText,
      sourceSegmentText: dictionary.sourceSegmentText,
      startCodepoint: dictionary.startCodepoint,
      endCodepoint: dictionary.endCodepoint,
      learningLanguageCode: 'en',
      supportLanguageCode: 'vi',
      contextualMeaning: dictionary.contextualMeaning,
      meaningProvenance: MeaningProvenance.dictionary,
      dictionarySense: const DictionarySense(
        headword: 'put off',
        partOfSpeech: 'verb',
        definition: 'To delay doing something; to postpone.',
        sourceName: 'Wiktionary',
        sourceUrl: 'https://en.wiktionary.org/wiki/put_off',
        licenseName: 'CC BY-SA 4.0',
        licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0/',
      ),
    );
    await mount(tester);

    await _tapCharacter(tester, 5);
    expect(
      find.text('AI explanation, not checked against a dictionary'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('concept-dictionary-sense')), findsNothing);
    await tester.tap(find.byTooltip('Close explanation'));
    await tester.pumpAndSettle();

    await _tapCharacter(tester, 22);
    expect(find.text('From the dictionary'), findsOneWidget);
    expect(find.text('put off (verb)'), findsOneWidget);
    expect(find.text('To delay doing something; to postpone.'), findsOneWidget);
    final credit = tester.widget<SelectableText>(
      find.byKey(const Key('concept-dictionary-credit')),
    );
    expect(
      credit.data,
      contains('Wiktionary (https://en.wiktionary.org/wiki/put_off)'),
    );
    expect(credit.data, contains('CC BY-SA 4.0'));
  });

  testWidgets('repeated same-Concept occurrences send distinct IDs', (
    tester,
  ) async {
    const source = 'I put it off, then put it off again.';
    videos.transcript = VideoTranscript(
      libraryItemId: 'item',
      segments: [
        _segment(source, const [
          TranscriptOccurrence(
            learningObjectId: 'lo-1',
            startCodepoint: 2,
            endCodepoint: 12,
          ),
          TranscriptOccurrence(
            learningObjectId: 'lo-2',
            startCodepoint: 19,
            endCodepoint: 29,
          ),
        ]),
      ],
    );
    concepts.details['lo-1'] = _detail(
      'lo-1',
      source,
      'put it off',
      2,
      'to delay',
    );
    concepts.details['lo-2'] = _detail(
      'lo-2',
      source,
      'put it off',
      19,
      'to delay',
    );
    await mount(tester);
    await _tapCharacter(tester, 5);
    expect(find.text('to delay'), findsOneWidget);
    await tester.tap(find.byTooltip('Close explanation'));
    await tester.pumpAndSettle();
    await _tapCharacter(tester, 22);
    expect(find.text('to delay'), findsOneWidget);
    expect(concepts.requests, ['item/lo-1', 'item/lo-2']);
  });

  testWidgets(
    'same surface with different senses shows selected Concept content',
    (tester) async {
      const source = 'The bank is beside the bank.';
      videos.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          _segment(source, const [
            TranscriptOccurrence(
              learningObjectId: 'finance',
              startCodepoint: 4,
              endCodepoint: 8,
            ),
            TranscriptOccurrence(
              learningObjectId: 'river',
              startCodepoint: 23,
              endCodepoint: 27,
            ),
          ]),
        ],
      );
      concepts.details['finance'] = _detail(
        'finance',
        source,
        'bank',
        4,
        'a financial institution',
      );
      concepts.details['river'] = _detail(
        'river',
        source,
        'bank',
        23,
        'the edge of a river',
      );
      await mount(tester);
      await _tapCharacter(tester, 5);
      expect(find.text('a financial institution'), findsOneWidget);
      await tester.tap(find.byTooltip('Close explanation'));
      await tester.pumpAndSettle();
      await _tapCharacter(tester, 24);
      expect(find.text('the edge of a river'), findsOneWidget);
      expect(concepts.requests, ['item/finance', 'item/river']);
    },
  );

  testWidgets(
    'overlap opens explicit chooser and never chooses an ID silently',
    (tester) async {
      const source = 'take care of';
      videos.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          _segment(source, const [
            TranscriptOccurrence(
              learningObjectId: 'outer',
              startCodepoint: 0,
              endCodepoint: 12,
            ),
            TranscriptOccurrence(
              learningObjectId: 'inner',
              startCodepoint: 5,
              endCodepoint: 12,
            ),
          ]),
        ],
      );
      concepts.details['outer'] = _detail(
        'outer',
        source,
        'take care of',
        0,
        'look after',
      );
      concepts.details['inner'] = _detail(
        'inner',
        source,
        'care of',
        5,
        'attention to',
      );
      await mount(tester);
      await _tapCharacter(tester, 7);
      expect(find.text('Which expression?'), findsOneWidget);
      expect(concepts.requests, isEmpty);
      await tester.tap(find.byKey(const Key('overlap-inner')));
      await tester.pumpAndSettle();
      expect(concepts.requests, ['item/inner']);
      expect(find.text('attention to'), findsOneWidget);
    },
  );

  testWidgets(
    'read failure stays in retryable sheet and leaves player usable',
    (tester) async {
      const source = 'I put it off.';
      videos.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          _segment(source, const [
            TranscriptOccurrence(
              learningObjectId: 'lo-1',
              startCodepoint: 2,
              endCodepoint: 12,
            ),
          ]),
        ],
      );
      concepts.details['lo-1'] = _detail(
        'lo-1',
        source,
        'put it off',
        2,
        'to delay',
      );
      concepts.error = const NetworkFailure();
      await mount(tester);
      await _tapCharacter(tester, 5);
      expect(find.byKey(const Key('concept-error')), findsOneWidget);
      expect(
        find.text('Connection unavailable. Please retry.'),
        findsOneWidget,
      );
      concepts.error = null;
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(find.text('to delay'), findsOneWidget);
      expect(concepts.requests, ['item/lo-1', 'item/lo-1']);
      await tester.tap(find.byTooltip('Close explanation'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Context translation'));
      expect(media.sought, const Duration(seconds: 1));
    },
  );
}
