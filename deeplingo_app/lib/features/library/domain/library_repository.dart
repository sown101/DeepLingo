import 'library_models.dart';

abstract interface class LibraryRepository {
  Future<List<LibraryVideoSummary>> loadLibrary();

  /// Last loaded values for immediate display while loads revalidate.
  List<LibraryVideoSummary>? get cachedLibrary;
  LibraryVideoDetail? cachedVideoDetail(String libraryItemId);

  Future<LibraryVideoImportResult> importYouTubeVideo(String url);

  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId);

  Future<LibraryVideoImportResult> retryVideoProcessing(String libraryItemId);
}

abstract interface class LibraryLearningRepository {
  Future<Map<String, VideoCoverage>> loadCoverage();
  Future<LibraryVideoImportResult> retryLearningPreparation(
    String libraryItemId,
  );
}
