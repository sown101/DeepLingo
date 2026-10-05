import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:youtube_player_iframe/youtube_player_iframe.dart';

import '../application/segment_player.dart';

/// One embedded player per screen; each listen loads the exact backend
/// segment window so the player stops at the sentence end.
class YouTubeSegmentPlayer implements SegmentPlayer {
  YouTubeSegmentPlayer(this.externalVideoId) {
    _controller = YoutubePlayerController(
      params: const YoutubePlayerParams(
        showControls: false,
        enableCaption: false,
        enableKeyboard: false,
        pointerEvents: PointerEvents.none,
        videoStateUpdateInterval: 100,
      ),
    );
    unawaited(_controller.cueVideoById(videoId: externalVideoId));
    _subscription = _controller.stream.listen((value) {
      if (!_playing.isClosed) {
        _playing.add(value.playerState == PlayerState.playing ||
            value.playerState == PlayerState.buffering);
      }
    });
  }

  final String externalVideoId;
  late final YoutubePlayerController _controller;
  late final StreamSubscription<YoutubePlayerValue> _subscription;
  final StreamController<bool> _playing = StreamController<bool>.broadcast();

  @override
  Stream<bool> get playing => _playing.stream;

  @override
  Widget buildHost() => YoutubePlayer(
    controller: _controller,
    enableFullScreenOnVerticalDrag: false,
    autoFullScreen: false,
    keepAlive: true,
  );

  @override
  Future<void> play(int startMs, int endMs) => _controller.loadVideoById(
    videoId: externalVideoId,
    startSeconds: startMs / 1000,
    endSeconds: endMs / 1000,
  );

  @override
  Future<void> pause() => _controller.pauseVideo();

  @override
  Future<void> dispose() async {
    await _subscription.cancel();
    await _playing.close();
    try {
      await _controller.pauseVideo().timeout(const Duration(seconds: 2));
    } catch (_) {
      /* Closing the WebView also stops playback. */
    }
    await _controller.close();
  }
}
