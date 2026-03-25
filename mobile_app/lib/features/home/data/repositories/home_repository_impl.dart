import 'package:dartz/dartz.dart';
import '../../../../core/errors/exceptions.dart';
import '../../../../core/errors/failures.dart';
import '../../domain/entities/channel.dart';
import '../../domain/entities/video.dart';
import '../../domain/repositories/home_repository.dart';
import '../datasources/home_remote_datasource.dart';

class HomeRepositoryImpl implements HomeRepository {
  final HomeRemoteDataSource remoteDataSource;

  HomeRepositoryImpl({required this.remoteDataSource});

  @override
  Future<Either<Failure, List<Channel>>> getFeaturedChannels() async {
    try {
      return Right(await remoteDataSource.getFeaturedChannels());
    } on ServerException {
      return Left(ServerFailure());
    } catch (_) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, List<Video>>> getFeaturedVideos(
      {String? category}) async {
    try {
      return Right(
          await remoteDataSource.getFeaturedVideos(category: category));
    } on ServerException {
      return Left(ServerFailure());
    } catch (_) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, List<Video>>> getMyImportedVideos() async {
    try {
      return Right(await remoteDataSource.getMyImportedVideos());
    } on ServerException {
      return Left(ServerFailure());
    } catch (_) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, Video>> importVideo(
      String url, {
        String userLanguage = 'vi',
      }) async {
    try {
      return Right(await remoteDataSource.importVideo(
        url,
        userLanguage: userLanguage,
      ));
    } on ServerException {
      return Left(ServerFailure());
    } catch (_) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, List<Video>>> searchVideos(String query) async {
    try {
      return Right(await remoteDataSource.searchVideos(query));
    } on ServerException {
      return Left(ServerFailure());
    } catch (_) {
      return Left(ServerFailure());
    }
  }
}