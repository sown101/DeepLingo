import 'package:dartz/dartz.dart';
import '../../../../core/errors/failures.dart';
import '../../domain/entities/subtitle.dart';
import '../../domain/repositories/subtitle_repository.dart';
import '../datasources/subtitle_remote_datasource.dart';

class SubtitleRepositoryImpl implements SubtitleRepository {
  final SubtitleRemoteDataSource remoteDataSource;

  SubtitleRepositoryImpl({required this.remoteDataSource});

  @override
  Future<Either<Failure, List<Subtitle>>> getSubtitles(
      String videoId, {
        String? language,
      }) async {
    try {
      final subtitles = await remoteDataSource.getSubtitles(
        videoId,
        language: language,
      );
      return Right(subtitles);
    } catch (e) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, SubtitleExplanation>> explainSegment(
      String subtitleId, {
        String userLanguage = 'vi',
        String sourceLanguage = 'en',
        String? userQuestion,
      }) async {
    try {
      final explanation = await remoteDataSource.explainSegment(
        subtitleId,
        userLanguage: userLanguage,
        sourceLanguage: sourceLanguage,
        userQuestion: userQuestion,
      );
      return Right(explanation);
    } catch (e) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, List<Subtitle>>> searchSubtitles(
      String videoId,
      String query, {
        String? language,
      }) async {
    try {
      final results = await remoteDataSource.searchSubtitles(
        videoId,
        query,
        language: language,
      );
      return Right(results);
    } catch (e) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, Map<String, List<Subtitle>>>> getLearningHighlights(
      String videoId) async {
    try {
      final result = await remoteDataSource.getLearningHighlights(videoId);
      return Right(result);
    } catch (e) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, List<Map<String, dynamic>>>> getVocabularySummary(
      String videoId) async {
    try {
      final result = await remoteDataSource.getVocabularySummary(videoId);
      return Right(result);
    } catch (e) {
      return Left(ServerFailure());
    }
  }

  @override
  Future<Either<Failure, Map<String, dynamic>>> getStatistics(
      String videoId) async {
    try {
      final result = await remoteDataSource.getStatistics(videoId);
      return Right(result);
    } catch (e) {
      return Left(ServerFailure());
    }
  }
}