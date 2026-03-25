import 'package:dartz/dartz.dart';
import '../../../../core/errors/failures.dart';
import '../entities/video.dart';
import '../repositories/home_repository.dart';

class ImportVideoUseCase {
  final HomeRepository repository;

  ImportVideoUseCase(this.repository);

  Future<Either<Failure, Video>> call(
      String url, {
        String userLanguage = 'vi',
      }) async {
    return repository.importVideo(url, userLanguage: userLanguage);
  }
}