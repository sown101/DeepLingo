import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;

// Home feature
import 'features/home/data/datasources/home_remote_datasource.dart';
import 'features/home/data/datasources/home_remote_datasource_impl.dart';
import 'features/home/data/repositories/home_repository_impl.dart';
import 'features/home/domain/repositories/home_repository.dart';
import 'features/home/presentation/blocs/home/home_bloc.dart';

// Video Player feature
import 'features/video_player/data/datasources/subtitle_remote_datasource.dart';
import 'features/video_player/data/repositories/subtitle_repository_impl.dart';
import 'features/video_player/domain/repositories/subtitle_repository.dart';

final sl = GetIt.instance;

Future<void> init() async {
  //! Features - Home
  sl.registerFactory(() => HomeBloc(repository: sl()));
  sl.registerLazySingleton<HomeRepository>(
        () => HomeRepositoryImpl(remoteDataSource: sl()),
  );
  sl.registerLazySingleton<HomeRemoteDataSource>(
        () => HomeRemoteDataSourceImpl(client: sl()),
  );

  //! Features - Video Player
  sl.registerLazySingleton<SubtitleRepository>(
        () => SubtitleRepositoryImpl(remoteDataSource: sl()),
  );
  sl.registerLazySingleton<SubtitleRemoteDataSource>(
        () => SubtitleRemoteDataSourceImpl(client: sl()),
  );

  //! External
  sl.registerLazySingleton(() => http.Client());
}

// ─────────────────────────────────────────────────────────────────────────────
// QUAN TRỌNG: Cập nhật route /video-player trong main.dart / router
//
// home_page.dart giờ truyền Video object (không chỉ videoId):
//   Navigator.pushNamed(context, '/video-player', arguments: video);
//
// Route cần đọc Video object:
//
//   '/video-player': (context) {
//     final video = ModalRoute.of(context)!.settings.arguments;
//     if (video is Video) {
//       return VideoPlayerPage(videoId: video.videoId, video: video);
//     }
//     // Fallback nếu vẫn truyền String
//     if (video is String) {
//       return VideoPlayerPage(videoId: video);
//     }
//     return const SizedBox.shrink();
//   },
// ─────────────────────────────────────────────────────────────────────────────