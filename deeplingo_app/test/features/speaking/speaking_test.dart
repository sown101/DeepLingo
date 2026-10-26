import 'dart:async';
import 'dart:typed_data';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/speaking/application/jam_cubit.dart';
import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:deeplingo_app/features/speaking/application/speaking_messages.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_models.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';
import 'package:deeplingo_app/features/speaking/presentation/jam_screen.dart';
import 'package:deeplingo_app/features/speaking/presentation/shadowing_panel.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../video/video_fakes.dart';
import 'speaking_fakes.dart';

void main() {
  group('speech audio helpers', () {
    test('wraps PCM in a canonical 16 kHz mono WAV header', () {
      final wav = wavFromPcm16(Uint8List.fromList([1, 0, 2, 0]));
      final view = ByteData.sublistView(wav);
      expect(String.fromCharCodes(wav.sublist(0, 4)), 'RIFF');
      expect(String.fromCharCodes(wav.sublist(8, 12)), 'WAVE');
      expect(view.getUint16(22, Endian.little), 1);
      expect(view.getUint32(24, Endian.little), 16000);
      expect(view.getUint16(34, Endian.little), 16);
      expect(view.getUint32(40, Endian.little), 4);
      expect(wav.length, 48);
    });

    test('measures duration and level', () {
      expect(pcmDurationMs(Uint8List(32000)), 1000);
      expect(pcm16Level(Uint8List(100)), 0);
      final loud = ByteData(4)
        ..setInt16(0, 32767, Endian.little)
        ..setInt16(2, -32768, Endian.little);
      expect(pcm16Level(loud.buffer.asUint8List()), 1);
    });
  });

  group('speaking decoders', () {
    test(
      'shadowing feedback rejects out-of-range scores and unknown enums',
      () {
        expect(
          ShadowingAssessment.fromJson(shadowingJson('0')).band,
          FeedbackBand.good,
        );
        final badScore = shadowingJson('0')
          ..['scores'] = {
            'pronunciation': 140,
            'accuracy': 1,
            'fluency': 1,
            'completeness': 1,
          };
        expect(
          () => ShadowingAssessment.fromJson(badScore),
          throwsFormatException,
        );
        final badWord = shadowingJson('0')
          ..['words'] = [
            {
              'word': 'x',
              'accuracy': 1,
              'error_type': 'rude',
              'phonemes': <Object>[],
            },
          ];
        expect(
          () => ShadowingAssessment.fromJson(badWord),
          throwsFormatException,
        );
      },
    );

    test('JAM live results must match the chunk and offered hints', () {
      final json = {
        'sequence': 2,
        'text': 'I usually walk',
        'used_hint_ids': ['h-usually'],
        'suggested_hint_ids': <Object>[],
      };
      final hints = {'h-prefer', 'h-usually'};
      expect(
        JamLiveResult.fromJson(
          json,
          expectedSequence: 2,
          hintIds: hints,
        ).usedHintIds,
        ['h-usually'],
      );
      expect(
        () => JamLiveResult.fromJson(json, expectedSequence: 3, hintIds: hints),
        throwsFormatException,
      );
      expect(
        () => JamLiveResult.fromJson(
          {
            ...json,
            'suggested_hint_ids': ['invented'],
          },
          expectedSequence: 2,
          hintIds: hints,
        ),
        throwsFormatException,
      );
    });

    test('sessions and reports decode with bounded timing', () {
      expect(JamSession.fromJson(sessionJson).hints, hasLength(2));
      expect(
        () => JamSession.fromJson({...sessionJson, 'chunk_seconds': 60}),
        throwsFormatException,
      );
      final report = JamReport.fromJson(reportJson);
      expect(report.corrections.single.better, 'they turn');
      expect(report.pronunciationBand, FeedbackBand.excellent);
    });

    test('failure messages use server codes, never raw details', () {
      const failure = ValidationFailure(
        statusCode: 422,
        detail: {
          'detail': {'code': 'no_speech_detected', 'message': 'internal'},
        },
      );
      expect(speakingFailureMessage(failure), contains('could not hear'));
      expect(
        speakingFailureMessage(
          const MicrophoneException(MicrophoneFailure.denied),
        ),
        contains('Microphone access is off'),
      );
      expect(
        speakingFailureMessage(const NetworkFailure()),
        contains('Connection'),
      );
    });
  });

  group('ShadowingCubit', () {
    late FakeVideoRepository videos;
    late FakeSpeakingRepository speaking;

    setUp(() {
      videos = FakeVideoRepository();
      speaking = FakeSpeakingRepository();
    });

    test('records, stops and keeps server feedback per sentence', () async {
      final recorder = FakeRecorder();
      final cubit = ShadowingCubit(
        videos: videos,
        speaking: speaking,
        recorders: () => recorder,
        libraryItemId: 'item',
      );
      await cubit.load();
      expect(cubit.state.segments, hasLength(30));
      await cubit.startRecording();
      expect(cubit.state.phase, ShadowingPhase.recording);
      await cubit.stopRecording();
      expect(speaking.assessedSegments, ['0']);
      expect(cubit.state.result!.band, FeedbackBand.good);
      expect(cubit.state.lastRecording, isNotNull);
      expect(recorder.disposed, isTrue);
      cubit.select(1);
      expect(cubit.state.result, isNull);
      await cubit.close();
    });

    test('rejects too-short attempts without uploading', () async {
      final cubit = ShadowingCubit(
        videos: videos,
        speaking: speaking,
        recorders: () => FakeRecorder(bytes: 3200),
        libraryItemId: 'item',
      );
      await cubit.load();
      await cubit.startRecording();
      await cubit.stopRecording();
      expect(speaking.assessedSegments, isEmpty);
      expect(cubit.state.message, contains('too short'));
      await cubit.close();
    });

    test(
      'blocked microphone and provider failures become learner-safe copy',
      () async {
        final denied = ShadowingCubit(
          videos: videos,
          speaking: speaking,
          recorders: () => FakeRecorder(permission: false),
          libraryItemId: 'item',
        );
        await denied.load();
        await denied.startRecording();
        expect(denied.state.phase, ShadowingPhase.idle);
        expect(denied.state.message, contains('Microphone access is off'));
        await denied.close();

        speaking.assessError = const ServerFailure(
          statusCode: 503,
          detail: {
            'detail': {'code': 'speech_service_busy'},
          },
        );
        final busy = ShadowingCubit(
          videos: videos,
          speaking: speaking,
          recorders: FakeRecorder.new,
          libraryItemId: 'item',
        );
        await busy.load();
        await busy.startRecording();
        await busy.stopRecording();
        expect(busy.state.message, contains('busy'));
        expect(busy.state.result, isNull);
        await busy.close();
      },
    );
  });

  group('JamCubit microphone lifecycle', () {
    test(
      'a permission granted after close releases the recorder without emitting',
      () async {
        final gate = Completer<bool>();
        final recorder = FakeRecorder(permissionGate: gate);
        final cubit = JamCubit(
          repository: FakeSpeakingRepository(),
          recorders: () => recorder,
        );
        await cubit.start(topicId: 'nature-season');
        expect(cubit.state.phase, JamPhase.ready);

        final begun = cubit.begin();
        await cubit.close();
        gate.complete(true);
        await begun;

        expect(recorder.disposed, isTrue);
        expect(recorder.started, isFalse);
      },
    );

    test(
      'a second begin during the prompt does not start another capture',
      () async {
        final gate = Completer<bool>();
        final recorders = <FakeRecorder>[];
        final cubit = JamCubit(
          repository: FakeSpeakingRepository(),
          recorders: () =>
              (recorders..add(FakeRecorder(permissionGate: gate))).last,
        );
        await cubit.start(topicId: 'nature-season');

        final first = cubit.begin();
        final second = cubit.begin();
        gate.complete(true);
        await Future.wait([first, second]);

        expect(cubit.state.phase, JamPhase.countdown);
        expect(recorders, hasLength(2));
        expect(recorders.where((recorder) => recorder.disposed), hasLength(1));
        await cubit.close();
      },
    );
  });

  Widget harness(
    Widget child, {
    required FakeSpeakingRepository speaking,
    VideoRepository? videos,
  }) => MultiRepositoryProvider(
    providers: [
      RepositoryProvider<SpeakingRepository>.value(value: speaking),
      RepositoryProvider<VideoRepository>.value(
        value: videos ?? FakeVideoRepository(),
      ),
    ],
    child: MaterialApp(theme: AppTheme.lightTheme, home: child),
  );

  testWidgets('shadowing screen plays the backend window and shows feedback', (
    tester,
  ) async {
    final speaking = FakeSpeakingRepository();
    final player = FakeSegmentPlayer();
    await tester.pumpWidget(
      harness(
        Builder(
          builder: (context) => BlocProvider(
            create: (_) => ShadowingCubit(
              videos: context.read<VideoRepository>(),
              speaking: speaking,
              recorders: FakeRecorder.new,
              libraryItemId: 'item',
            )..load(),
            child: Scaffold(body: ShadowingPanel(player: player)),
          ),
        ),
        speaking: speaking,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Original sentence 0'), findsOneWidget);

    await tester.tap(find.text('Listen'));
    expect(player.played, [(0, 2000)]);

    await tester.tap(find.byKey(const ValueKey('start-recording')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    await tester.tap(find.byKey(const ValueKey('stop-recording')));
    await tester.pumpAndSettle();
    expect(find.text('Good job'), findsOneWidget);
    expect(find.text('sentence'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const ValueKey('word-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('word-1')));
    await tester.pump();
    expect(find.textContaining('Mispronounced'), findsOneWidget);
  });

  testWidgets('JAM runs a minute with live hints and shows the report', (
    tester,
  ) async {
    final speaking = FakeSpeakingRepository();
    final recorder = FakeRecorder();
    await tester.pumpWidget(
      harness(JamScreen(recorders: () => recorder), speaking: speaking),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mùa bạn thích nhất'));
    await tester.pumpAndSettle();
    expect(find.text('What is your favourite season?'), findsOneWidget);
    expect(find.text('golden leaves — lá vàng'), findsOneWidget);

    await tester.tap(find.text('Start speaking (60s)'));
    await tester.pump();
    expect(find.byKey(const ValueKey('jam-countdown')), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await tester.pump();
    expect(recorder.started, isTrue);
    expect(find.text('60s'), findsOneWidget);

    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(speaking.liveSequences, [0]);
    expect(find.text('My favourite season is autumn'), findsOneWidget);
    expect(find.byKey(const ValueKey('popup-h-prefer')), findsOneWidget);
    await tester.pump(JamCubit.popupDuration);
    expect(find.byKey(const ValueKey('popup-h-prefer')), findsNothing);

    await tester.tap(find.text('Finish'));
    await tester.pumpAndSettle();
    expect(speaking.finishes, 1);
    expect(find.text('Bạn nói rất tự nhiên.'), findsOneWidget);
    expect(
      find.text('they turn'),
      findsNothing,
    ); // Rendered inside a rich text span.
    expect(
      find.textContaining('they turn', findRichText: true),
      findsOneWidget,
    );
    expect(find.text('1/2'), findsOneWidget);
    expect(recorder.disposed, isTrue);
  });

  testWidgets('JAM never starts recording without microphone permission', (
    tester,
  ) async {
    final speaking = FakeSpeakingRepository();
    final recorder = FakeRecorder(permission: false);
    await tester.pumpWidget(
      harness(JamScreen(recorders: () => recorder), speaking: speaking),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Surprise me'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start speaking (60s)'));
    await tester.pumpAndSettle();
    expect(recorder.started, isFalse);
    expect(find.textContaining('Microphone access is off'), findsOneWidget);
  });
}
