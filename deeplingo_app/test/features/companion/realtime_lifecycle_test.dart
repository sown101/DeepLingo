import 'dart:async';

import 'package:deeplingo_app/features/companion/application/realtime_cubit.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:flutter_test/flutter_test.dart';

import '../speaking/speaking_fakes.dart';
import 'realtime_test.dart' show FakeChannel, FakePcmPlayer;

class _PendingRecorder extends FakeRecorder {
  final requested = Completer<void>();
  final startGate = Completer<void>();
  int disposals = 0;

  @override
  Future<void> start() async {
    requested.complete();
    await startGate.future;
  }

  @override
  Future<void> dispose() async {
    disposals++;
    await super.dispose();
  }
}

void main() {
  test(
    'closing during token refresh never requests the microphone or connects',
    () async {
      final token = Completer<String?>();
      var recorders = 0, connections = 0;
      final cubit = RealtimeCubit(
        uri: Uri.parse('wss://fixture.invalid/live'),
        accessToken: () => token.future,
        connect: (_) async {
          connections++;
          return FakeChannel();
        },
        recorders: () {
          recorders++;
          return FakeRecorder();
        },
        player: FakePcmPlayer(),
        entry: CompanionEntry.home,
      );
      final starting = cubit.start();
      await cubit.close();
      token.complete('synthetic.token');
      await starting;
      expect(recorders, 0);
      expect(connections, 0);
    },
  );

  test(
    'closing releases a recorder whose start is pending, exactly once',
    () async {
      final recorder = _PendingRecorder();
      var connections = 0;
      final cubit = RealtimeCubit(
        uri: Uri.parse('wss://fixture.invalid/live'),
        accessToken: () async => 'synthetic.token',
        connect: (_) async {
          connections++;
          return FakeChannel();
        },
        recorders: () => recorder,
        player: FakePcmPlayer(),
        entry: CompanionEntry.home,
      );
      final starting = cubit.start();
      await recorder.requested.future;
      await cubit.close();
      final releasedOnClose = recorder.disposed;
      recorder.startGate.complete();
      await starting;
      expect(releasedOnClose, isTrue);
      expect(recorder.disposals, 1);
      expect(connections, 0);
    },
  );

  test('a connection arriving after close is released without authentication or audio', () async {
    final connected = Completer<void>();
    final pending = Completer<FakeChannel>();
    final recorder = FakeRecorder();
    final cubit = RealtimeCubit(
      uri: Uri.parse('wss://fixture.invalid/live'),
      accessToken: () async => 'synthetic.token',
      connect: (_) {
        connected.complete();
        return pending.future;
      },
      recorders: () => recorder,
      player: FakePcmPlayer(),
      entry: CompanionEntry.video,
      libraryItemId: 'synthetic-video',
    );
    final starting = cubit.start();
    await connected.future;
    await cubit.close();
    final channel = FakeChannel();
    channel.messages.listen((_) {});
    pending.complete(channel);
    await starting;
    expect(channel.closed, isTrue);
    expect(channel.sent, isEmpty);
    expect(recorder.disposed, isTrue);
  });
}
