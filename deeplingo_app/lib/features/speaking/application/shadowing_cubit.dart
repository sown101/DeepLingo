import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../../../core/errors/app_failure.dart';
import '../../video/domain/video_models.dart';
import '../../video/domain/video_repository.dart';
import '../domain/speaking_models.dart';
import '../domain/speaking_repository.dart';
import 'speaking_messages.dart';

enum ShadowingPhase { idle, recording, assessing }

const _unset = Object();

class ShadowingState {
  const ShadowingState({
    this.loading = true,
    this.failure,
    this.video,
    this.segments = const [],
    this.index = 0,
    this.phase = ShadowingPhase.idle,
    this.results = const {},
    this.message,
    this.level = 0,
    this.elapsed = Duration.zero,
    this.lastRecording,
  });

  final bool loading;
  final AppFailure? failure;
  final PlayableVideo? video;
  final List<TranscriptSegmentView> segments;
  final int index;
  final ShadowingPhase phase;
  final Map<String, ShadowingAssessment> results;
  final String? message;
  final double level;
  final Duration elapsed;

  /// WAV bytes of the learner's latest attempt, for local playback only.
  final Uint8List? lastRecording;

  TranscriptSegmentView? get segment =>
      index < segments.length ? segments[index] : null;
  ShadowingAssessment? get result =>
      segment == null ? null : results[segment!.id];

  ShadowingState copyWith({
    bool? loading,
    Object? failure = _unset,
    PlayableVideo? video,
    List<TranscriptSegmentView>? segments,
    int? index,
    ShadowingPhase? phase,
    Map<String, ShadowingAssessment>? results,
    Object? message = _unset,
    double? level,
    Duration? elapsed,
    Object? lastRecording = _unset,
  }) => ShadowingState(
    loading: loading ?? this.loading,
    failure: identical(failure, _unset) ? this.failure : failure as AppFailure?,
    video: video ?? this.video,
    segments: segments ?? this.segments,
    index: index ?? this.index,
    phase: phase ?? this.phase,
    results: results ?? this.results,
    message: identical(message, _unset) ? this.message : message as String?,
    level: level ?? this.level,
    elapsed: elapsed ?? this.elapsed,
    lastRecording: identical(lastRecording, _unset)
        ? this.lastRecording
        : lastRecording as Uint8List?,
  );
}

class ShadowingCubit extends Cubit<ShadowingState> {
  ShadowingCubit({
    required this.videos,
    required this.speaking,
    required this.recorders,
    required this.libraryItemId,
  }) : super(const ShadowingState());

  final VideoRepository videos;
  final SpeakingRepository speaking;
  final SpeechRecorderFactory recorders;
  final String libraryItemId;

  SpeechRecorder? _recorder;
  StreamSubscription<double>? _levels;
  Timer? _ticker;
  int _generation = 0;

  static const _minimumAttempt = Duration(milliseconds: 400);

  /// Loads the sentences; [startSegmentId] starts at the sentence the learner was watching and
  /// [only] limits them to the study part.
  Future<void> load({String? startSegmentId, Set<String>? only}) async {
    emit(const ShadowingState());
    try {
      final results = await Future.wait([
        videos.loadVideo(libraryItemId),
        videos.loadTranscript(libraryItemId),
      ]);
      if (isClosed) return;
      final transcript = results[1] as VideoTranscript;
      final segments = transcript.segments
          .where(
            (segment) =>
                (only == null || only.contains(segment.id)) &&
                segment.endMs - segment.startMs <= 30000,
          )
          .toList(growable: false);
      final start = segments.indexWhere(
        (segment) => segment.id == startSegmentId,
      );
      emit(
        state.copyWith(
          loading: false,
          video: results[0] as PlayableVideo,
          segments: segments,
          index: start < 0 ? 0 : start,
        ),
      );
    } catch (error) {
      if (isClosed) return;
      emit(
        state.copyWith(
          loading: false,
          failure: error is AppFailure ? error : const UnknownFailure(),
        ),
      );
    }
  }

  void select(int index) {
    if (state.phase != ShadowingPhase.idle ||
        index < 0 ||
        index >= state.segments.length) {
      return;
    }
    _generation++;
    emit(state.copyWith(index: index, message: null, lastRecording: null));
  }

  Duration get maxAttempt {
    final segment = state.segment;
    if (segment == null) return Duration.zero;
    final doubled = 2 * (segment.endMs - segment.startMs) + 2000;
    return Duration(milliseconds: doubled.clamp(6000, 55000));
  }

  Future<void> startRecording() async {
    if (isClosed ||
        _recorder != null ||
        state.phase != ShadowingPhase.idle ||
        state.segment == null) {
      return;
    }
    final generation = ++_generation;
    final recorder = recorders();
    _recorder = recorder;
    emit(state.copyWith(message: null, elapsed: Duration.zero, level: 0));
    try {
      await recorder.start();
    } catch (error) {
      if (identical(_recorder, recorder)) {
        _recorder = null;
        await recorder.dispose();
      }
      if (!isClosed && generation == _generation) {
        emit(state.copyWith(message: speakingFailureMessage(error)));
      }
      return;
    }
    if (isClosed || generation != _generation) return;
    _levels = recorder.levels.listen((level) {
      if (!isClosed) emit(state.copyWith(level: level));
    });
    var ticks = 0;
    emit(state.copyWith(phase: ShadowingPhase.recording));
    _ticker = Timer.periodic(const Duration(milliseconds: 100), (_) {
      final elapsed = Duration(milliseconds: ++ticks * 100);
      if (isClosed) return;
      emit(state.copyWith(elapsed: elapsed));
      if (elapsed >= maxAttempt) unawaited(stopRecording());
    });
  }

  Future<void> stopRecording() async {
    final recorder = _recorder;
    final segment = state.segment;
    if (recorder == null || segment == null) return;
    _recorder = null;
    _ticker?.cancel();
    unawaited(_levels?.cancel());
    _levels = null;
    final pcm = await recorder.stop();
    await recorder.dispose();
    if (isClosed) return;
    if (Duration(milliseconds: pcmDurationMs(pcm)) < _minimumAttempt) {
      emit(
        state.copyWith(
          phase: ShadowingPhase.idle,
          level: 0,
          message: 'That was too short. Say the whole sentence, then tap Stop.',
        ),
      );
      return;
    }
    final generation = ++_generation;
    emit(
      state.copyWith(
        phase: ShadowingPhase.assessing,
        level: 0,
        lastRecording: wavFromPcm16(pcm),
      ),
    );
    try {
      final result = await speaking.assessShadowing(
        libraryItemId: libraryItemId,
        segmentId: segment.id,
        pcm16: pcm,
      );
      if (isClosed || generation != _generation) return;
      emit(
        state.copyWith(
          phase: ShadowingPhase.idle,
          results: {...state.results, segment.id: result},
        ),
      );
    } catch (error) {
      if (isClosed || generation != _generation) return;
      emit(
        state.copyWith(
          phase: ShadowingPhase.idle,
          message: speakingFailureMessage(error),
        ),
      );
    }
  }

  /// Releases an unfinished capture without uploading it or clearing earlier results.
  Future<void> cancelRecording() async {
    final recorder = _recorder;
    if (recorder == null) return;
    _recorder = null;
    final generation = ++_generation;
    _ticker?.cancel();
    final levels = _levels;
    _levels = null;
    await levels?.cancel();
    await recorder.dispose();
    if (!isClosed && generation == _generation) {
      emit(
        state.copyWith(
          phase: ShadowingPhase.idle,
          level: 0,
          elapsed: Duration.zero,
        ),
      );
    }
  }

  @override
  Future<void> close() async {
    _generation++;
    _ticker?.cancel();
    unawaited(_levels?.cancel());
    _levels = null;
    final recorder = _recorder;
    _recorder = null;
    await recorder?.dispose();
    return super.close();
  }
}
