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

  Future<void> load() async {
    emit(const VideoDetailState(status: VideoDetailLoadStatus.loading));
    try {
      final detail = await repository.loadVideoDetail(libraryItemId);
      if (isClosed) return;
      emit(
        VideoDetailState(status: VideoDetailLoadStatus.loaded, detail: detail),
      );
    } on AppFailure catch (failure) {
      if (isClosed) return;
      emit(
        VideoDetailState(
          status: VideoDetailLoadStatus.failure,
          failure: failure,
        ),
      );
    } catch (_) {
      if (isClosed) return;
      emit(
        const VideoDetailState(
          status: VideoDetailLoadStatus.failure,
          failure: UnknownFailure(),
        ),
      );
    }
  }
}
