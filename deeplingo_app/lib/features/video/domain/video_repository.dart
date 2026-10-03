import 'video_models.dart';

abstract interface class VideoRepository {
  Future<PlayableVideo> loadVideo(String libraryItemId);
  Future<VideoTranscript> loadTranscript(String libraryItemId);
}
