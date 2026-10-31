import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../../../core/errors/app_failure.dart';
import '../../speaking/application/speaking_messages.dart';
import '../domain/companion_models.dart';
import '../domain/companion_repository.dart';

enum CompanionPhase {
  ready,
  starting,
  idle,
  recording,
  thinking,
  finished,
  failed,
}

/// Plays a companion reply; failures must never block the text conversation.
abstract interface class CompanionReplyPlayer {
  Future<void> play(CompanionAudio audio);
  Future<void> stop();
  Future<void> dispose();
}

const _unset = Object();

class CompanionState {
  const CompanionState({
    this.phase = CompanionPhase.starting,
    this.turns = const [],
    this.hintLevel = 0,
    this.supportShown = const {},
    this.message,
    this.secondsLeft = 15,
  });

  final CompanionPhase phase;
  final List<CompanionTurn> turns;
  final int hintLevel;
  final Set<int> supportShown;
  final String? message;
  final int secondsLeft;

  CompanionTurn? get latest => turns.isEmpty ? null : turns.last;

  CompanionState copyWith({
    CompanionPhase? phase,
    List<CompanionTurn>? turns,
    int? hintLevel,
    Set<int>? supportShown,
    Object? message = _unset,
    int? secondsLeft,
  }) => CompanionState(
    phase: phase ?? this.phase,
    turns: turns ?? this.turns,
    hintLevel: hintLevel ?? this.hintLevel,
    supportShown: supportShown ?? this.supportShown,
    message: identical(message, _unset) ? this.message : message as String?,
    secondsLeft: secondsLeft ?? this.secondsLeft,
  );
}

class CompanionCubit extends Cubit<CompanionState> {
  CompanionCubit({
    required this.repository,
    required this.recorders,
    required this.player,
    required this.entry,
    this.libraryItemId,
    bool waitForLearner = false,
  }) : super(
         CompanionState(
           phase: waitForLearner
               ? CompanionPhase.ready
               : CompanionPhase.starting,
         ),
       );

  final CompanionRepository repository;
  final SpeechRecorderFactory recorders;
  final CompanionReplyPlayer player;
  final CompanionEntry entry;
  final String? libraryItemId;

  static const maxUtterance = Duration(seconds: 15);
  static const minUtteranceBytes = speechSampleRate * 2 * 400 ~/ 1000;

  SpeechRecorder? _recorder;
  Timer? _timer;
  int _generation = 0;

  Future<void> start() async {
    _finishOpenSession();
    final generation = ++_generation;
    emit(const CompanionState());
    try {
      final turn = await repository.start(entry, libraryItemId: libraryItemId);
      if (isClosed || generation != _generation) return;
      _accept(turn);
    } catch (error) {
      if (isClosed || generation != _generation) return;
      emit(
        state.copyWith(
          phase: CompanionPhase.failed,
          message: companionFailureMessage(error),
        ),
      );
    }
  }

  Future<void> startRecording() async {
    if (state.phase != CompanionPhase.idle || _recorder != null) return;
    unawaited(player.stop());
    final generation = _generation;
    final recorder = recorders();
    try {
      await recorder.start();
    } catch (error) {
      await recorder.dispose();
      if (!isClosed) {
        emit(state.copyWith(message: companionFailureMessage(error)));
      }
      return;
    }
    if (isClosed || generation != _generation) {
      await recorder.dispose();
      return;
    }
    _recorder = recorder;
    emit(
      state.copyWith(
        phase: CompanionPhase.recording,
        message: null,
        secondsLeft: maxUtterance.inSeconds,
      ),
    );
    var left = maxUtterance.inSeconds;
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      left -= 1;
      if (left <= 0) {
        unawaited(stopRecording());
      } else if (!isClosed) {
        emit(state.copyWith(secondsLeft: left));
      }
    });
  }

  Future<void> stopRecording() async {
    final recorder = _recorder;
    if (recorder == null) return;
    _recorder = null;
    _timer?.cancel();
    _timer = null;
    final pcm = await recorder.stop();
    await recorder.dispose();
    final ticket = state.latest?.sessionTicket;
    if (isClosed) return;
    if (ticket == null || pcm.length < minUtteranceBytes) {
      emit(
        state.copyWith(
          phase: CompanionPhase.idle,
          message: ticket == null
              ? null
              : 'That was very short. Hold on a little longer while you speak.',
        ),
      );
      return;
    }
    final generation = _generation;
    emit(state.copyWith(phase: CompanionPhase.thinking, message: null));
    try {
      final turn = await repository.turn(ticket, pcm);
      if (isClosed || generation != _generation) return;
      _accept(turn);
    } catch (error) {
      if (isClosed || generation != _generation) return;
      // The same ticket stays valid after a failed turn, so the learner can retry.
      final ended = speakingFailureCode(error) == 'companion_session_invalid';
      emit(
        state.copyWith(
          phase: ended ? CompanionPhase.finished : CompanionPhase.idle,
          message: companionFailureMessage(error),
        ),
      );
    }
  }

  /// Best effort: ends the server conversation and adds its follow-ups to today's
  /// plan. Only after the learner actually spoke.
  void _finishOpenSession() {
    final ticket = state.latest?.sessionTicket;
    final spoke = state.turns.any((turn) => turn.learnerTranscript != null);
    if (ticket != null && spoke) {
      unawaited(repository.finish(ticket).catchError((_) {}));
    }
  }

  void nextHint() {
    final latest = state.latest;
    if (latest == null || state.hintLevel >= 4) return;
    emit(state.copyWith(hintLevel: state.hintLevel + 1));
  }

  void toggleSupport(int index) {
    final shown = {...state.supportShown};
    if (!shown.remove(index)) shown.add(index);
    emit(state.copyWith(supportShown: shown));
  }

  Future<void> replay(int index) async {
    final audio = state.turns[index].audio;
    if (audio == null) return;
    try {
      await player.play(audio);
    } catch (_) {
      /* Audio is a convenience; the text is already shown. */
    }
  }

  void _accept(CompanionTurn turn) {
    emit(
      state.copyWith(
        phase: turn.finished ? CompanionPhase.finished : CompanionPhase.idle,
        turns: [...state.turns, turn],
        hintLevel: 0,
        message: null,
      ),
    );
    final audio = turn.audio;
    if (audio != null) {
      unawaited(player.play(audio).catchError((_) {}));
    }
  }

  @override
  Future<void> close() async {
    _finishOpenSession();
    _generation += 1;
    _timer?.cancel();
    await _recorder?.dispose();
    await player.dispose();
    return super.close();
  }
}

/// English keys of the web's catalog, translated where they are shown.
String companionFailureMessage(Object error) {
  if (error is MicrophoneException) return speakingFailureMessage(error);
  return switch (speakingFailureCode(error)) {
    'no_speech_detected' =>
      'We could not hear you. Check your microphone and try again.',
    'companion_no_items' =>
      'Watch and prepare a video first, then come back to talk about it.',
    'companion_video_not_ready' =>
      'This video is not ready for conversation yet.',
    'companion_session_invalid' =>
      'This conversation has ended. Start a new one.',
    'language_profile_required' => 'Choose your learning language first.',
    'speaking_rate_limited' =>
      "You're talking fast! Wait a few seconds and try again.",
    'companion_turn_unavailable' =>
      'The companion could not answer. Please say it again.',
    _ when error is NetworkFailure =>
      'Connection problem. Check your network and retry.',
    _ => 'The companion is temporarily unavailable. Please try again.',
  };
}
