import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:youtube_player_iframe/youtube_player_iframe.dart';

import '../application/video_media_controller.dart';

class YouTubeVideoController extends ChangeNotifier
    implements VideoMediaController {
  YouTubeVideoController(String externalVideoId) {
    _controller = YoutubePlayerController(
      params: const YoutubePlayerParams(
        showControls: true,
        showFullscreenButton: false,
        enableCaption: false,
        videoStateUpdateInterval: 250,
      ),
      onWebResourceError: (_) => _update(status: VideoMediaStatus.error),
    );
    _values = _controller.stream.listen((value) {
      final status = value.hasError
          ? VideoMediaStatus.error
          : switch (value.playerState) {
              PlayerState.cued => VideoMediaStatus.ready,
              PlayerState.playing => VideoMediaStatus.playing,
              PlayerState.paused => VideoMediaStatus.paused,
              PlayerState.ended => VideoMediaStatus.ended,
              _ => _snapshot.status,
            };
      if (status != VideoMediaStatus.loading) _deadline?.cancel();
      _update(status: status, duration: value.metaData.duration);
    });
    _positions = _controller.videoStateStream.listen(
      (value) => _update(position: value.position),
    );
    _deadline = Timer(
      const Duration(seconds: 25),
      () => _update(status: VideoMediaStatus.error),
    );
    unawaited(_cue(externalVideoId));
  }

  late final YoutubePlayerController _controller;
  late final StreamSubscription<YoutubePlayerValue> _values;
  late final StreamSubscription<YoutubeVideoState> _positions;
  Timer? _deadline;
  bool _closed = false;
  VideoMediaSnapshot _snapshot = const VideoMediaSnapshot();

  @override
  VideoMediaSnapshot get snapshot => _snapshot;

  Future<void> _cue(String id) async {
    try {
      await _controller.cueVideoById(videoId: id);
    } catch (_) {
      _update(status: VideoMediaStatus.error);
    }
  }

  void _update({
    VideoMediaStatus? status,
    Duration? position,
    Duration? duration,
  }) {
    if (_closed) return;
    _snapshot = VideoMediaSnapshot(
      status: status ?? _snapshot.status,
      position: position ?? _snapshot.position,
      duration: duration ?? _snapshot.duration,
    );
    notifyListeners();
  }

  @override
  Widget buildHost() => YoutubePlayer(
    controller: _controller,
    autoFullScreen: false,
    enableFullScreenOnVerticalDrag: false,
    keepAlive: true,
  );
  @override
  Future<void> play() => _controller.playVideo();
  @override
  Future<void> pause() => _controller.pauseVideo();
  @override
  Future<void> seek(Duration position) => _controller.seekTo(
    seconds: position.inMilliseconds / 1000,
    allowSeekAhead: true,
  );

  @override
  Future<void> setRate(double rate) => _controller.setPlaybackRate(rate);

  @override
  Future<void> close() async {
    if (_closed) return;
    _closed = true;
    _deadline?.cancel();
    await _values.cancel();
    await _positions.cancel();
    try {
      await _controller.pauseVideo().timeout(const Duration(seconds: 2));
    } catch (_) {
      /* Closing the WebView also stops playback. */
    }
    await _controller.close();
    super.dispose();
  }
}
