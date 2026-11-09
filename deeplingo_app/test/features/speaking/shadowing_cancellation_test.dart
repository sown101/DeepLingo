import 'dart:async';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:flutter_test/flutter_test.dart';

import '../video/video_fakes.dart';
import 'speaking_fakes.dart';

class _PendingRecorder extends FakeRecorder {
  final requested = Completer<void>();
  final startGate = Completer<void>();
  int disposals = 0;

  @override
  Future<void> start() async {
    requested.complete();
    await startGate.future;
  }

  @override
  Future<void> dispose() async {
    disposals++;
    await super.dispose();
  }
}

void main() {
  for (final denied in [false, true]) {
    test(
      'cancelling pending Shadowing capture ignores late permission (denied=$denied)',
      () async {
        final recorder = _PendingRecorder();
        final speaking = FakeSpeakingRepository();
        final cubit = ShadowingCubit(
          videos: FakeVideoRepository(),
          speaking: speaking,
          recorders: () => recorder,
          libraryItemId: 'item',
        );
        await cubit.load();
        final starting = cubit.startRecording();
        await recorder.requested.future;
        await cubit.cancelRecording();
        expect(recorder.disposed, isTrue);
        if (denied) {
          recorder.startGate.completeError(
            const MicrophoneException(MicrophoneFailure.denied),
          );
        } else {
          recorder.startGate.complete();
        }
        await starting;
        expect(cubit.state.phase, ShadowingPhase.idle);
        expect(cubit.state.message, isNull);
        expect(speaking.assessedSegments, isEmpty);
        await cubit.close();
        expect(recorder.disposals, 1);
      },
    );
  }

  test('cancelling a new attempt preserves earlier feedback without another assessment', () async {
    final speaking = FakeSpeakingRepository();
    final recorders = [FakeRecorder(bytes: 64000), FakeRecorder()];
    var index = 0;
    final cubit = ShadowingCubit(
      videos: FakeVideoRepository(),
      speaking: speaking,
      recorders: () => recorders[index++],
      libraryItemId: 'item',
    );
    await cubit.load();
    await cubit.startRecording();
    await cubit.stopRecording();
    final feedback = cubit.state.result;
    expect(feedback, isNotNull);
    await cubit.startRecording();
    await cubit.cancelRecording();
    expect(cubit.state.result, same(feedback));
    expect(cubit.state.phase, ShadowingPhase.idle);
    expect(recorders.last.disposed, isTrue);
    expect(speaking.assessedSegments, hasLength(1));
    await cubit.close();
  });
}
