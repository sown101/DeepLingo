import '../../../core/api/api_client.dart';
import '../domain/library_models.dart';
import '../domain/library_repository.dart';

class ApiLibraryRepository implements LibraryRepository {
  const ApiLibraryRepository(this._api);

  final ApiClient _api;

  @override
  Future<List<LibraryVideoSummary>> loadLibrary() async {
    final response = await _api.get('/learner/me/library/videos');
    return decodeLibraryResponse(() {
      if (response is! List) {
        throw const FormatException('Expected a Library list');
      }
      return response
          .map(
            (item) => LibraryVideoSummary.fromJson(
              _object(item, 'Invalid Library item'),
            ),
          )
          .toList(growable: false);
    });
  }

  @override
  Future<LibraryVideoImportResult> importYouTubeVideo(String url) async =>
      _importResult(
        await _api.post('/learner/me/library/videos', body: {'url': url}),
      );

  @override
  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId) async {
    final response = await _api.get(
      '/learner/me/library/videos/$libraryItemId',
    );
    return decodeLibraryResponse(
      () => LibraryVideoDetail.fromJson(
        _object(response, 'Invalid Library video detail'),
      ),
    );
  }

  @override
  Future<LibraryVideoImportResult> retryVideoProcessing(
    String libraryItemId,
  ) async => _importResult(
    await _api.post('/learner/me/library/videos/$libraryItemId/retry'),
  );

  LibraryVideoImportResult _importResult(Object? response) =>
      decodeLibraryResponse(
        () => LibraryVideoImportResult.fromJson(
          _object(response, 'Invalid Library import response'),
        ),
      );
}

Map<String, Object?> _object(Object? value, String message) {
  if (value is! Map) throw FormatException(message);
  return Map<String, Object?>.from(value);
}
