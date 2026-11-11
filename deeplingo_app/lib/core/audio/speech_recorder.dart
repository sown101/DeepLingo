import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:record/record.dart';

/// The backend accepts only 16 kHz, 16-bit, mono PCM WAV.
const int speechSampleRate = 16000;

enum MicrophoneFailure { denied, unavailable }

class MicrophoneException implements Exception {
  const MicrophoneException(this.failure);
  final MicrophoneFailure failure;
}

/// Learner-started microphone capture. Audio stays in memory and is uploaded
/// only for the request the learner triggered; it is never persisted.
abstract interface class SpeechRecorder {
  Stream<double> get levels;
  Future<bool> ensurePermission();
  Future<void> start();

  /// PCM bytes captured since the previous call.
  Uint8List takeChunk();

  /// Stops capture and returns every PCM byte captured since [start].
  Future<Uint8List> stop();
  Future<void> dispose();
}

typedef SpeechRecorderFactory = SpeechRecorder Function();

class RecordSpeechRecorder implements SpeechRecorder {
  final AudioRecorder _recorder = AudioRecorder();
  final StreamController<double> _levels = StreamController<double>.broadcast();
  final BytesBuilder _all = BytesBuilder(copy: false);
  BytesBuilder _chunk = BytesBuilder(copy: false);
  StreamSubscription<Uint8List>? _subscription;
  int? _carry;
  bool _recording = false;
  bool _disposed = false;

  @override
  Stream<double> get levels => _levels.stream;

  @override
  Future<bool> ensurePermission() => _recorder.hasPermission();

  @override
  Future<void> start() async {
    if (_recording || _disposed) return;
    if (!await _recorder.hasPermission()) {
      throw const MicrophoneException(MicrophoneFailure.denied);
    }
    if (_disposed) return;
    try {
      final stream = await _recorder.startStream(
        const RecordConfig(
          encoder: AudioEncoder.pcm16bits,
          sampleRate: speechSampleRate,
          numChannels: 1,
          echoCancel: true,
          noiseSuppress: true,
          autoGain: true,
        ),
      );
      if (_disposed) {
        // dispose() ran while the stream was starting; release the microphone.
        try {
          await _recorder.stop();
        } catch (_) {
          /* Best effort: the recorder may already be disposed. */
        }
        return;
      }
      _recording = true;
      _subscription = stream.listen((data) {
        _all.add(data);
        _chunk.add(data);
        if (!_levels.isClosed) _levels.add(pcm16Level(data));
      });
    } catch (_) {
      throw const MicrophoneException(MicrophoneFailure.unavailable);
    }
  }

  @override
  Uint8List takeChunk() {
    final carry = _carry;
    final taken = _chunk.takeBytes();
    _chunk = BytesBuilder(copy: false);
    final builder = BytesBuilder(copy: false);
    if (carry != null) builder.add([carry]);
    builder.add(taken);
    final bytes = builder.takeBytes();
    // Keep sample alignment: hold back a trailing odd byte for the next chunk.
    if (bytes.length.isOdd) {
      _carry = bytes.last;
      return Uint8List.sublistView(bytes, 0, bytes.length - 1);
    }
    _carry = null;
    return bytes;
  }

  @override
  Future<Uint8List> stop() async {
    if (!_recording) return Uint8List(0);
    try {
      await _recorder.stop();
    } finally {
      _recording = false;
      await _subscription?.cancel();
      _subscription = null;
      if (!_levels.isClosed) _levels.add(0);
    }
    final bytes = _all.takeBytes();
    return bytes.length.isOdd ? Uint8List.sublistView(bytes, 0, bytes.length - 1) : bytes;
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    await _subscription?.cancel();
    try {
      if (_recording) await _recorder.stop();
    } catch (_) {
      /* Releasing the microphone is best effort. */
    }
    _recording = false;
    await _recorder.dispose();
    await _levels.close();
  }
}

int pcmDurationMs(Uint8List pcm16) => pcm16.length ~/ 2 * 1000 ~/ speechSampleRate;

double pcm16Level(Uint8List pcm16) {
  final view = ByteData.sublistView(pcm16);
  final count = pcm16.length ~/ 2;
  if (count == 0) return 0;
  var sum = 0.0;
  for (var index = 0; index < count; index++) {
    final sample = view.getInt16(index * 2, Endian.little) / 32768.0;
    sum += sample * sample;
  }
  return math.min(1, math.sqrt(sum / count) * 4);
}

/// Canonical RIFF/WAVE bytes for 16-bit mono PCM.
Uint8List wavFromPcm16(Uint8List pcm16, {int sampleRate = speechSampleRate}) {
  final header = ByteData(44);
  void ascii(int offset, String text) {
    for (var index = 0; index < text.length; index++) {
      header.setUint8(offset + index, text.codeUnitAt(index));
    }
  }

  ascii(0, 'RIFF');
  header.setUint32(4, 36 + pcm16.length, Endian.little);
  ascii(8, 'WAVE');
  ascii(12, 'fmt ');
  header.setUint32(16, 16, Endian.little);
  header.setUint16(20, 1, Endian.little);
  header.setUint16(22, 1, Endian.little);
  header.setUint32(24, sampleRate, Endian.little);
  header.setUint32(28, sampleRate * 2, Endian.little);
  header.setUint16(32, 2, Endian.little);
  header.setUint16(34, 16, Endian.little);
  ascii(36, 'data');
  header.setUint32(40, pcm16.length, Endian.little);
  return (BytesBuilder(copy: false)
        ..add(header.buffer.asUint8List())
        ..add(pcm16))
      .takeBytes();
}
