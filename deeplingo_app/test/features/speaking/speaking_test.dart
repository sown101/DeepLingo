import 'dart:typed_data';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:deeplingo_app/features/speaking/application/speaking_messages.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_models.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';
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
}
