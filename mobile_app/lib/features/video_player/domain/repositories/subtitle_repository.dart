import 'package:dartz/dartz.dart';
import '../../../../core/errors/failures.dart';
import '../entities/subtitle.dart';

abstract class SubtitleRepository {
  Future<Either<Failure, List<Subtitle>>> getSubtitles(
      String videoId, {
        String? language,
      });

  /// On-demand: giải thích 1 câu (cache hit hoặc AI mới tạo)
  Future<Either<Failure, SubtitleExplanation>> explainSegment(
      String subtitleId, {
        String userLanguage,
        String sourceLanguage,
        String? userQuestion,
      });

  Future<Either<Failure, List<Subtitle>>> searchSubtitles(
      String videoId,
      String query, {
        String? language,
      });

  Future<Either<Failure, Map<String, List<Subtitle>>>> getLearningHighlights(
      String videoId);

  Future<Either<Failure, List<Map<String, dynamic>>>> getVocabularySummary(
      String videoId);

  Future<Either<Failure, Map<String, dynamic>>> getStatistics(String videoId);
}