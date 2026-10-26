import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../domain/library_models.dart';
import '../domain/library_repository.dart';

enum VideoDetailLoadStatus { initial, loading, loaded, failure }

class VideoDetailState {
  const VideoDetailState({
    this.status = VideoDetailLoadStatus.initial,
    this.detail,
    this.failure,
  });

  final VideoDetailLoadStatus status;
  final LibraryVideoDetail? detail;
  final AppFailure? failure;
}

class VideoDetailCubit extends Cubit<VideoDetailState> {
  VideoDetailCubit({required this.repository, required this.libraryItemId})
    : super(const VideoDetailState());

  final LibraryRepository repository;
  final String libraryItemId;

  /// Shows the last known detail while revalidating; a failed revalidation
  /// keeps it on screen, a failed first load shows the error state.
  Future<void> load() async {
    final known = state.detail ?? repository.cachedVideoDetail(libraryItemId);
    emit(
      known == null
          ? const VideoDetailState(status: VideoDetailLoadStatus.loading)
          : VideoDetailState(status: VideoDetailLoadStatus.loaded, detail: known),
    );
    try {
      final detail = await repository.loadVideoDetail(libraryItemId);
      if (isClosed) return;
      emit(
        VideoDetailState(status: VideoDetailLoadStatus.loaded, detail: detail),
      );
    } on AppFailure catch (failure) {
      if (isClosed || known != null) return;
      emit(
        VideoDetailState(
          status: VideoDetailLoadStatus.failure,
          failure: failure,
        ),
      );
    } catch (_) {
      if (isClosed || known != null) return;
      emit(
        const VideoDetailState(
          status: VideoDetailLoadStatus.failure,
          failure: UnknownFailure(),
        ),
      );
    }
  }
}
