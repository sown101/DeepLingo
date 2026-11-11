import 'dart:async';

import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';
import 'package:deeplingo_app/features/speaking/presentation/shadowing_panel.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../speaking/speaking_fakes.dart';
import 'video_fakes.dart';

class _PendingRecorder extends FakeRecorder {
  final requested = Completer<void>();
  final permissionResult = Completer<void>();

  @override
  Future<void> start() async {
    requested.complete();
    await permissionResult.future;
  }
}

void main() {
  for (final event in [
    'leave-tab',
    'background',
    'late-permission',
    'permission-dialog',
  ]) {
    testWidgets('Shadowing capture respects $event', (tester) async {
      final repo = FakeVideoRepository();
      final speaking = FakeSpeakingRepository();
      final pending =
          event == 'late-permission' || event == 'permission-dialog';
      final recorder = pending ? _PendingRecorder() : FakeRecorder();
      var captures = 0;
      final video = VideoCubit(
        repository: repo,
        libraryItemId: 'item',
        mediaFactory: (_) => FakeVideoMedia(),
      );
      final workspace = WatchWorkspaceCubit(
        repository: repo,
        libraryItemId: 'item',
        seek: (_) {},
      );
      await video.load();
      await workspace.load();
      await tester.pumpWidget(
        MultiRepositoryProvider(
          providers: [
            RepositoryProvider<VideoRepository>.value(value: repo),
            RepositoryProvider<SpeakingRepository>.value(value: speaking),
          ],
          child: MaterialApp(
            home: MultiBlocProvider(
              providers: [
                BlocProvider.value(value: video),
                BlocProvider.value(value: workspace),
              ],
              child: VideoPlayerView(
                initialMode: WatchMode.shadowing,
                recorders: () {
                  captures++;
                  return recorder;
                },
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final shadowing = tester
          .element(find.byType(ShadowingPanel))
          .read<ShadowingCubit>();
      final starting = shadowing.startRecording();
      if (recorder is _PendingRecorder) {
        await recorder.requested.future;
      } else {
        await tester.runAsync(() => starting);
      }
      await tester.pump();
      await tester.runAsync(() async {
        if (event == 'background') {
          tester.binding.handleAppLifecycleStateChanged(
            AppLifecycleState.paused,
          );
        } else if (event == 'permission-dialog') {
          tester.binding.handleAppLifecycleStateChanged(
            AppLifecycleState.inactive,
          );
        } else {
          await tester.tap(find.byKey(const Key('watch-mode-transcript')));
        }
        await Future<void>.delayed(Duration.zero);
      });
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      if (recorder is _PendingRecorder) {
        recorder.permissionResult.complete();
        await tester.runAsync(() => starting);
      }
      await tester.pumpAndSettle();
      final released = recorder.disposed;
      final phase = shadowing.state.phase;
      expect(captures, 1);
      expect(speaking.assessedSegments, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(workspace.close);
      await tester.runAsync(video.close);
      if (event == 'permission-dialog') {
        expect(released, isFalse);
        expect(phase, ShadowingPhase.recording);
      } else {
        expect(released, isTrue);
        expect(phase, ShadowingPhase.idle);
      }
    });
  }
}
