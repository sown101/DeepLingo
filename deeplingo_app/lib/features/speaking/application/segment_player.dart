/// Plays one trusted source-video window for shadowing (the watch screen's player).
abstract interface class SegmentPlayer {
  Stream<bool> get playing;
  Future<void> play(int startMs, int endMs);
  Future<void> pause();
}
