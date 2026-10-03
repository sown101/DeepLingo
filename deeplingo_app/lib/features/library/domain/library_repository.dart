import 'library_models.dart';

abstract interface class LibraryRepository {
  Future<List<LibraryVideoSummary>> loadLibrary();

  Future<LibraryVideoImportResult> importYouTubeVideo(String url);

  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId);

  Future<LibraryVideoImportResult> retryVideoProcessing(String libraryItemId);
}
