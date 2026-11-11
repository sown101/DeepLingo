import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../domain/library_models.dart';
import '../domain/library_repository.dart';

const Duration defaultLibraryPollInterval = Duration(seconds: 4);
const Object _unset = Object();

enum LibraryLoadStatus { initial, loading, loaded, failure }

class LibraryState {
  const LibraryState({
    this.status = LibraryLoadStatus.initial,
    this.items = const [],
    this.isRefreshing = false,
    this.isImporting = false,
    this.retryingItemIds = const {},
    this.failure,
    this.actionFailure,
  });

  final LibraryLoadStatus status;
  final List<LibraryVideoSummary> items;
  final bool isRefreshing;
  final bool isImporting;
  final Set<String> retryingItemIds;
  final AppFailure? failure;
  final AppFailure? actionFailure;

  LibraryState copyWith({
    LibraryLoadStatus? status,
    List<LibraryVideoSummary>? items,
    bool? isRefreshing,
    bool? isImporting,
    Set<String>? retryingItemIds,
    Object? failure = _unset,
    Object? actionFailure = _unset,
  }) => LibraryState(
    status: status ?? this.status,
    items: items ?? this.items,
    isRefreshing: isRefreshing ?? this.isRefreshing,
    isImporting: isImporting ?? this.isImporting,
    retryingItemIds: retryingItemIds ?? this.retryingItemIds,
    failure: identical(failure, _unset) ? this.failure : failure as AppFailure?,
    actionFailure: identical(actionFailure, _unset)
        ? this.actionFailure
        : actionFailure as AppFailure?,
  );
}

sealed class LibraryEvent {
  const LibraryEvent();
}

final class LibraryStarted extends LibraryEvent {
  const LibraryStarted();
}

final class LibraryRefreshed extends LibraryEvent {
  const LibraryRefreshed();
}

final class LibraryVideoImportRequested extends LibraryEvent {
  const LibraryVideoImportRequested(this.url);

  final String url;
}

final class LibraryVideoRetryRequested extends LibraryEvent {
  const LibraryVideoRetryRequested(
    this.libraryItemId, {
    this.preparation = false,
  });

  final String libraryItemId;
  final bool preparation;
}

final class LibraryPollRequested extends LibraryEvent {
  const LibraryPollRequested();
}

final class LibraryActionFailureDismissed extends LibraryEvent {
  const LibraryActionFailureDismissed();
}

class LibraryBloc extends Bloc<LibraryEvent, LibraryState> {
  LibraryBloc({
    required this.repository,
    this.pollInterval = defaultLibraryPollInterval,
  }) : super(const LibraryState()) {
    on<LibraryStarted>(_onStarted);
    on<LibraryRefreshed>(_onRefreshed);
    on<LibraryVideoImportRequested>(_onImport);
    on<LibraryVideoRetryRequested>(_onRetry);
    on<LibraryPollRequested>(_onPoll);
    on<LibraryActionFailureDismissed>(
      (_, emit) => emit(state.copyWith(actionFailure: null)),
    );
  }

  final LibraryRepository repository;
  final Duration pollInterval;
  Timer? _pollTimer;

  Future<void> _onStarted(
    LibraryStarted event,
    Emitter<LibraryState> emit,
  ) async {
    _pollTimer?.cancel();
    final cached = repository.cachedLibrary;
    if (cached != null) {
      // Show the last known Library at once, then revalidate it.
      emit(
        state.copyWith(
          status: LibraryLoadStatus.loaded,
          items: _deduplicate(cached),
          failure: null,
        ),
      );
      await _load(emit, refreshing: true);
      return;
    }
    emit(state.copyWith(status: LibraryLoadStatus.loading, failure: null));
    await _load(emit, refreshing: false);
  }

  Future<void> _onRefreshed(
    LibraryRefreshed event,
    Emitter<LibraryState> emit,
  ) async {
    _pollTimer?.cancel();
    emit(state.copyWith(isRefreshing: true, actionFailure: null));
    await _load(emit, refreshing: true);
  }

  Future<void> _load(
    Emitter<LibraryState> emit, {
    required bool refreshing,
  }) async {
    try {
      final items = _deduplicate(await repository.loadLibrary());
      if (isClosed) return;
      emit(
        state.copyWith(
          status: LibraryLoadStatus.loaded,
          items: items,
          isRefreshing: false,
          failure: null,
          actionFailure: null,
        ),
      );
      _schedulePoll(items);
    } on AppFailure catch (failure) {
      if (isClosed) return;
      emit(
        state.copyWith(
          status: refreshing && state.items.isNotEmpty
              ? LibraryLoadStatus.loaded
              : LibraryLoadStatus.failure,
          isRefreshing: false,
          failure: refreshing && state.items.isNotEmpty ? null : failure,
          actionFailure: refreshing && state.items.isNotEmpty ? failure : null,
        ),
      );
      _schedulePoll(state.items);
    } catch (_) {
      if (isClosed) return;
      const failure = UnknownFailure();
      emit(
        state.copyWith(
          status: refreshing && state.items.isNotEmpty
              ? LibraryLoadStatus.loaded
              : LibraryLoadStatus.failure,
          isRefreshing: false,
          failure: refreshing && state.items.isNotEmpty ? null : failure,
          actionFailure: refreshing && state.items.isNotEmpty ? failure : null,
        ),
      );
      _schedulePoll(state.items);
    }
  }

  Future<void> _onImport(
    LibraryVideoImportRequested event,
    Emitter<LibraryState> emit,
  ) async {
    if (state.isImporting) return;
    _pollTimer?.cancel();
    emit(state.copyWith(isImporting: true, actionFailure: null));
    try {
      final result = await repository.importYouTubeVideo(event.url.trim());
      if (isClosed) return;
      final items = _upsert(state.items, result.item);
      emit(
        state.copyWith(
          status: LibraryLoadStatus.loaded,
          items: items,
          isImporting: false,
          failure: null,
        ),
      );
      _schedulePoll(items);
    } on AppFailure catch (failure) {
      if (isClosed) return;
      emit(state.copyWith(isImporting: false, actionFailure: failure));
      _schedulePoll(state.items);
    } catch (_) {
      if (isClosed) return;
      emit(
        state.copyWith(
          isImporting: false,
          actionFailure: const UnknownFailure(),
        ),
      );
      _schedulePoll(state.items);
    }
  }

  Future<void> _onRetry(
    LibraryVideoRetryRequested event,
    Emitter<LibraryState> emit,
  ) async {
    if (state.retryingItemIds.contains(event.libraryItemId)) return;
    _pollTimer?.cancel();
    final learning = repository;
    if (event.preparation && learning is! LibraryLearningRepository) return;
    emit(
      state.copyWith(
        retryingItemIds: {...state.retryingItemIds, event.libraryItemId},
        actionFailure: null,
      ),
    );
    try {
      final result = event.preparation
          ? await (learning as LibraryLearningRepository)
                .retryLearningPreparation(event.libraryItemId)
          : await repository.retryVideoProcessing(event.libraryItemId);
      if (isClosed) return;
      final items = _upsert(state.items, result.item);
      emit(
        state.copyWith(
          items: items,
          retryingItemIds: {...state.retryingItemIds}
            ..remove(event.libraryItemId),
        ),
      );
      _schedulePoll(items);
    } on AppFailure catch (failure) {
      if (isClosed) return;
      emit(
        state.copyWith(
          retryingItemIds: {...state.retryingItemIds}
            ..remove(event.libraryItemId),
          actionFailure: failure,
        ),
      );
      _schedulePoll(state.items);
    } catch (_) {
      if (isClosed) return;
      emit(
        state.copyWith(
          retryingItemIds: {...state.retryingItemIds}
            ..remove(event.libraryItemId),
          actionFailure: const UnknownFailure(),
        ),
      );
      _schedulePoll(state.items);
    }
  }

  Future<void> _onPoll(
    LibraryPollRequested event,
    Emitter<LibraryState> emit,
  ) async {
    _pollTimer?.cancel();
    _pollTimer = null;
    final active = state.items.where(_needsPoll).toList(growable: false);
    if (active.isEmpty) return;

    var items = state.items;
    AppFailure? pollFailure;
    for (final item in active) {
      try {
        final detail = await repository.loadVideoDetail(item.libraryItemId);
        items = _upsert(items, detail);
      } on AppFailure catch (failure) {
        pollFailure = failure;
      } catch (_) {
        pollFailure = const UnknownFailure();
      }
      if (isClosed) return;
    }
    emit(state.copyWith(items: items, actionFailure: pollFailure));
    _schedulePoll(items);
  }

  void _schedulePoll(List<LibraryVideoSummary> items) {
    _pollTimer?.cancel();
    _pollTimer = null;
    if (isClosed || !items.any(_needsPoll)) {
      return;
    }
    _pollTimer = Timer(pollInterval, () {
      if (!isClosed) add(const LibraryPollRequested());
    });
  }

  @override
  Future<void> close() async {
    _pollTimer?.cancel();
    _pollTimer = null;
    await super.close();
  }
}

bool _needsPoll(LibraryVideoSummary item) =>
    item.processingStatus.isProcessing ||
    item.learningStatus == LearningPreparationStatus.processing;

List<LibraryVideoSummary> _deduplicate(List<LibraryVideoSummary> items) {
  final seen = <String>{};
  return items
      .where((item) => seen.add(item.libraryItemId))
      .toList(growable: false);
}

List<LibraryVideoSummary> _upsert(
  List<LibraryVideoSummary> current,
  LibraryVideoSummary item,
) {
  final items = [...current];
  final index = items.indexWhere(
    (existing) => existing.libraryItemId == item.libraryItemId,
  );
  if (index == -1) {
    items.insert(0, item);
  } else {
    items[index] = item;
  }
  return List.unmodifiable(items);
}
