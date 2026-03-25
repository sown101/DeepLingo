import '../models/channel_model.dart';
import '../models/video_model.dart';

abstract class HomeRemoteDataSource {
  Future<List<ChannelModel>> getFeaturedChannels();

  Future<List<VideoModel>> getFeaturedVideos({
    String? category,
    String? language,
  });

  Future<List<VideoModel>> getMyImportedVideos();

  /// Import video.
  /// [userLanguage]: Ngôn ngữ mẹ đẻ của user (vi, zh, ja, ...).
  /// Backend sẽ tìm caption track sẵn có hoặc AI dịch batch sang ngôn ngữ này.
  Future<VideoModel> importVideo(
      String url, {
        String userLanguage,
      });

  Future<List<VideoModel>> searchVideos(String query);
}