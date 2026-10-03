import 'package:deeplingo_app/features/library/application/library_bloc.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes.dart';

Future<LibraryState> _waitFor(
  LibraryBloc bloc,
  bool Function(LibraryState state) predicate,
) async {
  if (predicate(bloc.state)) return bloc.state;
  return bloc.stream.firstWhere(predicate).timeout(const Duration(seconds: 1));
}

void main() {
  test('duplicate imports update one Library card', () async {
    final repository = FakeLibraryRepository()
      ..importResult = LibraryVideoImportResult(
        commandStatus: LibraryImportCommandStatus.reused,
        item: libraryDetail(),
      );
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(hours: 1),
    );

    bloc.add(const LibraryVideoImportRequested('https://youtu.be/video'));
    await _waitFor(bloc, (state) => state.items.isNotEmpty);
    bloc.add(const LibraryVideoImportRequested('https://youtu.be/video'));
    await _waitFor(
      bloc,
      (state) => repository.importCalls == 2 && !state.isImporting,
    );

    expect(repository.importedUrl, 'https://youtu.be/video');
    expect(bloc.state.items, hasLength(1));
    await bloc.close();
  });

  test('polls pending to processing to ready then stops', () async {
    final repository = FakeLibraryRepository()
      ..library = [libraryDetail()]
      ..detailResponses.addAll([
        libraryDetail(status: VideoProcessingStatus.processing),
        libraryDetail(
          status: VideoProcessingStatus.ready,
          transcriptAvailable: true,
        ),
      ]);
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(milliseconds: 5),
    )..add(const LibraryStarted());

    final ready = await _waitFor(
      bloc,
      (state) =>
          state.items.firstOrNull?.processingStatus ==
          VideoProcessingStatus.ready,
    );

    expect(ready.items.single.processingStatus, VideoProcessingStatus.ready);
    expect(repository.detailCalls, 2);
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(repository.detailCalls, 2);
    await bloc.close();
  });

  test('polls processing to failed then stops', () async {
    const failure = LibraryVideoFailure(
      code: 'processing_failed',
      retryable: true,
    );
    final repository = FakeLibraryRepository()
      ..library = [libraryDetail(status: VideoProcessingStatus.processing)]
      ..detailResponses.add(
        libraryDetail(status: VideoProcessingStatus.failed, failure: failure),
      );
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(milliseconds: 5),
    )..add(const LibraryStarted());

    await _waitFor(
      bloc,
      (state) =>
          state.items.firstOrNull?.processingStatus ==
          VideoProcessingStatus.failed,
    );

    expect(repository.detailCalls, 1);
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(repository.detailCalls, 1);
    await bloc.close();
  });

  test('closing Bloc cancels scheduled polling', () async {
    final repository = FakeLibraryRepository()..library = [libraryDetail()];
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(milliseconds: 40),
    )..add(const LibraryStarted());
    await _waitFor(bloc, (state) => state.status == LibraryLoadStatus.loaded);

    await bloc.close();
    await Future<void>.delayed(const Duration(milliseconds: 80));

    expect(repository.detailCalls, 0);
  });

  test('retry reuses Library item and returns it to pending', () async {
    const failure = LibraryVideoFailure(
      code: 'processing_failed',
      retryable: true,
    );
    final repository = FakeLibraryRepository()
      ..library = [
        libraryDetail(status: VideoProcessingStatus.failed, failure: failure),
      ];
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(hours: 1),
    )..add(const LibraryStarted());
    await _waitFor(bloc, (state) => state.status == LibraryLoadStatus.loaded);

    bloc.add(const LibraryVideoRetryRequested('library-1'));
    await _waitFor(
      bloc,
      (state) => repository.retryCalls == 1 && state.retryingItemIds.isEmpty,
    );

    expect(repository.retriedId, 'library-1');
    expect(bloc.state.items, hasLength(1));
    expect(
      bloc.state.items.single.processingStatus,
      VideoProcessingStatus.pending,
    );
    await bloc.close();
  });
}
