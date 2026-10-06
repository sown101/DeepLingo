import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../domain/speaking_models.dart';
import '../domain/speaking_repository.dart';
import 'speaking_messages.dart';

enum JamPhase { pick, starting, ready, countdown, live, finishing, report }

const _unset = Object();

class JamState {
  const JamState({
    this.phase = JamPhase.pick,
    this.topics = const [],
    this.topicsFailed = false,
    this.session,
    this.report,
    this.message,
    this.countdown = 3,
    this.secondsLeft = 60,
    this.level = 0,
    this.liveTexts = const {},
    this.usedHintIds = const {},
    this.popupHintIds = const [],
    this.shownHintIds = const {},
    this.liveErrors = 0,
  });

  final JamPhase phase;
  final List<JamTopic> topics;
  final bool topicsFailed;
  final JamSession? session;
  final JamReport? report;
  final String? message;
  final int countdown;
  final int secondsLeft;
  final double level;
  final Map<int, String> liveTexts;
  final Set<String> usedHintIds;
  final List<String> popupHintIds;
  final Set<String> shownHintIds;
  final int liveErrors;

  String get liveTranscript {
    final keys = liveTexts.keys.toList()..sort();
    return keys.map((key) => liveTexts[key]!).join(' ').trim();
  }

  JamState copyWith({
    JamPhase? phase,
    List<JamTopic>? topics,
    bool? topicsFailed,
    Object? session = _unset,
    Object? report = _unset,
    Object? message = _unset,
    int? countdown,
    int? secondsLeft,
    double? level,
    Map<int, String>? liveTexts,
    Set<String>? usedHintIds,
    List<String>? popupHintIds,
    Set<String>? shownHintIds,
    int? liveErrors,
  }) => JamState(
    phase: phase ?? this.phase,
    topics: topics ?? this.topics,
    topicsFailed: topicsFailed ?? this.topicsFailed,
    session: identical(session, _unset) ? this.session : session as JamSession?,
    report: identical(report, _unset) ? this.report : report as JamReport?,
    message: identical(message, _unset) ? this.message : message as String?,
    countdown: countdown ?? this.countdown,
    secondsLeft: secondsLeft ?? this.secondsLeft,
    level: level ?? this.level,
    liveTexts: liveTexts ?? this.liveTexts,
    usedHintIds: usedHintIds ?? this.usedHintIds,
    popupHintIds: popupHintIds ?? this.popupHintIds,
    shownHintIds: shownHintIds ?? this.shownHintIds,
    liveErrors: liveErrors ?? this.liveErrors,
  );
}

class JamCubit extends Cubit<JamState> {
  JamCubit({required this.repository, required this.recorders})
    : super(const JamState());

  final SpeakingRepository repository;
  final SpeechRecorderFactory recorders;

  SpeechRecorder? _recorder;
  StreamSubscription<double>? _levels;
  final List<Timer> _timers = [];
  int _generation = 0;
  int _sequence = 0;

  static const popupDuration = Duration(seconds: 7);

  Future<void> loadTopics() async {
    try {
      final topics = await repository.loadJamTopics();
      if (!isClosed) emit(state.copyWith(topics: topics, topicsFailed: false));
    } catch (_) {
      if (!isClosed) emit(state.copyWith(topicsFailed: true));
    }
  }

  Future<void> start({String? topicId}) async {
    final generation = ++_generation;
    emit(state.copyWith(phase: JamPhase.starting, message: null));
    try {
      final session = await repository.startJam(topicId: topicId);
      if (isClosed || generation != _generation) return;
      emit(
        state.copyWith(
          phase: JamPhase.ready,
          session: session,
          report: null,
          secondsLeft: session.durationSeconds,
        ),
      );
    } catch (error) {
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(phase: JamPhase.pick, message: speakingFailureMessage(error)));
    }
  }

  Future<void> begin() async {
    final session = state.session;
    if (session == null || state.phase != JamPhase.ready) return;
    final recorder = recorders();
    final allowed = await recorder.ensurePermission();
    // The cubit may have closed, or another begin() won, during the prompt.
    if (isClosed || _recorder != null || state.phase != JamPhase.ready) {
      await recorder.dispose();
      return;
    }
    if (!allowed) {
      await recorder.dispose();
      if (!isClosed) {
        emit(
          state.copyWith(
            message: speakingFailureMessage(
              const MicrophoneException(MicrophoneFailure.denied),
            ),
          ),
        );
      }
      return;
    }
    _recorder = recorder;
    _sequence = 0;
    final generation = ++_generation;
    emit(
      state.copyWith(
        phase: JamPhase.countdown,
        countdown: 3,
        message: null,
        liveTexts: const {},
        usedHintIds: const {},
        popupHintIds: const [],
        shownHintIds: const {},
        liveErrors: 0,
      ),
    );
    var remaining = 3;
    _timers.add(
      Timer.periodic(const Duration(seconds: 1), (timer) {
        if (isClosed || generation != _generation) return timer.cancel();
        remaining--;
        emit(state.copyWith(countdown: remaining));
        if (remaining <= 0) {
          timer.cancel();
          unawaited(_goLive(generation));
        }
      }),
    );
  }

  Future<void> _goLive(int generation) async {
    final session = state.session;
    final recorder = _recorder;
    if (session == null || recorder == null) return;
    try {
      await recorder.start();
    } catch (error) {
      _recorder = null;
      await recorder.dispose();
      if (!isClosed) {
        emit(state.copyWith(phase: JamPhase.ready, message: speakingFailureMessage(error)));
      }
      return;
    }
    if (isClosed || generation != _generation) return;
    _levels = recorder.levels.listen((level) {
      if (!isClosed) emit(state.copyWith(level: level));
    });
    var ticks = 0;
    emit(state.copyWith(phase: JamPhase.live, secondsLeft: session.durationSeconds));
    _timers.add(
      Timer.periodic(const Duration(milliseconds: 250), (timer) {
        if (isClosed || generation != _generation) return timer.cancel();
        final left = session.durationSeconds - (++ticks * 250) ~/ 1000;
        if (left != state.secondsLeft) {
          emit(state.copyWith(secondsLeft: left < 0 ? 0 : left));
        }
        if (left <= 0) unawaited(finish());
      }),
    );
    _timers.add(
      Timer.periodic(
        Duration(seconds: session.chunkSeconds),
        (_) => unawaited(_sendChunk(generation)),
      ),
    );
  }

  Future<void> _sendChunk(int generation) async {
    final session = state.session;
    final recorder = _recorder;
    if (session == null || recorder == null) return;
    final pcm = recorder.takeChunk();
    if (pcmDurationMs(pcm) < 300) return;
    final sequence = _sequence++;
    try {
      final result = await repository.sendJamChunk(session, sequence, pcm);
      if (isClosed || generation != _generation) return;
      final used = {...state.usedHintIds, ...result.usedHintIds};
      final fresh = result.suggestedHintIds
          .where((id) => !used.contains(id) && !state.shownHintIds.contains(id))
          .toList();
      final popups = [
        ...state.popupHintIds.where((id) => !used.contains(id)),
        ...fresh,
      ];
      emit(
        state.copyWith(
          liveTexts: {...state.liveTexts, sequence: result.text},
          usedHintIds: used,
          popupHintIds: popups.length > 2 ? popups.sublist(popups.length - 2) : popups,
          shownHintIds: {...state.shownHintIds, ...fresh},
        ),
      );
      for (final id in fresh) {
        _timers.add(
          Timer(popupDuration, () {
            if (isClosed) return;
            emit(
              state.copyWith(
                popupHintIds: state.popupHintIds.where((popup) => popup != id).toList(),
              ),
            );
          }),
        );
      }
    } catch (_) {
      if (!isClosed && generation == _generation) {
        emit(state.copyWith(liveErrors: state.liveErrors + 1));
      }
    }
  }

  Future<void> finish() async {
    final session = state.session;
    final recorder = _recorder;
    if (session == null || recorder == null || state.phase != JamPhase.live) {
      return;
    }
    _recorder = null;
    _cancelTimers();
    unawaited(_levels?.cancel());
    _levels = null;
    final generation = ++_generation;
    emit(state.copyWith(phase: JamPhase.finishing, level: 0, popupHintIds: const []));
    final pcm = await recorder.stop();
    await recorder.dispose();
    try {
      final report = await repository.finishJam(session, pcm);
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(phase: JamPhase.report, report: report));
    } catch (error) {
      if (isClosed || generation != _generation) return;
      emit(state.copyWith(phase: JamPhase.ready, message: speakingFailureMessage(error)));
    }
  }

  Future<void> reset({required bool toPick}) async {
    _generation++;
    _cancelTimers();
    unawaited(_levels?.cancel());
    _levels = null;
    await _recorder?.dispose();
    _recorder = null;
    final topicId = state.session?.topicId;
    emit(
      state.copyWith(
        phase: JamPhase.pick,
        session: null,
        report: null,
        message: null,
        liveTexts: const {},
        usedHintIds: const {},
        popupHintIds: const [],
      ),
    );
    if (!toPick && topicId != null) await start(topicId: topicId);
  }

  void _cancelTimers() {
    for (final timer in _timers) {
      timer.cancel();
    }
    _timers.clear();
  }

  @override
  Future<void> close() async {
    _generation++;
    _cancelTimers();
    unawaited(_levels?.cancel());
    _levels = null;
    await _recorder?.dispose();
    return super.close();
  }
}
