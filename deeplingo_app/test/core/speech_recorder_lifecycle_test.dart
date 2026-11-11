import 'dart:async';

import 'package:deeplingo_app/core/audio/speech_recorder.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('disposed recorder never asks the native plugin to start after late permission', () async {
    const channel = MethodChannel('com.llfbandit.record/messages');
    final permission = Completer<bool>();
    final requested = Completer<void>();
    final errors = <Object>[];
    var nativeStarts = 0;
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'hasPermission') {
        requested.complete();
        return permission.future;
      }
      if (call.method == 'startStream') {
        nativeStarts++;
        throw PlatformException(code: 'recorder_already_disposed');
      }
      return null;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    final recorder = RecordSpeechRecorder();
    final starting = recorder.start().catchError(
      (Object error) => errors.add(error),
    );
    await requested.future;
    final disposing = recorder.dispose();
    permission.complete(true);
    await disposing;
    await starting;
    expect(nativeStarts, 0);
    expect(errors, isEmpty);
  });
}
