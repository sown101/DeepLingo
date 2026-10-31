import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../domain/video_repository.dart';
import '../domain/workspace.dart';

/// The workspace read: still loading, failed (retried in the background) or succeeded.
enum WorkspaceRead { pending, failed, loaded }

const _unset = Object();

class WatchWorkspaceState {
  const WatchWorkspaceState({
    this.read = WorkspaceRead.pending,
    this.workspace,
    this.resumedAt,
    this.offeredAt,
  });

  final WorkspaceRead read;
  final VideoWorkspace? workspace;

  /// "Continuing from": the player was moved to the saved position.
  final int? resumedAt;

  /// "You were at": the learner had already started, so the saved position is only offered.
  final int? offeredAt;

  StudyRegion? get region => workspace?.region;

  WatchWorkspaceState copyWith({
    WorkspaceRead? read,
    VideoWorkspace? workspace,
    Object? resumedAt = _unset,
    Object? offeredAt = _unset,
  }) => WatchWorkspaceState(
    read: read ?? this.read,
    workspace: workspace ?? this.workspace,
    resumedAt: identical(resumedAt, _unset)
        ? this.resumedAt
        : resumedAt as int?,
    offeredAt: identical(offeredAt, _unset)
        ? this.offeredAt
        : offeredAt as int?,
  );
}

/// Keeps the saved watch position of one Library video.
///
/// Nothing is saved until a successful server read has decided the resume point, so a
/// failed read can never overwrite the saved position. When the read succeeds before the
/// learner has started watching, the player resumes there. When it succeeds later, the
/// player is not moved: the learner is offered the saved point and saving starts once they
/// choose. The position is saved at most every [saveEvery] while it changes, and at once on
/// pause, in the background and when the screen closes.
class WatchWorkspaceCubit extends Cubit<WatchWorkspaceState> {
  WatchWorkspaceCubit({
    required this.repository,
    required this.libraryItemId,
    required this.seek,
    this.contextMs,
    this.saveEvery = const Duration(seconds: 10),
    this.retryEvery = const Duration(seconds: 30),
    this.pollEvery = const Duration(seconds: 5),
  }) : super(const WatchWorkspaceState());

  final VideoRepository repository;
  final String libraryItemId;

  /// Moves the watched position (the screen decides whether that is the player or a held tool position).
  final void Function(int ms) seek;

  /// "See in context" from Quick review: open the video at this sentence instead of the saved position.
  final int? contextMs;
  static const _minChangeMs = 1000;
  final Duration saveEvery, retryEvery, pollEvery;

  bool _decided = false;
  bool _started = false;
  bool _ready = false;
  bool _playing = false;
  int _positionMs = 0;
  int? _heldMs;
  int? _lastSaved;
  Timer? _saveTimer;
  Timer? _reloadTimer;
  int _generation = 0;

  int get _effective => _heldMs ?? _positionMs;

  Future<void> load() async {
    _reloadTimer?.cancel();
    final generation = ++_generation;
    try {
      final workspace = await repository.loadWorkspace(libraryItemId);
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(read: WorkspaceRead.loaded, workspace: workspace));
      _decideIfPossible();
      if (workspace.region?.preparation?.inProgress == true) {
        _reloadLater(pollEvery);
      }
    } catch (_) {
      if (isClosed || generation != _generation) return;
      if (state.workspace == null) {
        emit(state.copyWith(read: WorkspaceRead.failed));
      }
      _reloadLater(retryEvery);
    }
  }

  void _reloadLater(Duration after) {
    _reloadTimer?.cancel();
    _reloadTimer = Timer(after, () {
      if (!isClosed) unawaited(load());
    });
  }

  /// The player's own state, from the screen. [ready] is true once the video itself is loaded.
  void playback({
    required int positionMs,
    required bool playing,
    required bool ready,
  }) {
    // A late event after the screen closed must not start another save timer.
    if (isClosed) return;
    final wasPlaying = _playing;
    _positionMs = positionMs;
    _playing = playing;
    _ready = ready;
    if (playing || positionMs > 0) _started = true;
    _decideIfPossible();
    if (wasPlaying && !playing) unawaited(flush());
    if (_decided && _saveTimer == null) {
      _saveTimer = Timer(saveEvery, () {
        _saveTimer = null;
        unawaited(flush());
      });
    }
  }

  /// While a practice tool drives the player, the position to keep (where it returns).
  void hold(int? ms) => _heldMs = ms;

  void _decideIfPossible() {
    if (_decided || state.offeredAt != null) return;
    final workspace = state.workspace;
    if (state.read != WorkspaceRead.loaded || workspace == null || !_ready) {
      return;
    }
    final saved = contextMs ?? workspace.positionMs;
    final resumable = saved != null && saved > 0 ? saved : null;
    if (resumable == null) {
      _decide(saved);
    } else if (!_started) {
      _decide(resumable);
      seek(resumable);
      emit(state.copyWith(resumedAt: resumable));
    } else if ((_effective - resumable).abs() < _minChangeMs) {
      _decide(resumable);
    } else {
      emit(state.copyWith(offeredAt: resumable));
    }
  }

  void _decide(int? saved) {
    _decided = true;
    _lastSaved = saved;
  }

  void acceptOffer() {
    final offered = state.offeredAt;
    if (offered == null) return;
    _decide(offered);
    emit(state.copyWith(offeredAt: null));
    seek(offered);
  }

  void declineOffer() {
    final offered = state.offeredAt;
    if (offered == null) return;
    _decide(offered);
    emit(state.copyWith(offeredAt: null));
    unawaited(flush());
  }

  /// "Start over" after a resume.
  void startOver() {
    emit(state.copyWith(resumedAt: null));
    seek(0);
  }

  void clearResumed() => emit(state.copyWith(resumedAt: null));

  /// Replaces the workspace with a fresher answer (after the part was saved).
  void applyWorkspace(VideoWorkspace workspace) {
    if (isClosed) return;
    emit(state.copyWith(read: WorkspaceRead.loaded, workspace: workspace));
    if (workspace.region?.preparation?.inProgress == true) {
      _reloadLater(pollEvery);
    }
  }

  Future<void> flush() async {
    _saveTimer?.cancel();
    _saveTimer = null;
    if (!_decided) return;
    final ms = _effective;
    final last = _lastSaved;
    if (last == null ? ms == 0 : (ms - last).abs() < _minChangeMs) return;
    _lastSaved = ms;
    try {
      await repository.saveWatchPosition(libraryItemId, ms);
    } catch (_) {
      // Not saved: let the next change try again. A position is never learning state.
      if (_lastSaved == ms) _lastSaved = last;
    }
  }

  @override
  Future<void> close() async {
    _generation++;
    _reloadTimer?.cancel();
    unawaited(flush());
    _saveTimer?.cancel();
    return super.close();
  }
}
