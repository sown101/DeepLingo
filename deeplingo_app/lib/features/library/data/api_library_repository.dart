import '../../../core/api/api_client.dart';
import '../../../core/cache/read_cache.dart';
import '../domain/library_models.dart';
import '../domain/library_repository.dart';

class ApiLibraryRepository
    implements LibraryRepository, LibraryLearningRepository {
  const ApiLibraryRepository(this._api, {this._cache});

  static const _libraryKey = 'library.list';
  static String _detailKey(String libraryItemId) =>
      'library.detail.$libraryItemId';

  final ApiClient _api;
  final ReadCache? _cache;

  @override
  List<LibraryVideoSummary>? get cachedLibrary =>
      _cache?.peek<List<LibraryVideoSummary>>(_libraryKey);

  @override
  LibraryVideoDetail? cachedVideoDetail(String libraryItemId) =>
      _cache?.peek<LibraryVideoDetail>(_detailKey(libraryItemId));

  @override
  Future<List<LibraryVideoSummary>> loadLibrary() =>
      _cache?.fetch(_libraryKey, _loadLibrary) ?? _loadLibrary();

  Future<List<LibraryVideoSummary>> _loadLibrary() async {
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
  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId) {
    Future<LibraryVideoDetail> load() => _loadVideoDetail(libraryItemId);
    return _cache?.fetch(_detailKey(libraryItemId), load) ?? load();
  }

  Future<LibraryVideoDetail> _loadVideoDetail(String libraryItemId) async {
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

  @override
  Future<Map<String, VideoCoverage>> loadCoverage() async {
    final response = await _api.get('/learner/me/video-coverage');
    return decodeLibraryResponse(() {
      if (response is! List) {
        throw const FormatException('Invalid video coverage');
      }
      final result = <String, VideoCoverage>{};
      for (final item in response) {
        final row = _object(item, 'Invalid coverage entry');
        final id = row['library_item_id'];
        final fraction = row['coverage'];
        final label = VideoCoverageLabel.values
            .where((value) => value.name == row['label'])
            .firstOrNull;
        if (id is String &&
            fraction is num &&
            fraction.isFinite &&
            fraction >= 0 &&
            fraction <= 1 &&
            label != null) {
          result[id] = VideoCoverage(label, fraction.toDouble());
        }
      }
      return Map.unmodifiable(result);
    });
  }

  @override
  Future<LibraryVideoImportResult> retryLearningPreparation(
    String libraryItemId,
  ) async => _importResult(
    await _api.post('/learner/me/library/videos/$libraryItemId/learning/retry'),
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
