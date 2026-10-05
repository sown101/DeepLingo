import 'package:flutter/widgets.dart';

/// Plays one trusted source-video window for shadowing.
abstract interface class SegmentPlayer {
  Widget buildHost();
  Stream<bool> get playing;
  Future<void> play(int startMs, int endMs);
  Future<void> pause();
  Future<void> dispose();
}

typedef SegmentPlayerFactory = SegmentPlayer Function(String externalVideoId);
