import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/audio/speech_recorder.dart';
import '../../plan/domain/plan_models.dart';
import '../data/realtime_channel.dart';
import '../domain/companion_models.dart';
import '../domain/agent_context.dart';
import '../domain/realtime_models.dart';

/// Plays the companion's streamed speech; failures never end the session.
abstract interface class PcmStreamPlayer {
  void add(Uint8List pcm16, int sampleRate);

  /// The companion finished its turn: play whatever is still buffered.
  void endOfTurn();

  /// The learner interrupted: drop everything not yet heard.
  Future<void> flush();
  Future<void> dispose();
}

enum RealtimePhase { idle, connecting, live, ended, failed }

class RealtimeLine {
  const RealtimeLine(this.role, this.text, {this.closed = false});
  final RealtimeRole role;
  final String text;
  final bool closed;
}

/// One of RealtimeHint, RealtimeIdeas, RealtimeGrammar, RealtimeCorrection or RealtimeLookedUp.
typedef RealtimeCard = RealtimeEvent;

const _unset = Object();

class RealtimeState {
  const RealtimeState({
    this.phase = RealtimePhase.idle,
    this.topic,
    this.lines = const [],
    this.cards = const [],
    this.secondsLeft,
    this.ended,
    this.message,
    this.helpStep = 0,
  });

  final RealtimePhase phase;
  final String? topic;
  final List<RealtimeLine> lines;
  final List<RealtimeCard> cards;
  final int? secondsLeft;
  final RealtimeEnded? ended;
  final String? message;

  /// The server's help step the learner has reached (0 before any hint).
  final int helpStep;

  RealtimeState copyWith({
    RealtimePhase? phase,
    String? topic,
    List<RealtimeLine>? lines,
    List<RealtimeCard>? cards,
    int? secondsLeft,
    RealtimeEnded? ended,
    Object? message = _unset,
    int? helpStep,
  }) => RealtimeState(
    phase: phase ?? this.phase,
    topic: topic ?? this.topic,
    lines: lines ?? this.lines,
    cards: cards ?? this.cards,
    secondsLeft: secondsLeft ?? this.secondsLeft,
    ended: ended ?? this.ended,
    message: identical(message, _unset) ? this.message : message as String?,
    helpStep: helpStep ?? this.helpStep,
  );
}

/// Streams the learner's microphone to the backend relay and renders what the
/// backend sends back. Practice only: nothing here is learner state.
class RealtimeCubit extends Cubit<RealtimeState> {
  RealtimeCubit({
    required this.uri,
    required this.accessToken,
    required this.connect,
    required this.recorders,
    required this.player,
    required this.entry,
    this.libraryItemId,
    this.context = const AgentContext(),
  }) : super(const RealtimeState());

  final Uri uri;
  final Future<String?> Function() accessToken;
  final RealtimeConnector connect;
  final SpeechRecorderFactory recorders;
  final PcmStreamPlayer player;
  final CompanionEntry entry;
  final String? libraryItemId;
  final AgentContext context;

  /// A notebook the learner chose as the topic of a free conversation; the server checks it.
  String? topicId;

  static const sendInterval = Duration(milliseconds: 100);
  static const maxFrameBytes = speechSampleRate * 2; // one second per frame

  RealtimeChannel? _channel;
  SpeechRecorder? _recorder;
  StreamSubscription<Object>? _subscription;
  Timer? _sendTimer;
  Timer? _clock;
  DateTime? _deadline;
  int _sampleRate = 24000;
  int _generation = 0;

  Future<void> start() async {
    if (isClosed ||
        state.phase == RealtimePhase.connecting ||
        state.phase == RealtimePhase.live) {
      return;
    }
    final generation = ++_generation;
    emit(const RealtimeState(phase: RealtimePhase.connecting));
    final String? token;
    try {
      token = await accessToken();
    } catch (_) {
      return _fail(generation, 'authentication_required');
    }
    if (isClosed || generation != _generation) return;
    if (token == null) return _fail(generation, 'authentication_required');
    final recorder = recorders();
    _recorder = recorder;
    try {
      await recorder.start();
      if (isClosed || generation != _generation) {
        return;
      }
      final channel = await connect(uri);
      if (isClosed || generation != _generation) {
        await channel.close();
        return;
      }
      _channel = channel;
      _subscription = channel.messages.listen(
        (message) => _onMessage(generation, message),
        onDone: () => _onClosed(generation),
        onError: (Object _) => _onClosed(generation),
      );
      // The token goes in the first message, never in the URL (URLs reach logs).
      channel.sendText(jsonEncode({'type': 'auth', 'token': token}));
      channel.sendText(
        jsonEncode({
          'type': 'start',
          'entry': entry.name,
          'day': localDay(),
          ...context.toJson(),
          if (entry == CompanionEntry.video && libraryItemId != null)
            'library_item_id': libraryItemId,
          if (entry == CompanionEntry.home && topicId != null)
            'topic_id': topicId,
        }),
      );
    } on MicrophoneException catch (error) {
      if (identical(_recorder, recorder)) {
        _recorder = null;
        await recorder.dispose();
      }
      _fail(
        generation,
        error.failure == MicrophoneFailure.denied
            ? 'microphone_denied'
            : 'microphone_unavailable',
      );
    } catch (_) {
      _fail(generation, 'realtime_unavailable');
    }
  }

  void help() => _sendControl('help');

  void suggest() => _sendControl('suggest');

  void explain() => _sendControl('explain');

  void natural() => _sendControl('natural');

  void end() => _sendControl('end');

  void _sendControl(String type) {
    if (state.phase == RealtimePhase.live) {
      _channel?.sendText(jsonEncode({'type': type}));
    }
  }

  void _onMessage(int generation, Object message) {
    if (isClosed || generation != _generation) return;
    if (message is Uint8List) {
      if (message.length.isEven) player.add(message, _sampleRate);
      return;
    }
    if (message is! String) return;
    final event = parseRealtimeEvent(message);
    switch (event) {
      case RealtimeReady(:final maxSeconds, :final topic):
        _deadline = DateTime.now().add(Duration(seconds: maxSeconds));
        emit(
          state.copyWith(
            phase: RealtimePhase.live,
            topic: topic,
            secondsLeft: maxSeconds,
          ),
        );
        _clock = Timer.periodic(const Duration(seconds: 1), (_) {
          final left = _deadline!.difference(DateTime.now()).inSeconds;
          if (!isClosed) emit(state.copyWith(secondsLeft: left < 0 ? 0 : left));
        });
        _sendTimer = Timer.periodic(sendInterval, (_) => _sendAudio());
      case RealtimeAudioFormat(:final sampleRate):
        _sampleRate = sampleRate;
      case RealtimeTranscript(:final role, :final text):
        emit(
          state.copyWith(
            lines: _append(state.lines, role, text),
            // A new question from the learner starts the help ladder again.
            helpStep: role == RealtimeRole.learner ? 0 : null,
          ),
        );
      case RealtimeTurnComplete():
        player.endOfTurn();
        final lines = [...state.lines];
        if (lines.isNotEmpty && !lines.last.closed) {
          lines.last = RealtimeLine(
            lines.last.role,
            lines.last.text,
            closed: true,
          );
        }
        emit(state.copyWith(lines: lines));
      case RealtimeInterrupted():
        unawaited(player.flush());
      case RealtimeHint(:final level):
        emit(state.copyWith(cards: [...state.cards, event], helpStep: level));
      case RealtimeIdeas() ||
          RealtimeGrammar() ||
          RealtimeCorrection() ||
          RealtimeLookedUp():
        emit(state.copyWith(cards: [...state.cards, event!]));
      case RealtimeEnded():
        _stopMedia();
        emit(state.copyWith(phase: RealtimePhase.ended, ended: event));
      case RealtimeError(:final code):
        _stopMedia();
        emit(
          state.copyWith(
            phase: RealtimePhase.failed,
            message: realtimeFailureMessage(code),
          ),
        );
      case null:
        break;
    }
  }

  // Transcription arrives in pieces; consecutive pieces from one speaker form one line.
  static List<RealtimeLine> _append(
    List<RealtimeLine> lines,
    RealtimeRole role,
    String text,
  ) {
    if (lines.isNotEmpty && lines.last.role == role && !lines.last.closed) {
      return [
        ...lines.sublist(0, lines.length - 1),
        RealtimeLine(role, lines.last.text + text),
      ];
    }
    return [...lines, RealtimeLine(role, text.trimLeft())];
  }

  void _sendAudio() {
    final recorder = _recorder;
    final channel = _channel;
    if (recorder == null || channel == null) return;
    final chunk = recorder.takeChunk();
    for (var offset = 0; offset < chunk.length; offset += maxFrameBytes) {
      final end = offset + maxFrameBytes < chunk.length
          ? offset + maxFrameBytes
          : chunk.length;
      channel.sendBytes(Uint8List.sublistView(chunk, offset, end));
    }
  }

  void _onClosed(int generation) {
    if (isClosed || generation != _generation) return;
    _channel = null;
    _stopMedia();
    if (state.phase == RealtimePhase.connecting ||
        state.phase == RealtimePhase.live) {
      emit(
        state.copyWith(
          phase: RealtimePhase.failed,
          message:
              state.message ?? realtimeFailureMessage('realtime_unavailable'),
        ),
      );
    }
  }

  void _fail(int generation, String code) {
    if (isClosed || generation != _generation) return;
    _stopMedia();
    emit(
      state.copyWith(
        phase: RealtimePhase.failed,
        message: realtimeFailureMessage(code),
      ),
    );
  }

  void _stopMedia() {
    _sendTimer?.cancel();
    _sendTimer = null;
    _clock?.cancel();
    _clock = null;
    final recorder = _recorder;
    _recorder = null;
    if (recorder != null) unawaited(recorder.dispose());
    unawaited(player.flush());
  }

  @override
  Future<void> close() async {
    _generation++;
    _stopMedia();
    await _subscription?.cancel();
    await _channel?.close();
    _channel = null;
    await player.dispose();
    return super.close();
  }
}
