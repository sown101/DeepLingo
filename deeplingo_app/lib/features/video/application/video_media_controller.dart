import 'package:flutter/widgets.dart';

enum VideoMediaStatus { loading, ready, playing, paused, ended, error }

class VideoMediaSnapshot {
  const VideoMediaSnapshot({
    this.status = VideoMediaStatus.loading,
    this.position = Duration.zero,
    this.duration = Duration.zero,
  });
  final VideoMediaStatus status;
  final Duration position;
  final Duration duration;
}

abstract interface class VideoMediaController implements Listenable {
  VideoMediaSnapshot get snapshot;
  Widget buildHost();
  Future<void> play();
  Future<void> pause();
  Future<void> seek(Duration position);

  /// Playback speed (0.25-2); dictation practice slows sentences down.
  Future<void> setRate(double rate);
  Future<void> close();
}

typedef VideoMediaFactory = VideoMediaController Function(
  String externalVideoId,
);
