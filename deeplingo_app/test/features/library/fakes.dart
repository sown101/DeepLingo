import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';

LibraryVideoDetail libraryDetail({
  String id = 'library-1',
  String title = 'Everyday Japanese',
  VideoProcessingStatus status = VideoProcessingStatus.pending,
  LearningPreparationStatus learningStatus =
      LearningPreparationStatus.notStarted,
  LibraryVideoFailure? failure,
  bool transcriptAvailable = false,
}) => LibraryVideoDetail(
  libraryItemId: id,
  videoId: 'video-$id',
  title: title,
  source: 'youtube',
  processingStatus: status,
  learningStatus: learningStatus,
  languageCode: 'ja',
  addedAt: DateTime.utc(2026, 9, 22),
  durationMs: 125000,
  failure: failure,
  description: 'A safe video description.',
  transcriptAvailable: transcriptAvailable,
);

class FakeLibraryRepository implements LibraryRepository {
  List<LibraryVideoSummary> library = [];
  final List<LibraryVideoDetail> detailResponses = [];
  LibraryVideoImportResult? importResult;
  LibraryVideoImportResult? retryResult;
  AppFailure? loadFailure;
  AppFailure? detailFailure;
  AppFailure? importFailure;
  AppFailure? retryFailure;
  String? importedUrl;
  String? loadedDetailId;
  String? retriedId;
  int importCalls = 0;
  int detailCalls = 0;
  int retryCalls = 0;

  @override
  Future<LibraryVideoImportResult> importYouTubeVideo(String url) async {
    importCalls++;
    importedUrl = url;
    if (importFailure case final failure?) throw failure;
    return importResult ??
        LibraryVideoImportResult(
          commandStatus: LibraryImportCommandStatus.accepted,
          item: libraryDetail(),
        );
  }

  @override
  Future<List<LibraryVideoSummary>> loadLibrary() async {
    if (loadFailure case final failure?) throw failure;
    return List.of(library);
  }

  @override
  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId) async {
    detailCalls++;
    loadedDetailId = libraryItemId;
    if (detailFailure case final failure?) throw failure;
    if (detailResponses.isNotEmpty) return detailResponses.removeAt(0);
    return libraryDetail(
      id: libraryItemId,
      status: VideoProcessingStatus.ready,
    );
  }

  @override
  Future<LibraryVideoImportResult> retryVideoProcessing(
    String libraryItemId,
  ) async {
    retryCalls++;
    retriedId = libraryItemId;
    if (retryFailure case final failure?) throw failure;
    return retryResult ??
        LibraryVideoImportResult(
          commandStatus: LibraryImportCommandStatus.retryAccepted,
          item: libraryDetail(id: libraryItemId),
        );
  }

  @override
  List<LibraryVideoSummary>? get cachedLibrary => null;

  @override
  LibraryVideoDetail? cachedVideoDetail(String libraryItemId) => null;
}
