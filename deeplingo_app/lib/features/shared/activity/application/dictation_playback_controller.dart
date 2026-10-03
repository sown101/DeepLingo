import 'dart:async';

import 'package:flutter/widgets.dart';

import '../domain/activity_execution.dart';

enum DictationPlaybackStatus {
  initializing,
  ready,
  playing,
  paused,
  completed,
  error,
}

class DictationPlaybackSnapshot {
  const DictationPlaybackSnapshot({
    required this.status,
    required this.current,
    required this.duration,
    this.errorMessage,
  });

  final DictationPlaybackStatus status;
  final Duration current;
  final Duration duration;
  final String? errorMessage;

  double get progress {
    if (duration.inMilliseconds <= 0) return 0;
    return (current.inMilliseconds / duration.inMilliseconds).clamp(0, 1);
  }
}

abstract interface class DictationPlaybackController implements Listenable {
  DictationPlaybackSnapshot get snapshot;
  Widget buildHost();
  Future<void> play();
  Future<void> pause();
  Future<void> replay();
  void dispose();
}

abstract interface class DictationPlaybackControllerFactory {
  DictationPlaybackController create(SourceMediaWindow window);
}

enum MediaPlayerEvent { ready, playing, paused, ended, error }

abstract interface class WindowedMediaPlayer {
  Stream<MediaPlayerEvent> get events;
  Stream<Duration> get positions;
  String? get errorMessage;
  Widget buildHost();
  Future<void> seekTo(Duration position);
  Future<void> play();
  Future<void> pause();
  Future<void> dispose();
}

class BoundedDictationPlaybackController extends ChangeNotifier
    implements DictationPlaybackController {
  BoundedDictationPlaybackController({
    required this.window,
    required this.player,
    this.endTolerance = const Duration(milliseconds: 75),
  }) : _snapshot = DictationPlaybackSnapshot(
         status: DictationPlaybackStatus.initializing,
         current: Duration.zero,
         duration: Duration(milliseconds: window.endMs - window.startMs),
       ) {
    _eventSubscription = player.events.listen(_onEvent);
    _positionSubscription = player.positions.listen(_onPosition);
  }

  final SourceMediaWindow window;
  final WindowedMediaPlayer player;
  final Duration endTolerance;
  late final StreamSubscription<MediaPlayerEvent> _eventSubscription;
  late final StreamSubscription<Duration> _positionSubscription;
  DictationPlaybackSnapshot _snapshot;
  bool _disposed = false;
  bool _stoppingAtBoundary = false;

  Duration get _start => Duration(milliseconds: window.startMs);
  Duration get _end => Duration(milliseconds: window.endMs);

  @override
  DictationPlaybackSnapshot get snapshot => _snapshot;

  @override
  Widget buildHost() => player.buildHost();

  @override
  Future<void> play() async {
    if (_disposed || snapshot.status == DictationPlaybackStatus.error) return;
    try {
      if (snapshot.status == DictationPlaybackStatus.ready ||
          snapshot.status == DictationPlaybackStatus.completed) {
        await player.seekTo(_start);
      }
      await player.play();
    } catch (_) {
      _setError('Unable to start audio playback.');
    }
  }

  @override
  Future<void> pause() async {
    if (_disposed || snapshot.status == DictationPlaybackStatus.error) return;
    try {
      await player.pause();
    } catch (_) {
      _setError('Unable to pause audio playback.');
    }
  }

  @override
  Future<void> replay() async {
    if (_disposed || snapshot.status == DictationPlaybackStatus.error) return;
    try {
      await player.seekTo(_start);
      _update(DictationPlaybackStatus.ready, current: Duration.zero);
      await player.play();
    } catch (_) {
      _setError('Unable to replay this audio segment.');
    }
  }

  void _onEvent(MediaPlayerEvent event) {
    if (_disposed) return;
    switch (event) {
      case MediaPlayerEvent.ready:
        _update(DictationPlaybackStatus.ready);
      case MediaPlayerEvent.playing:
        _update(DictationPlaybackStatus.playing);
      case MediaPlayerEvent.paused:
        if (!_stoppingAtBoundary) {
          _update(DictationPlaybackStatus.paused);
        }
      case MediaPlayerEvent.ended:
        _update(DictationPlaybackStatus.completed, current: snapshot.duration);
      case MediaPlayerEvent.error:
        _setError(player.errorMessage ?? 'Audio playback is unavailable.');
    }
  }

  Future<void> _onPosition(Duration absolutePosition) async {
    if (_disposed) return;
    final relative = absolutePosition - _start;
    final clamped = Duration(
      milliseconds: relative.inMilliseconds.clamp(
        0,
        snapshot.duration.inMilliseconds,
      ),
    );
    _update(snapshot.status, current: clamped);
    if (snapshot.status == DictationPlaybackStatus.playing &&
        absolutePosition >= _end - endTolerance &&
        !_stoppingAtBoundary) {
      _stoppingAtBoundary = true;
      try {
        await player.pause();
        _update(DictationPlaybackStatus.completed, current: snapshot.duration);
      } catch (_) {
        _setError('Unable to stop at the end of the audio segment.');
      } finally {
        _stoppingAtBoundary = false;
      }
    }
  }

  void _update(DictationPlaybackStatus status, {Duration? current}) {
    if (_disposed) return;
    _snapshot = DictationPlaybackSnapshot(
      status: status,
      current: current ?? snapshot.current,
      duration: snapshot.duration,
    );
    notifyListeners();
  }

  void _setError(String message) {
    if (_disposed) return;
    _snapshot = DictationPlaybackSnapshot(
      status: DictationPlaybackStatus.error,
      current: snapshot.current,
      duration: snapshot.duration,
      errorMessage: message,
    );
    notifyListeners();
  }

  @override
  void dispose() {
    if (_disposed) return;
    _disposed = true;
    unawaited(_eventSubscription.cancel());
    unawaited(_positionSubscription.cancel());
    unawaited(player.dispose());
    super.dispose();
  }
}
