import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/ids/uuid.dart';
import '../../speaking/application/speaking_messages.dart';
import '../domain/session_summary.dart';
import '../domain/video_models.dart';
import '../domain/video_repository.dart';
import '../domain/workspace.dart';
import '../domain/video_parts.dart';

/// The workspace read: still loading, failed (retried in the background) or succeeded.
enum WorkspaceRead { pending, failed, loaded }

const _unset = Object();

class WatchWorkspaceState {
  const WatchWorkspaceState({
    this.parts,
    this.read = WorkspaceRead.pending,
    this.workspace,
    this.resumedAt,
    this.offeredAt,
    this.picking = false,
    this.pickedFirstId,
    this.regionSaving = false,
    this.regionError,
    this.summary,
    this.finishing = false,
    this.finishError,
  });

  final VideoParts? parts;
  final WorkspaceRead read;
  final VideoWorkspace? workspace;

  /// "Continuing from": the player was moved to the saved position.
  final int? resumedAt;

  /// "You were at": the learner had already started, so the saved position is only offered.
  final int? offeredAt;

  /// The learner is choosing the first and last sentence of the study part.
  final bool picking;
  final String? pickedFirstId;
  final bool regionSaving;

  /// An English key of the web's catalog, translated where it is shown.
  final String? regionError;

  /// The end-of-session summary, once the learner pressed Finish.
  final SessionSummary? summary;
  final bool finishing;
  final String? finishError;

  StudyRegion? get region => workspace?.region;

  WatchWorkspaceState copyWith({
    VideoParts? parts,
    WorkspaceRead? read,
    VideoWorkspace? workspace,
    Object? resumedAt = _unset,
    Object? offeredAt = _unset,
    bool? picking,
    Object? pickedFirstId = _unset,
    bool? regionSaving,
    Object? regionError = _unset,
    Object? summary = _unset,
    bool? finishing,
    Object? finishError = _unset,
  }) => WatchWorkspaceState(
    parts: parts ?? this.parts,
    read: read ?? this.read,
    workspace: workspace ?? this.workspace,
    resumedAt: identical(resumedAt, _unset)
        ? this.resumedAt
        : resumedAt as int?,
    offeredAt: identical(offeredAt, _unset)
        ? this.offeredAt
        : offeredAt as int?,
    picking: picking ?? this.picking,
    pickedFirstId: identical(pickedFirstId, _unset)
        ? this.pickedFirstId
        : pickedFirstId as String?,
    regionSaving: regionSaving ?? this.regionSaving,
    regionError: identical(regionError, _unset)
        ? this.regionError
        : regionError as String?,
    summary: identical(summary, _unset)
        ? this.summary
        : summary as SessionSummary?,
    finishing: finishing ?? this.finishing,
    finishError: identical(finishError, _unset)
        ? this.finishError
        : finishError as String?,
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
  Future<VideoParts>? _partsRead;

  int get _effective => _heldMs ?? _positionMs;

  Future<void> load() async {
    _reloadTimer?.cancel();
    final generation = ++_generation;
    try {
      final workspace = await repository.loadWorkspace(libraryItemId);
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(read: WorkspaceRead.loaded, workspace: workspace));
      _decideIfPossible();
      if (repository case final VideoPartsRepository source) {
        unawaited(_loadParts(source, generation));
      }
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

  Future<void> _loadParts(VideoPartsRepository source, int generation) async {
    try {
      final parts = await (_partsRead ??= source.loadParts(libraryItemId));
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(parts: parts));
      if (state.region == null && !state.picking && !state.regionSaving) {
        final part = parts
            .at(contextMs ?? state.workspace?.positionMs ?? _effective)
            .range;
        await saveRegion(part.startSegmentId, part.endSegmentId);
      }
    } catch (_) {
      _partsRead = null;
      // Watching and manual selection remain available when this optional read fails.
    }
  }

  Future<bool> selectPart(VideoPart part, {bool seekOnSuccess = true}) async {
    if (!await saveRegion(part.range.startSegmentId, part.range.endSegmentId)) {
      return false;
    }
    if (seekOnSuccess) seek(part.range.startMs);
    return true;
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

  void startPicking() => emit(
    state.copyWith(picking: true, pickedFirstId: null, regionError: null),
  );

  void cancelPicking() => emit(
    state.copyWith(picking: false, pickedFirstId: null, regionError: null),
  );

  /// A tap on a sentence while choosing: the first one, then the last (either order).
  Future<StudyRegion?> pickSegment(
    TranscriptSegmentView segment,
    List<TranscriptSegmentView> all,
  ) async {
    if (!state.picking || state.regionSaving) return null;
    final firstId = state.pickedFirstId;
    if (firstId == null) {
      emit(state.copyWith(pickedFirstId: segment.id));
      return null;
    }
    final a = all.indexWhere((s) => s.id == firstId);
    final b = all.indexWhere((s) => s.id == segment.id);
    if (a < 0 || b < 0) {
      emit(state.copyWith(pickedFirstId: null));
      return null;
    }
    final start = all[a <= b ? a : b];
    final end = all[a <= b ? b : a];
    if (await saveRegion(start.id, end.id)) {
      emit(state.copyWith(picking: false, pickedFirstId: null));
      return state.region;
    } else {
      emit(state.copyWith(pickedFirstId: null));
    }
    return null;
  }

  /// Asking again for the same part re-admits a failed, retryable preparation on the server.
  Future<void> retryPreparation() async {
    final region = state.region;
    if (region == null || state.regionSaving) return;
    await saveRegion(region.startSegmentId, region.endSegmentId);
  }

  // One id per Finish until it succeeds, so a retry is stored once.
  String? _finishId;

  /// The learner finished: the server summarizes the session from its own log.
  Future<void> finish() async {
    if (state.finishing) return;
    emit(state.copyWith(finishing: true, finishError: null));
    final id = _finishId ??= newUuid();
    try {
      final summary = await repository.summarizeSession(libraryItemId, id);
      if (isClosed) return;
      _finishId = null;
      emit(state.copyWith(finishing: false, summary: summary));
    } catch (error) {
      if (isClosed) return;
      emit(
        state.copyWith(
          finishing: false,
          finishError: speakingFailureCode(error) == 'no_study_part'
              ? 'Choose a part of the video first.'
              : 'We could not make your summary. Please try again.',
        ),
      );
    }
  }

  void closeSummary() => emit(state.copyWith(summary: null));

  /// Study the part the summary points to next, and go to its start.
  Future<void> studyNext(SummaryPart part) async {
    if (state.regionSaving) return;
    final next = state.parts?.after(state.region?.endSegmentId ?? '');
    if (next != null) part = next.range;
    if (await saveRegion(part.startSegmentId, part.endSegmentId)) {
      emit(state.copyWith(summary: null));
      seek(part.startMs);
    }
  }

  /// Saves the study part; false (with [WatchWorkspaceState.regionError]) when the server refused it.
  Future<bool> saveRegion(String startSegmentId, String endSegmentId) async {
    if (state.regionSaving) return false;
    emit(state.copyWith(regionSaving: true, regionError: null));
    try {
      final view = await repository.saveStudyRegion(
        libraryItemId,
        startSegmentId,
        endSegmentId,
      );
      if (isClosed) return false;
      emit(state.copyWith(regionSaving: false));
      applyWorkspace(view);
      return true;
    } catch (error) {
      if (isClosed) return false;
      emit(
        state.copyWith(
          regionSaving: false,
          regionError: switch (speakingFailureCode(error)) {
            'region_invalid' => 'That part is too long. Choose up to 40 sentences (about 5 minutes).',
            'region_unavailable' => 'The transcript has changed. Reload the page and choose the part again.',
            _ => 'We could not save your part. Please try again.',
          },
        ),
      );
      return false;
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
