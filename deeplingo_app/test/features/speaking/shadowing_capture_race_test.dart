import 'dart:async';

import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:flutter_test/flutter_test.dart';

import '../video/video_fakes.dart';
import 'speaking_fakes.dart';

class _DelayedRecorder extends FakeRecorder {
  final startResult = Completer<void>();
  final releasing = Completer<void>();
  final released = Completer<void>();

  @override
  Future<void> start() => startResult.future;

  @override
  Future<void> dispose() async {
    await super.dispose();
    releasing.complete();
    await released.future;
  }
}

void main() {
  test(
    'a delayed cancellation never changes the next capture back to idle',
    () async {
      final previous = _DelayedRecorder();
      final current = FakeRecorder();
      var captures = 0;
      final speaking = FakeSpeakingRepository();
      final cubit = ShadowingCubit(
        videos: FakeVideoRepository(),
        speaking: speaking,
        recorders: () => captures++ == 0 ? previous : current,
        libraryItemId: 'item',
      );
      await cubit.load();
      final starting = cubit.startRecording();
      final cancelling = cubit.cancelRecording();
      await previous.releasing.future;
      await cubit.startRecording();
      expect(cubit.state.phase, ShadowingPhase.recording);
      previous.startResult.complete();
      await starting;
      previous.released.complete();
      await cancelling;
      final phase = cubit.state.phase;
      expect(current.disposed, isFalse);
      expect(speaking.assessedSegments, isEmpty);
      await cubit.close();
      expect(phase, ShadowingPhase.recording);
      expect(current.disposed, isTrue);
    },
  );
}
