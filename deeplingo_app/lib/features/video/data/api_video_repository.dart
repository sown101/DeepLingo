import '../../../core/api/api_client.dart';
import '../domain/video_models.dart';
import '../domain/video_repository.dart';

class ApiVideoRepository implements VideoRepository {
  const ApiVideoRepository(this.api);
  final ApiClient api;

  @override
  Future<PlayableVideo> loadVideo(String libraryItemId) async {
    final value = await api.get(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}/playback',
    );
    return decodeVideo(() {
      final video = PlayableVideo.fromJson(videoObject(value));
      if (video.libraryItemId != libraryItemId) {
        throw const FormatException('Wrong item');
      }
      return video;
    });
  }

  @override
  Future<VideoTranscript> loadTranscript(String libraryItemId) async {
    final value = await api.get(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}/transcript',
    );
    return decodeVideo(() {
      final transcript = VideoTranscript.fromJson(videoObject(value));
      if (transcript.libraryItemId != libraryItemId) {
        throw const FormatException('Wrong item');
      }
      return transcript;
    });
  }
}
