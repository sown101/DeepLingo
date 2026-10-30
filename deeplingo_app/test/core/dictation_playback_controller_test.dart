import 'dart:async';

import 'package:deeplingo_app/features/shared/activity/application/dictation_playback_controller.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_execution.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

class _Player implements WindowedMediaPlayer {
  final eventController = StreamController<MediaPlayerEvent>.broadcast();
  final positionController = StreamController<Duration>.broadcast();
  final seeks = <Duration>[];
  int plays = 0;
  int pauses = 0;
  bool disposed = false;
  bool failPlay = false;

  @override
  Stream<MediaPlayerEvent> get events => eventController.stream;

  @override
  Stream<Duration> get positions => positionController.stream;

  @override
  String? errorMessage;

  @override
  Widget buildHost() => const SizedBox.shrink();

  @override
  Future<void> dispose() async {
    disposed = true;
    await eventController.close();
    await positionController.close();
  }

  @override
  Future<void> pause() async {
    pauses++;
  }

  @override
  Future<void> play() async {
    if (failPlay) throw StateError('play failed');
    plays++;
  }

  @override
  Future<void> seekTo(Duration position) async {
    seeks.add(position);
  }
}

const _window = SourceMediaWindow(
  provider: 'youtube',
  externalVideoId: 'video-id',
  startMs: 1000,
  endMs: 3500,
);

Future<void> _flush() => Future<void>.delayed(Duration.zero);

void main() {
  test('ready play seeks trusted start and boundary pauses', () async {
    final player = _Player();
    final controller = BoundedDictationPlaybackController(
      window: _window,
      player: player,
    );

    player.eventController.add(MediaPlayerEvent.ready);
    await _flush();
    expect(controller.snapshot.status, DictationPlaybackStatus.ready);

    await controller.play();
    expect(player.seeks, [const Duration(milliseconds: 1000)]);
    expect(player.plays, 1);

    player.eventController.add(MediaPlayerEvent.playing);
    player.positionController.add(const Duration(milliseconds: 3450));
    await _flush();
    await _flush();
    expect(player.pauses, 1);
    expect(controller.snapshot.status, DictationPlaybackStatus.completed);
    expect(controller.snapshot.progress, 1);

    controller.dispose();
    await _flush();
    expect(player.disposed, isTrue);
  });

  test('pause and replay preserve the authoritative source window', () async {
    final player = _Player();
    final controller = BoundedDictationPlaybackController(
      window: _window,
      player: player,
    );
    player.eventController.add(MediaPlayerEvent.playing);
    await _flush();

    await controller.pause();
    await controller.replay();

    expect(player.pauses, 1);
    expect(player.seeks.single, const Duration(milliseconds: 1000));
    expect(player.plays, 1);
    controller.dispose();
  });

  test(
    'provider and command errors become recoverable playback error state',
    () async {
      final player = _Player();
      final controller = BoundedDictationPlaybackController(
        window: _window,
        player: player,
      );
      player.errorMessage = 'Video unavailable.';
      player.eventController.add(MediaPlayerEvent.error);
      await _flush();
      expect(controller.snapshot.status, DictationPlaybackStatus.error);
      expect(controller.snapshot.errorMessage, 'Video unavailable.');
      controller.dispose();

      final commandPlayer = _Player()..failPlay = true;
      final commandController = BoundedDictationPlaybackController(
        window: _window,
        player: commandPlayer,
      );
      commandPlayer.eventController.add(MediaPlayerEvent.ready);
      await _flush();
      await commandController.play();
      expect(commandController.snapshot.status, DictationPlaybackStatus.error);
      commandController.dispose();
    },
  );
}
