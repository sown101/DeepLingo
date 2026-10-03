import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:youtube_player_iframe/youtube_player_iframe.dart';

import '../application/dictation_playback_controller.dart';
import '../domain/activity_execution.dart';

/// Creates the existing trusted, bounded YouTube source-window player.
class ProductionDictationPlaybackControllerFactory
    implements DictationPlaybackControllerFactory {
  const ProductionDictationPlaybackControllerFactory();

  @override
  DictationPlaybackController create(SourceMediaWindow window) {
    if (window.provider.toLowerCase() != 'youtube') {
      return _UnavailablePlaybackController(
        window,
        'This audio provider is not supported.',
      );
    }
    return BoundedDictationPlaybackController(
      window: window,
      player: YouTubeWindowedMediaPlayer(window),
    );
  }
}

class YouTubeWindowedMediaPlayer implements WindowedMediaPlayer {
  YouTubeWindowedMediaPlayer(this.window) {
    _controller = YoutubePlayerController(
      params: const YoutubePlayerParams(
        showControls: false,
        enableCaption: false,
        enableKeyboard: false,
        pointerEvents: PointerEvents.none,
        videoStateUpdateInterval: 50,
      ),
      onWebResourceError: (_) {
        _errorMessage = 'Unable to load this YouTube source.';
        if (!_events.isClosed) _events.add(MediaPlayerEvent.error);
      },
    );
    unawaited(
      _controller.cueVideoById(
        videoId: window.externalVideoId,
        startSeconds: window.startMs / 1000,
        endSeconds: window.endMs / 1000,
      ),
    );
    _valueSubscription = _controller.stream.listen((value) {
      if (value.hasError) {
        _errorMessage = 'This YouTube video is unavailable for playback.';
        if (!_events.isClosed) _events.add(MediaPlayerEvent.error);
        return;
      }
      final event = switch (value.playerState) {
        PlayerState.cued || PlayerState.unStarted => MediaPlayerEvent.ready,
        PlayerState.playing => MediaPlayerEvent.playing,
        PlayerState.paused => MediaPlayerEvent.paused,
        PlayerState.ended => MediaPlayerEvent.ended,
        _ => null,
      };
      if (event != null && !_events.isClosed) _events.add(event);
    });
    _positionSubscription = _controller.videoStateStream.listen((value) {
      if (!_positions.isClosed) _positions.add(value.position);
    });
  }

  final SourceMediaWindow window;
  final StreamController<MediaPlayerEvent> _events =
      StreamController<MediaPlayerEvent>.broadcast();
  final StreamController<Duration> _positions =
      StreamController<Duration>.broadcast();
  late final YoutubePlayerController _controller;
  late final StreamSubscription<YoutubePlayerValue> _valueSubscription;
  late final StreamSubscription<YoutubeVideoState> _positionSubscription;
  String? _errorMessage;

  @override
  Stream<MediaPlayerEvent> get events => _events.stream;

  @override
  Stream<Duration> get positions => _positions.stream;

  @override
  String? get errorMessage => _errorMessage;

  @override
  Widget buildHost() => YoutubePlayer(
    controller: _controller,
    enableFullScreenOnVerticalDrag: false,
    autoFullScreen: false,
    keepAlive: true,
  );

  @override
  Future<void> seekTo(Duration position) => _controller.seekTo(
    seconds: position.inMilliseconds / 1000,
    allowSeekAhead: true,
  );

  @override
  Future<void> play() => _controller.playVideo();

  @override
  Future<void> pause() => _controller.pauseVideo();

  @override
  Future<void> dispose() async {
    await _valueSubscription.cancel();
    await _positionSubscription.cancel();
    await _controller.close();
    await _events.close();
    await _positions.close();
  }
}

class _UnavailablePlaybackController extends ChangeNotifier
    implements DictationPlaybackController {
  _UnavailablePlaybackController(SourceMediaWindow window, String message)
    : snapshot = DictationPlaybackSnapshot(
        status: DictationPlaybackStatus.error,
        current: Duration.zero,
        duration: Duration(milliseconds: window.endMs - window.startMs),
        errorMessage: message,
      );

  @override
  final DictationPlaybackSnapshot snapshot;

  @override
  Widget buildHost() => const SizedBox.shrink();

  @override
  Future<void> pause() async {}

  @override
  Future<void> play() async {}

  @override
  Future<void> replay() async {}
}
