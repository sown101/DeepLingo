import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

/// One realtime companion connection (ADR-022). Messages are `String` (JSON
/// events) or `Uint8List` (16-bit PCM of the companion's speech).
abstract interface class RealtimeChannel {
  Stream<Object> get messages;
  int? get closeCode;
  void sendText(String text);
  void sendBytes(Uint8List bytes);
  Future<void> close();
}

typedef RealtimeConnector = Future<RealtimeChannel> Function(Uri uri);

Future<RealtimeChannel> connectIoRealtime(Uri uri) async => _IoRealtimeChannel(
  await WebSocket.connect(uri.toString()).timeout(const Duration(seconds: 15)),
);

class _IoRealtimeChannel implements RealtimeChannel {
  _IoRealtimeChannel(this._socket);
  final WebSocket _socket;

  @override
  late final Stream<Object> messages = _socket.map<Object>(
    (data) => data is String ? data : Uint8List.fromList(data as List<int>),
  );

  @override
  int? get closeCode => _socket.closeCode;

  @override
  void sendText(String text) {
    if (_socket.readyState == WebSocket.open) _socket.add(text);
  }

  @override
  void sendBytes(Uint8List bytes) {
    if (_socket.readyState == WebSocket.open) _socket.add(bytes);
  }

  @override
  Future<void> close() => _socket.close(WebSocketStatus.normalClosure);
}
