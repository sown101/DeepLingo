import 'package:dartz/dartz.dart';
import '../../../../core/errors/failures.dart';
import '../entities/channel.dart';
import '../entities/video.dart';

abstract class HomeRepository {
  Future<Either<Failure, List<Channel>>> getFeaturedChannels();
  Future<Either<Failure, List<Video>>> getFeaturedVideos({String? category});
  Future<Either<Failure, List<Video>>> getMyImportedVideos();

  /// [userLanguage]: Ngôn ngữ mẹ đẻ của user để dịch subtitle khi import.
  Future<Either<Failure, Video>> importVideo(
      String url, {
        String userLanguage,
      });

  Future<Either<Failure, List<Video>>> searchVideos(String query);
}