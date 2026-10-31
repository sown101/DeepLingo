import 'dart:async';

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
    this.resumeMs,
  });

  final VideoDetailLoadStatus status;
  final LibraryVideoDetail? detail;
  final AppFailure? failure;

  /// Where the learner stopped watching, when the server has a position to resume.
  final int? resumeMs;
}

class VideoDetailCubit extends Cubit<VideoDetailState> {
  VideoDetailCubit({
    required this.repository,
    required this.libraryItemId,
    this.loadResume,
  }) : super(const VideoDetailState());

  final LibraryRepository repository;
  final String libraryItemId;

  /// The saved watch position; a failed read just leaves the plain Watch action.
  final Future<int?> Function()? loadResume;

  /// Shows the last known detail while revalidating; a failed revalidation
  /// keeps it on screen, a failed first load shows the error state.
  Future<void> load() async {
    final known = state.detail ?? repository.cachedVideoDetail(libraryItemId);
    emit(
      known == null
          ? const VideoDetailState(status: VideoDetailLoadStatus.loading)
          : VideoDetailState(
              status: VideoDetailLoadStatus.loaded,
              detail: known,
            ),
    );
    try {
      final detail = await repository.loadVideoDetail(libraryItemId);
      if (isClosed) return;
      emit(
        VideoDetailState(
          status: VideoDetailLoadStatus.loaded,
          detail: detail,
          resumeMs: state.resumeMs,
        ),
      );
      if (detail.processingStatus == VideoProcessingStatus.ready) {
        unawaited(_loadResume(detail));
      }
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

  Future<void> _loadResume(LibraryVideoDetail detail) async {
    final load = loadResume;
    if (load == null) return;
    try {
      final ms = await load();
      final current = state.detail;
      if (isClosed ||
          current == null ||
          current.libraryItemId != detail.libraryItemId) {
        return;
      }
      emit(
        VideoDetailState(
          status: VideoDetailLoadStatus.loaded,
          detail: current,
          resumeMs: ms != null && ms > 0 ? ms : null,
        ),
      );
    } catch (_) {
      // Only the plain Watch action is shown.
    }
  }
}
